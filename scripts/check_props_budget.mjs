#!/usr/bin/env node
/**
 * Props budget (N4 gate G, dachrisch/leaguesphere#2729).
 *
 * No changed `*Props` interface or type alias in an app's `src/` may have
 * more than 25 top-level members. Diff-scoped like the other gates: only
 * files the diff touches (against the merge base) are judged.
 *
 * Grandfathered offenders are listed in `scripts/props_budget_allowlist.txt`
 * as `<repo-relative path>#<TypeName>`. A listed type may not grow, and the
 * list may only shrink: an entry whose type is gone or now within the budget
 * fails until it is deleted, and an entry the base allowlist does not hold
 * fails too.
 *
 * Members are counted syntactically: an interface's own members, a type
 * literal's members, the sum over an intersection and the largest arm of a
 * union. Referenced types (`extends X`, `& X`) are not expanded.
 *
 * The TypeScript compiler API is resolved from the app's own node_modules,
 * so the app's pinned `typescript` decides how the source parses.
 *
 * Usage:
 *   node scripts/check_props_budget.mjs --app gameday_designer [--base origin/master] [--root .]
 *   node scripts/check_props_budget.mjs --app gameday_designer --generate
 */

import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";

export const LIMIT = 25;
export const ALLOWLIST = "scripts/props_budget_allowlist.txt";
export const HEADER = `# Props budget allowlist (N4 gate G, dachrisch/leaguesphere#2729).
#
# One entry per line: <repo-relative path>#<TypeName>, for a *Props type with
# more than ${LIMIT} top-level members. A listed type may not grow.
#
# The list may only shrink. An entry whose type is gone or is now within the
# budget fails until it is deleted, and an entry the base revision does not
# list fails too.
#
# Regenerate one app's entries (bootstrap, or to drop entries):
#   node scripts/check_props_budget.mjs --app <app> --generate
`;

export function git(root, args) {
  try {
    return { ok: true, stdout: execFileSync("git", args, { cwd: root, encoding: "utf-8", stdio: ["ignore", "pipe", "ignore"] }) };
  } catch {
    return { ok: false, stdout: "" };
  }
}

export function loadTypeScript(tsRoot) {
  const require = createRequire(path.join(path.resolve(tsRoot), "package.json"));
  try {
    return require("typescript");
  } catch {
    throw new Error(`typescript is not installed under ${tsRoot}; run npm ci there first`);
  }
}

export function isSource(file, app) {
  if (!file.startsWith(`${app}/src/`) || !/\.(ts|tsx)$/.test(file)) return false;
  if (file.endsWith(".d.ts") || /\.(test|spec)\.tsx?$/.test(file)) return false;
  return !file.split("/").includes("__tests__");
}

function countMembers(ts, type) {
  if (ts.isTypeLiteralNode(type)) return type.members.length;
  if (ts.isParenthesizedTypeNode(type)) return countMembers(ts, type.type);
  if (ts.isIntersectionTypeNode(type)) {
    return type.types.reduce((sum, part) => sum + countMembers(ts, part), 0);
  }
  if (ts.isUnionTypeNode(type)) {
    return Math.max(...type.types.map((part) => countMembers(ts, part)));
  }
  return 0;
}

/** Map every `*Props` declaration name in `source` to its member count. */
export function propsTypes(ts, source, fileName) {
  const kind = fileName.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const file = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, false, kind);
  const found = new Map();
  const visit = (node) => {
    if (ts.isInterfaceDeclaration(node) && node.name.text.endsWith("Props")) {
      found.set(node.name.text, node.members.length);
    } else if (ts.isTypeAliasDeclaration(node) && node.name.text.endsWith("Props")) {
      found.set(node.name.text, countMembers(ts, node.type));
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}

export function readAllowlist(text) {
  return text
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith("#"));
}

function headText(root, file) {
  const target = path.join(root, file);
  return existsSync(target) ? readFileSync(target, "utf-8") : null;
}

function baseText(root, revision, file) {
  const result = git(root, ["show", `${revision}:${file}`]);
  return result.ok ? result.stdout : null;
}

function lines(result) {
  return result.stdout.split(/\r?\n/).filter(Boolean);
}

export function resolveBase(root, base) {
  const result = git(root, ["merge-base", base, "HEAD"]);
  return result.ok && result.stdout.trim() ? result.stdout.trim() : base;
}

function changedFiles(root, base, app) {
  const tracked = lines(git(root, ["diff", "--name-only", base, "--", `${app}/src`]));
  const untracked = lines(git(root, ["ls-files", "--others", "--exclude-standard", "--", `${app}/src`]));
  return [...new Set([...tracked, ...untracked])].sort();
}

function offenders(ts, text, file, limit) {
  return [...propsTypes(ts, text, file)].filter(([, count]) => count > limit);
}

export function check({ root, app, base, ts, limit = LIMIT }) {
  const mergeBase = resolveBase(root, base);
  const allowText = headText(root, ALLOWLIST) ?? "";
  const listed = readAllowlist(allowText).filter((entry) => entry.startsWith(`${app}/`));
  const problems = [];

  for (const file of changedFiles(root, mergeBase, app).filter((f) => isSource(f, app))) {
    const text = headText(root, file);
    if (text === null) continue;
    const before = baseText(root, mergeBase, file);
    const baseCounts = before === null ? new Map() : propsTypes(ts, before, file);
    for (const [name, count] of offenders(ts, text, file, limit)) {
      const key = `${file}#${name}`;
      if (!listed.includes(key)) {
        problems.push(`${key}: ${count} top-level members (> ${limit}); group them, or split the component`);
      } else if (baseCounts.has(name) && count > baseCounts.get(name)) {
        problems.push(`${key}: grew from ${baseCounts.get(name)} to ${count} members; a listed type may not grow`);
      }
    }
  }

  for (const key of listed) {
    const [file, name] = key.split("#");
    const text = headText(root, file);
    const count = text === null ? undefined : propsTypes(ts, text, file).get(name);
    if (count === undefined) {
      problems.push(`${key}: listed in ${ALLOWLIST} but gone; delete it`);
    } else if (count <= limit) {
      problems.push(`${key}: now ${count} members (<= ${limit}); delete it from ${ALLOWLIST}`);
    }
  }

  const previous = baseText(root, mergeBase, ALLOWLIST);
  if (previous !== null) {
    const known = new Set(readAllowlist(previous));
    for (const key of listed.filter((entry) => !known.has(entry))) {
      problems.push(`${key}: added to ${ALLOWLIST}; it may only shrink`);
    }
  }
  return problems;
}

export function generate({ root, app, ts, limit = LIMIT }) {
  const current = readAllowlist(headText(root, ALLOWLIST) ?? "");
  const kept = current.filter((entry) => !entry.startsWith(`${app}/`));
  const found = [];
  for (const file of lines(git(root, ["ls-files", "--cached", "--others", "--exclude-standard", "--", `${app}/src`])).filter((f) => isSource(f, app))) {
    const text = headText(root, file);
    if (text === null) continue;
    for (const [name] of offenders(ts, text, file, limit)) found.push(`${file}#${name}`);
  }
  const entries = [...kept, ...found].sort();
  mkdirSync(path.join(root, path.dirname(ALLOWLIST)), { recursive: true });
  writeFileSync(path.join(root, ALLOWLIST), HEADER + entries.map((e) => `${e}\n`).join(""), "utf-8");
  return found;
}

export function parseArgs(argv) {
  const options = { base: "origin/master", root: ".", generate: false, app: null, tsRoot: null };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--generate") options.generate = true;
    else if (["--app", "--base", "--root", "--ts-root"].includes(arg) && i + 1 < argv.length) {
      const key = arg === "--ts-root" ? "tsRoot" : arg.slice(2);
      options[key] = argv[(i += 1)];
    } else throw new Error(`unknown or incomplete argument: ${arg}`);
  }
  if (!options.app) throw new Error("--app <directory> is required, e.g. --app gameday_designer");
  options.tsRoot ??= path.join(options.root, options.app);
  return options;
}

export function main(argv, out = console) {
  let options;
  let ts;
  try {
    options = parseArgs(argv);
    ts = loadTypeScript(options.tsRoot);
  } catch (error) {
    out.error(`props budget: ${error.message}`);
    return 2;
  }
  const args = { root: options.root, app: options.app, base: options.base, ts };
  if (options.generate) {
    const found = generate(args);
    out.log(`props budget: wrote ${found.length} ${options.app} entries to ${ALLOWLIST}`);
    return 0;
  }
  const problems = check(args);
  if (problems.length) {
    for (const problem of problems) out.error(`props budget: ${problem}`);
    return 1;
  }
  out.log(`props budget OK (${options.app}): no changed *Props type over ${LIMIT} members, ${ALLOWLIST} is current`);
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  process.exitCode = main(process.argv.slice(2));
}
