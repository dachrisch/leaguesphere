// @vitest-environment node
// N5 gate G8 (#2730): the shared ESLint block against hand-written API types.
import { Linter } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, expect, it } from 'vitest';

import { generatedApiTypeNames, noHandWrittenApiTypes } from '../eslint/apiTypes.mjs';

function lint(code, filename = 'src/types.ts') {
  const linter = new Linter({ configType: 'flat' });
  return linter
    .verify(
      code,
      [{ files: ['**/*.ts'], languageOptions: { parser: tseslint.parser } }, noHandWrittenApiTypes()],
      filename,
    )
    .map((message) => `${message.line}:${message.ruleId}`);
}

describe('generatedApiTypeNames', () => {
  it('reads every friendly name api-types.ts exports', () => {
    expect(generatedApiTypeNames()).toEqual([
      'Gameday',
      'GamedayList',
      'Gameinfo',
      'GameLog',
      'Team',
      'TeamDirectoryEntry',
      'User',
      'CurrentUser',
    ]);
  });

  it('ignores re-export lists', () => {
    expect(generatedApiTypeNames("export type { components } from './x';\n")).toEqual([]);
  });
});

describe('noHandWrittenApiTypes', () => {
  it('rejects an interface or an object type under a generated name', () => {
    expect(
      lint(
        [
          'export interface Gameday { id: number }',
          'export type Team = { name: string };',
          'interface GameLog { gameId: number }',
        ].join('\n'),
      ),
    ).toEqual(['1:no-restricted-syntax', '2:no-restricted-syntax', '3:no-restricted-syntax']);
  });

  it('rejects the same shape made nullable, an array, wrapped or a class', () => {
    expect(
      lint(
        [
          'export type Gameinfo = { id: number } | null;',
          'export type GamedayList = { id: number }[];',
          'export type TeamDirectoryEntry = Readonly<{ id: number }>;',
          'export class CurrentUser { id = 1 }',
        ].join('\n'),
      ),
    ).toEqual([
      '1:no-restricted-syntax',
      '2:no-restricted-syntax',
      '3:no-restricted-syntax',
      '4:no-restricted-syntax',
    ]);
  });

  it('accepts aliases, narrowings and other names', () => {
    expect(
      lint(
        [
          "import type { Gameday as ApiGameday, Team as ApiTeam } from 'ls-client';",
          "export type Gameday = Pick<ApiGameday, 'id' | 'name'>;",
          'export type Team = ApiTeam;',
          'export type User = ApiTeam & { extra: boolean };',
          'export type Gameinfo = ApiTeam | null;',
          "export type GamedayList = Readonly<Pick<ApiGameday, 'id'>>;",
          'export interface Game { id: number }',
          'export type TeamRow = { name: string };',
        ].join('\n'),
      ),
    ).toEqual([]);
  });

  it('leaves tests alone', () => {
    expect(lint('export interface Gameday { id: number }', 'src/types.test.ts')).toEqual([]);
  });

  it('guards the names it is given', () => {
    const block = noHandWrittenApiTypes(['Only']);
    expect(block.rules['no-restricted-syntax'][1].selector).toBe(
      'TSInterfaceDeclaration[id.name=/^(Only)$/]',
    );
  });
});
