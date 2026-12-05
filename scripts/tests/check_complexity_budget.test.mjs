// Tests for scripts/check_complexity_budget.mjs (node:test, no dependencies).
//
//   node --test scripts/tests/check_complexity_budget.test.mjs
//
// TypeScript comes from the first app under the repo that has it installed
// (gameday_designer, then scorecard_v2); without one the suite is skipped.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

import * as budget from "../check_complexity_budget.mjs";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const TS_ROOT = ["gameday_designer", "scorecard_v2"]
  .map((app) => path.join(REPO, app))
  .find((dir) => existsSync(path.join(dir, "node_modules", "typescript", "package.json")));

const APP = "app";

/** A top-level function whose cyclomatic complexity is exactly `complexity`. */
function fn(name, complexity) {
  const body = Array.from({ length: complexity - 1 }, (_, i) => `  if (c${i}) { return ${i}; }`).join("\n");
  return `export function ${name}() {\n${body}\n  return 0;\n}\n`;
}

function sh(root, ...args) {
  return execFileSync("git", args, { cwd: root, encoding: "utf-8" });
}

function write(root, file, text) {
  const target = path.join(root, file);
  mkdirSync(path.dirname(target), { recursive: true });
  writeFileSync(target, text, "utf-8");
}

function remove(root, file) {
  rmSync(path.join(root, file));
}

/** A throwaway repo whose base commit holds `files`; returns its root. */
function repo(files) {
  const root = mkdtempSync(path.join(os.tmpdir(), "complexity-budget-"));
  sh(root, "init", "-q", "-b", "base");
  sh(root, "config", "user.email", "t@example.invalid");
  sh(root, "config", "user.name", "t");
  sh(root, "config", "commit.gpgsign", "false");
  write(root, "README", "x\n");
  for (const [file, text] of Object.entries(files)) write(root, file, text);
  sh(root, "add", "-A");
  sh(root, "commit", "-q", "-m", "base");
  sh(root, "checkout", "-q", "-b", "work");
  return root;
}

function allow(...entries) {
  return budget.HEADER + entries.map((e) => `${e}\n`).join("");
}

describe("check_complexity_budget", { skip: TS_ROOT ? false : "typescript is not installed in any app" }, () => {
  let ts;
  const roots = [];
  const make = (files) => {
    const root = repo(files);
    roots.push(root);
    return root;
  };
  const run = (root, max = 3, min) => budget.check({ root, app: APP, base: "base", ts, max, min });

  before(() => {
    ts = budget.loadTypeScript(TS_ROOT);
  });
  after(() => {
    for (const root of roots) rmSync(root, { recursive: true, force: true });
  });

  test("the metric counts every decision point (base 1)", () => {
    const source = [
      "function f(a, b) {",
      "  if (a) {}", // +1
      "  for (let i = 0; i < 1; i++) {}", // +1
      "  for (const k in a) {}", // +1
      "  for (const v of a) {}", // +1
      "  while (a) {}", // +1
      "  do {} while (a);", // +1 (DoStatement, not a separate WhileStatement)
      "  switch (a) { case 1: break; case 2: break; default: break; }", // +2 (two CaseClauses)
      "  try {} catch (e) {}", // +1
      "  const x = a ? 1 : 2;", // +1
      "  const y = a && b;", // +1
      "  const z = a || b;", // +1
      "  const w = a ?? b;", // +1
      "  a &&= b;", // +1
      "  a ||= b;", // +1
      "  a ??= b;", // +1
      "}",
    ].join("\n");
    // 1 base + 6 statements + 2 cases + 1 catch + 1 ternary + 3 logical + 3 logical-assign = 17
    assert.equal(budget.functions(ts, source, "x.ts").get("f"), 17);
  });

  test("nested functions are counted separately from their parent", () => {
    const source = [
      "function outer(a, b, c, d) {",
      "  if (a) {}", // outer +1
      "  function inner(b, c) {",
      "    if (b) {}", // inner +1
      "    if (c) {}", // inner +1
      "  }",
      "  if (d) {}", // outer +1
      "}",
    ].join("\n");
    const found = budget.functions(ts, source, "x.ts");
    assert.equal(found.get("outer"), 3);
    assert.equal(found.get("inner"), 3);
  });

  test("isSource keeps app sources and drops tests, declarations and other apps", () => {
    assert.equal(budget.isSource("app/src/A.ts", APP), true);
    assert.equal(budget.isSource("app/src/A.tsx", APP), true);
    for (const file of ["other/src/A.ts", "app/src/a.js", "app/src/a.d.ts", "app/src/A.test.ts", "app/src/a.spec.tsx", "app/src/__tests__/A.ts"]) {
      assert.equal(budget.isSource(file, APP), false, file);
    }
  });

  test("a changed unlisted function over the max fails, one at the max passes", () => {
    const root = make({ "app/src/A.ts": fn("A", 3) });
    write(root, "app/src/A.ts", fn("A", 4) + fn("Ok", 3));
    write(root, "app/src/B.ts", fn("B", 5));
    write(root, "app/src/A.test.ts", fn("Tested", 9));
    assert.deepEqual(run(root), [
      "app/src/A.ts#A: complexity 4 > 3; decompose it",
      "app/src/B.ts#B: complexity 5 > 3; decompose it",
    ]);
  });

  test("an unchanged offender outside the diff is not judged", () => {
    const root = make({ "app/src/Old.ts": fn("Old", 9) });
    write(root, "app/src/New.ts", fn("New", 2));
    assert.deepEqual(run(root), []);
  });

  test("a listed function may stay or shrink but not grow", () => {
    const files = { "app/src/A.ts": fn("A", 6), [budget.ALLOWLIST]: allow("app/src/A.ts#A") };
    const same = make(files);
    write(same, "app/src/A.ts", fn("A", 6) + "// touched\n");
    assert.deepEqual(run(same, 3), []);

    const shrunk = make(files);
    write(shrunk, "app/src/A.ts", fn("A", 5));
    assert.deepEqual(run(shrunk, 3), []);

    const grown = make(files);
    write(grown, "app/src/A.ts", fn("A", 7));
    assert.deepEqual(run(grown, 3), ["app/src/A.ts#A: grew from 6 to 7; a listed function may not grow"]);
  });

  test("a listed function in a new file has no base to grow from", () => {
    const root = make({ [budget.ALLOWLIST]: allow("app/src/A.ts#A") });
    write(root, "app/src/A.ts", fn("A", 6));
    assert.deepEqual(run(root, 3), []);
  });

  test("stale entries fail: function within budget, function gone, file gone", () => {
    const root = make({
      "app/src/A.ts": fn("A", 6) + fn("Gone", 6),
      "app/src/B.ts": fn("B", 6),
      [budget.ALLOWLIST]: allow("app/src/A.ts#A", "app/src/A.ts#Gone", "app/src/B.ts#B", "other/src/X.ts#X"),
    });
    write(root, "app/src/A.ts", fn("A", 3));
    remove(root, "app/src/B.ts");
    assert.deepEqual(run(root, 3), [
      `app/src/A.ts#A: now 3 (within budget); delete it from ${budget.ALLOWLIST}`,
      `app/src/A.ts#Gone: listed in ${budget.ALLOWLIST} but gone; delete it`,
      `app/src/B.ts#B: listed in ${budget.ALLOWLIST} but gone; delete it`,
    ]);
  });

  test("the min floor is enforced for an unlisted function", () => {
    const root = make({ "app/src/A.ts": fn("Tiny", 1) + fn("Big", 5) });
    write(root, "app/src/A.ts", fn("Tiny", 1) + fn("Big", 5) + "// touched\n");
    assert.deepEqual(run(root, 15, 2), ["app/src/A.ts#Tiny: complexity 1 < min 2"]);
  });

  test("an entry the base allowlist does not hold fails", () => {
    const root = make({ "app/src/A.ts": fn("A", 6), [budget.ALLOWLIST]: allow() });
    write(root, budget.ALLOWLIST, allow("app/src/A.ts#A"));
    assert.deepEqual(run(root, 3), [`app/src/A.ts#A: added to ${budget.ALLOWLIST}; it may only shrink`]);
  });

  test("generate rewrites one app's entries and keeps the others", () => {
    const root = make({
      "app/src/A.ts": fn("A", 6) + fn("Small", 1),
      "app/src/A.test.ts": fn("Tested", 9),
      [budget.ALLOWLIST]: allow("app/src/Old.ts#Old", "other/src/X.ts#X"),
    });
    assert.deepEqual(budget.generate({ root, app: APP, ts, max: 3 }), ["app/src/A.ts#A"]);
    const written = readFileSync(path.join(root, budget.ALLOWLIST), "utf-8");
    assert.ok(written.startsWith(budget.HEADER));
    assert.deepEqual(budget.readAllowlist(written), ["app/src/A.ts#A", "other/src/X.ts#X"]);
  });

  test("generate also lists a function under the min floor", () => {
    const root = make({ "app/src/A.ts": fn("Tiny", 1) });
    assert.deepEqual(budget.generate({ root, app: APP, ts, max: 15, min: 2 }), ["app/src/A.ts#Tiny"]);
  });

  test("generate skips a tracked file that is deleted in the working tree", () => {
    const root = make({ "app/src/A.ts": fn("A", 6) });
    remove(root, "app/src/A.ts");
    assert.deepEqual(budget.generate({ root, app: APP, ts, max: 3 }), []);
  });

  test("an unresolvable base falls back to the literal ref", () => {
    const root = make({});
    assert.equal(budget.resolveBase(root, "no-such-ref"), "no-such-ref");
    assert.equal(budget.git(root, ["show", "no-such-ref:x"]).ok, false);
  });

  test("main reports success, failure, generate and bad arguments", () => {
    const logs = [];
    const out = { log: (m) => logs.push(["log", m]), error: (m) => logs.push(["error", m]) };
    const root = make({});
    write(root, budget.CONFIG, JSON.stringify({ [APP]: { max: 3 } }));
    const common = ["--root", root, "--app", APP, "--base", "base", "--ts-root", TS_ROOT];

    assert.equal(budget.main(common, out), 0);
    write(root, "app/src/Big.ts", fn("Big", 26));
    assert.equal(budget.main(common, out), 1);
    assert.equal(budget.main([...common, "--generate"], out), 0);
    assert.equal(budget.main(common, out), 0);
    // No --app and no --ts-root: the config supplies the module but TypeScript
    // is resolved from the bare repo root, which has none installed.
    assert.equal(budget.main(["--root", root], out), 2);
    assert.equal(budget.main(["--app"], out), 2);

    const errors = logs.filter(([kind]) => kind === "error").map(([, m]) => m);
    assert.match(errors[0], /Big: complexity 26 > 3; decompose it/);
    assert.match(errors[1], /typescript is not installed under/);
    assert.match(errors[2], /unknown or incomplete argument: --app/);
    assert.ok(logs.some(([kind, m]) => kind === "log" && /wrote 1 app entries/.test(m)));
  });
});