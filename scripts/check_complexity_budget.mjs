#!/usr/bin/env node
/**
 * Cyclomatic-complexity budget (extendable per module).
 *
 * No changed function in a configured module's `src/` may exceed that module's
 * `max` complexity (and, when set, no changed function may fall below `min`).
 * Diff-scoped: only files the diff touches (vs the merge base) are judged.
 *
 * Config: scripts/complexity_budget_config.json — { "<module>": { "max": 15, "min": 1 } }.
 * Grandfathered offenders: scripts/complexity_budget_allowlist.txt as <path>#<fnName>.
 * A listed function may not grow; the list may only shrink.
 *
 * Metric (per function-like node, base 1): +1 for if/for/for-in/for-of/while/do,
 * each case (not default), catch, ternary, && / || / ??, and &&= / ||= / ??=.
 * Nested functions are counted separately.
 *
 * The TypeScript compiler API is resolved from the app's own node_modules.
 *
 * Usage:
 *   node scripts/check_complexity_budget.mjs --app gameday_designer [--base origin/master] [--root .]
 *   node scripts/check_complexity_budget.mjs --app gameday_designer --generate
 *   node scripts/check_complexity_budget.mjs            # every module in the config
 */

import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { pathToFileURL } from "node:url";

export const CONFIG = "scripts/complexity_budget_config.json";
export const ALLOWLIST = "scripts/complexity_budget_allowlist.txt";
export const HEADER = `# Cyclomatic-complexity allowlist.
#
# One entry per line: <repo-relative path>#<functionName>, for a function whose
# complexity exceeds its module max in ${CONFIG}. A listed function may not grow.
#
# The list may only shrink. An entry whose function is gone or now within budget
# fails until deleted, and an entry the base revision does not list fails too.
#
# Regenerate one module's entries (bootstrap, or to drop entries):
#   node scripts/check_complexity_budget.mjs --app <module> --generate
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

export function loadConfig(root) {
  const file = path.join(root, CONFIG);
  if (!existsSync(file)) return {};
  return JSON.parse(readFileSync(file, "utf-8"));
}

export function isSource(file, app) {
  if (!file.startsWith(`${app}/src/`) || !/\.(ts|tsx)$/.test(file)) return false;
  if (file.endsWith(".d.ts") || /\.(test|spec)\.tsx?$/.test(file)) return false;
  return !file.split("/").includes("__tests__");
}

const DECISION = new Set([
  "IfStatement", "ForStatement", "ForInStatement", "ForOfStatement",
  "WhileStatement", "DoStatement", "CatchClause", "ConditionalExpression",
]);

function isDecision(ts, node) {
  if (DECISION.has(ts.SyntaxKind[node.kind])) return true;
  if (ts.isCaseClause(node)) return true; // default clause is not a CaseClause
  // `&&=`, `||=` and `??=` are BinaryExpressions too (with an assignment
  // operator token), so they are matched here alongside && / || / ??.
  if (ts.isBinaryExpression(node)) {
    const op = node.operatorToken.kind;
    return op === ts.SyntaxKind.AmpersandAmpersandToken
      || op === ts.SyntaxKind.BarBarToken
      || op === ts.SyntaxKind.QuestionQuestionToken
      || op === ts.SyntaxKind.AmpersandAmpersandEqualsToken
      || op === ts.SyntaxKind.BarBarEqualsToken
      || op === ts.SyntaxKind.QuestionQuestionEqualsToken;
  }
  return false;
}

function functionName(ts, node) {
  if (ts.isFunctionDeclaration(node) && node.name) return node.name.text;
  const name = node.name;
  if (name && ts.isIdentifier(name)) return name.text;
  if (name && ts.isStringLiteral(name)) return name.text;
  return `anonymous@${node.getStart()}`;
}

/** Map function name -> complexity for every function-like node in `source`. */
export function functions(ts, source, fileName) {
  const kind = fileName.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  const file = ts.createSourceFile(fileName, source, ts.ScriptTarget.Latest, true, kind);
  const found = new Map();
  const scope = (node, fn) => {
    if (fn && isDecision(ts, node)) fn.complexity += 1;
    if (ts.isFunctionLike(node)) {
      const inner = { name: functionName(ts, node), complexity: 1 };
      found.set(inner.name, inner.complexity); // placeholder; set after walk
      node.forEachChild((child) => scope(child, inner));
      found.set(inner.name, inner.complexity);
      return;
    }
    node.forEachChild((child) => scope(child, fn));
  };
  file.forEachChild((node) => scope(node, null));
  return found;
}

export function readAllowlist(text) {
  return text.split(/\r?\n/).map((l) => l.trim()).filter((l) => l && !l.startsWith("#"));
}

function headText(root, file) {
  const target = path.join(root, file);
  return existsSync(target) ? readFileSync(target, "utf-8") : null;
}
function baseText(root, revision, file) {
  const result = git(root, ["show", `${revision}:${file}`]);
  return result.ok ? result.stdout : null;
}
function lines(result) { return result.stdout.split(/\r?\n/).filter(Boolean); }

export function resolveBase(root, base) {
  const result = git(root, ["merge-base", base, "HEAD"]);
  return result.ok && result.stdout.trim() ? result.stdout.trim() : base;
}

function changedFiles(root, base, app) {
  const tracked = lines(git(root, ["diff", "--name-only", base, "--", `${app}/src`]));
  const untracked = lines(git(root, ["ls-files", "--others", "--exclude-standard", "--", `${app}/src`]));
  return [...new Set([...tracked, ...untracked])].sort();
}

export function check({ root, app, base, ts, max, min }) {
  const mergeBase = resolveBase(root, base);
  const allowText = headText(root, ALLOWLIST) ?? "";
  const listed = readAllowlist(allowText).filter((e) => e.startsWith(`${app}/`));
  const problems = [];
  const over = (n) => n > max;
  const under = (n) => min != null && n < min;

  for (const file of changedFiles(root, mergeBase, app).filter((f) => isSource(f, app))) {
    const text = headText(root, file);
    if (text === null) continue;
    const before = baseText(root, mergeBase, file);
    const baseFns = before === null ? new Map() : functions(ts, before, file);
    for (const [name, score] of functions(ts, text, file)) {
      const key = `${file}#${name}`;
      if (!listed.includes(key)) {
        if (over(score)) problems.push(`${key}: complexity ${score} > ${max}; decompose it`);
        else if (under(score)) problems.push(`${key}: complexity ${score} < min ${min}`);
      } else if (baseFns.has(name) && score > baseFns.get(name)) {
        problems.push(`${key}: grew from ${baseFns.get(name)} to ${score}; a listed function may not grow`);
      }
    }
  }

  for (const key of listed) {
    const [file, name] = key.split("#");
    const text = headText(root, file);
    const score = text === null ? undefined : functions(ts, text, file).get(name);
    if (score === undefined) problems.push(`${key}: listed in ${ALLOWLIST} but gone; delete it`);
    else if (!over(score) && !under(score)) problems.push(`${key}: now ${score} (within budget); delete it from ${ALLOWLIST}`);
  }

  const previous = baseText(root, mergeBase, ALLOWLIST);
  if (previous !== null) {
    const known = new Set(readAllowlist(previous));
    for (const key of listed.filter((e) => !known.has(e))) {
      problems.push(`${key}: added to ${ALLOWLIST}; it may only shrink`);
    }
  }
  return problems;
}

export function generate({ root, app, ts, max, min }) {
  const current = readAllowlist(headText(root, ALLOWLIST) ?? "");
  const kept = current.filter((e) => !e.startsWith(`${app}/`));
  const found = [];
  const files = lines(git(root, ["ls-files", "--cached", "--others", "--exclude-standard", "--", `${app}/src`])).filter((f) => isSource(f, app));
  for (const file of files) {
    const text = headText(root, file);
    if (text === null) continue;
    for (const [name, score] of functions(ts, text, file)) {
      if (score > max || (min != null && score < min)) found.push(`${file}#${name}`);
    }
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
  options.tsRoot ??= options.app ? path.join(options.root, options.app) : options.root;
  return options;
}

export function main(argv, out = console) {
  let options; let ts;
  try {
    options = parseArgs(argv);
    const config = loadConfig(options.root);
    const apps = options.app ? [options.app] : Object.keys(config);
    if (!apps.length) throw new Error(`no modules in ${CONFIG}`);
    ts = loadTypeScript(options.tsRoot);
    let problems = [];
    for (const app of apps) {
      const { max, min } = config[app] ?? {};
      if (max == null && min == null) throw new Error(`module ${app} has no max/min in ${CONFIG}`);
      const args = { root: options.root, app, base: options.base, ts, max: max ?? Infinity, min };
      if (options.generate) {
        const found = generate(args);
        out.log(`complexity budget: wrote ${found.length} ${app} entries to ${ALLOWLIST}`);
      } else {
        problems.push(...check(args).map((p) => `[${app}] ${p}`));
      }
    }
    if (problems.length) {
      for (const p of problems) out.error(`complexity budget: ${p}`);
      return 1;
    }
    out.log(`complexity budget OK (${apps.join(", ")}): no changed function over module max, ${ALLOWLIST} is current`);
    return 0;
  } catch (error) {
    out.error(`complexity budget: ${error.message}`);
    return 2;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  process.exitCode = main(process.argv.slice(2));
}