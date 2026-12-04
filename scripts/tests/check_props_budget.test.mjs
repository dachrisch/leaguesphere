// Tests for scripts/check_props_budget.mjs (node:test, no dependencies).
//
//   node --test scripts/tests/check_props_budget.test.mjs
//
// TypeScript comes from the first app under the repo that has it installed
// (gameday_designer, then scorecard_v2); without one the suite is skipped.
// scripts/tests/test_check_props_budget.py runs this file from pytest.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { after, before, describe, test } from "node:test";
import { fileURLToPath } from "node:url";

import * as budget from "../check_props_budget.mjs";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const TS_ROOT = ["gameday_designer", "scorecard_v2"]
  .map((app) => path.join(REPO, app))
  .find((dir) => existsSync(path.join(dir, "node_modules", "typescript", "package.json")));

const APP = "app";

function props(name, members, kind = "interface") {
  const body = Array.from({ length: members }, (_, i) => `  m${i}: number;`).join("\n");
  return kind === "interface" ? `export interface ${name} {\n${body}\n}\n` : `export type ${name} = {\n${body}\n};\n`;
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
  const root = mkdtempSync(path.join(os.tmpdir(), "props-budget-"));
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

describe("check_props_budget", { skip: TS_ROOT ? false : "typescript is not installed in any app" }, () => {
  let ts;
  const roots = [];
  const make = (files) => {
    const root = repo(files);
    roots.push(root);
    return root;
  };
  const run = (root, limit = 3) => budget.check({ root, app: APP, base: "base", ts, limit });

  before(() => {
    ts = budget.loadTypeScript(TS_ROOT);
  });
  after(() => {
    for (const root of roots) rmSync(root, { recursive: true, force: true });
  });

  test("counts interface, literal, intersection, union and parenthesised members", () => {
    const source = [
      props("AProps", 4),
      props("BProps", 2, "type"),
      "type CProps = { a: 1 } & ({ b: 1; c: 1 }) & Other;",
      "type DProps = { a: 1 } | { a: 1; b: 1; c: 1 };",
      "interface NotATarget { a: 1; b: 2; c: 3; d: 4 }",
    ].join("\n");
    const found = budget.propsTypes(ts, source, "x.tsx");
    assert.deepEqual(Object.fromEntries(found), { AProps: 4, BProps: 2, CProps: 3, DProps: 3 });
  });

  test("isSource keeps app sources and drops tests, declarations and other apps", () => {
    assert.equal(budget.isSource("app/src/A.tsx", APP), true);
    assert.equal(budget.isSource("app/src/a.ts", APP), true);
    for (const file of ["other/src/A.tsx", "app/src/a.js", "app/src/a.d.ts", "app/src/A.test.tsx", "app/src/a.spec.ts", "app/src/__tests__/A.tsx"]) {
      assert.equal(budget.isSource(file, APP), false, file);
    }
  });

  test("a changed unlisted type over the limit fails, one at the limit passes", () => {
    const root = make({ "app/src/A.tsx": props("AProps", 3) });
    write(root, "app/src/A.tsx", props("AProps", 4) + props("OkProps", 3));
    write(root, "app/src/B.tsx", props("BProps", 5));
    write(root, "app/src/A.test.tsx", props("TestProps", 9));
    assert.deepEqual(run(root), [
      "app/src/A.tsx#AProps: 4 top-level members (> 3); group them, or split the component",
      "app/src/B.tsx#BProps: 5 top-level members (> 3); group them, or split the component",
    ]);
  });

  test("an unchanged offender outside the diff is not judged", () => {
    const root = make({ "app/src/Old.tsx": props("OldProps", 9) });
    write(root, "app/src/New.tsx", props("NewProps", 2));
    assert.deepEqual(run(root), []);
  });

  test("a listed type may stay or shrink but not grow", () => {
    const files = { "app/src/A.tsx": props("AProps", 6), [budget.ALLOWLIST]: allow("app/src/A.tsx#AProps") };
    const same = make(files);
    write(same, "app/src/A.tsx", props("AProps", 6) + "// touched\n");
    assert.deepEqual(run(same), []);

    const shrunk = make(files);
    write(shrunk, "app/src/A.tsx", props("AProps", 5));
    assert.deepEqual(run(shrunk), []);

    const grown = make(files);
    write(grown, "app/src/A.tsx", props("AProps", 7));
    assert.deepEqual(run(grown), ["app/src/A.tsx#AProps: grew from 6 to 7 members; a listed type may not grow"]);
  });

  test("a listed type in a new file has no base to grow from", () => {
    const root = make({ [budget.ALLOWLIST]: allow("app/src/A.tsx#AProps") });
    write(root, "app/src/A.tsx", props("AProps", 6));
    assert.deepEqual(run(root), []);
  });

  test("stale entries fail: type within budget, type gone, file gone", () => {
    const root = make({
      "app/src/A.tsx": props("AProps", 6) + props("GoneProps", 6),
      "app/src/B.tsx": props("BProps", 6),
      [budget.ALLOWLIST]: allow("app/src/A.tsx#AProps", "app/src/A.tsx#GoneProps", "app/src/B.tsx#BProps", "other/src/X.tsx#XProps"),
    });
    write(root, "app/src/A.tsx", props("AProps", 3));
    remove(root, "app/src/B.tsx");
    assert.deepEqual(run(root), [
      `app/src/A.tsx#AProps: now 3 members (<= 3); delete it from ${budget.ALLOWLIST}`,
      `app/src/A.tsx#GoneProps: listed in ${budget.ALLOWLIST} but gone; delete it`,
      `app/src/B.tsx#BProps: listed in ${budget.ALLOWLIST} but gone; delete it`,
    ]);
  });

  test("an entry the base allowlist does not hold fails", () => {
    const root = make({ "app/src/A.tsx": props("AProps", 6), [budget.ALLOWLIST]: allow() });
    write(root, budget.ALLOWLIST, allow("app/src/A.tsx#AProps"));
    assert.deepEqual(run(root), [`app/src/A.tsx#AProps: added to ${budget.ALLOWLIST}; it may only shrink`]);
  });

  test("generate rewrites one app's entries and keeps the others", () => {
    const root = make({
      "app/src/A.tsx": props("AProps", 6) + props("SmallProps", 1),
      "app/src/A.test.tsx": props("TestProps", 9),
      [budget.ALLOWLIST]: allow("app/src/Old.tsx#OldProps", "other/src/X.tsx#XProps"),
    });
    assert.deepEqual(budget.generate({ root, app: APP, ts, limit: 3 }), ["app/src/A.tsx#AProps"]);
    const written = readFileSync(path.join(root, budget.ALLOWLIST), "utf-8");
    assert.ok(written.startsWith(budget.HEADER));
    assert.deepEqual(budget.readAllowlist(written), ["app/src/A.tsx#AProps", "other/src/X.tsx#XProps"]);
  });

  test("generate skips a tracked file that is deleted in the working tree", () => {
    const root = make({ "app/src/A.tsx": props("AProps", 6) });
    remove(root, "app/src/A.tsx");
    assert.deepEqual(budget.generate({ root, app: APP, ts, limit: 3 }), []);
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
    const common = ["--root", root, "--app", APP, "--base", "base", "--ts-root", TS_ROOT];

    assert.equal(budget.main(common, out), 0);
    write(root, "app/src/Big.tsx", props("BigProps", 26));
    assert.equal(budget.main(common, out), 1);
    assert.equal(budget.main([...common, "--generate"], out), 0);
    assert.equal(budget.main(common, out), 0);
    assert.equal(budget.main(["--root", root], out), 2);
    assert.equal(budget.main(["--app"], out), 2);
    assert.equal(budget.main(["--app", APP, "--root", root], out), 2);

    const errors = logs.filter(([kind]) => kind === "error").map(([, m]) => m);
    assert.match(errors[0], /BigProps: 26 top-level members \(> 25\)/);
    assert.match(errors[1], /--app <directory> is required/);
    assert.match(errors[2], /unknown or incomplete argument: --app/);
    assert.match(errors[3], /typescript is not installed under/);
    assert.ok(logs.some(([kind, m]) => kind === "log" && /wrote 1 app entries/.test(m)));
  });
});
