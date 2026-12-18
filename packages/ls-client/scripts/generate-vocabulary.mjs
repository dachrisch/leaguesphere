#!/usr/bin/env node
/**
 * Generate `src/vocabulary.ts` from the backend sport definition (Phase 8, V2).
 *
 * The sport JSON is the source of truth: `wire` is the persisted
 * `TeamLog.event` value and must never change. Output is deterministic so the
 * freshness check can diff it.
 *
 * Usage: node scripts/generate-vocabulary.mjs <sport.json> <out.ts>
 */
import { readFileSync, writeFileSync } from 'node:fs';

const [, , inputPath, outputPath] = process.argv;
if (!inputPath || !outputPath) {
  console.error('usage: generate-vocabulary.mjs <sport.json> <out.ts>');
  process.exit(2);
}

const definition = JSON.parse(readFileSync(inputPath, 'utf8'));
if (!Array.isArray(definition.events) || definition.events.length === 0) {
  console.error(`${inputPath}: the sport definition has no events list`);
  process.exit(1);
}

/** A single-quoted TypeScript string literal. */
const quote = (value) =>
  `'${String(value).replace(/\\/g, '\\\\').replace(/'/g, "\\'")}'`;

const lines = [
  '/**',
  ' * This file is generated from gameevents/sport/flag_football_5v5.json by',
  ' * packages/ls-client/scripts/generate-vocabulary.mjs. Do not edit it by hand;',
  ' * run `npm run generate:vocabulary` and commit the result.',
  ' */',
  '',
  'export const EVENTS = {',
  ...definition.events.map(
    (event) =>
      `  ${event.code}: { wire: ${quote(event.wire)}, label: ${quote(event.label)} },`
  ),
  '} as const;',
  '',
  'export type EventCode = keyof typeof EVENTS;',
  '',
  'export const EVENT_CODES = [',
  ...definition.events.map((event) => `  ${quote(event.code)},`),
  '] as const;',
  '',
  '/** The persisted `TeamLog.event` name of a stable code. */',
  'export function wireOf(code: EventCode): string {',
  '  return EVENTS[code].wire;',
  '}',
  '',
  '/** The display label of a stable code. */',
  'export function labelOf(code: EventCode): string {',
  '  return EVENTS[code].label;',
  '}',
  '',
  '/** The stable catalog key of a code (`event.<code>`). */',
  'export function eventLabelKey(code: EventCode): string {',
  '  return `event.${code}`;',
  '}',
  '',
];

writeFileSync(outputPath, lines.join('\n'));
