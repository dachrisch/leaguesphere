// @ts-check
/**
 * N5 gate G8 (Phase 8, dachrisch/leaguesphere#2730): no hand-written API types.
 *
 * `src/api-types.ts` exports a friendly name for every generated OpenAPI
 * component an app reads (`Gameday`, `Team`, `GameLog`, ...). An app may alias
 * such a type or narrow it (`type Gameday = Pick<ApiGameday, 'id'>`), but it
 * may not declare its own shape under the same name (an interface, a class,
 * or an object type, also nullable, as an array or wrapped in a generic):
 * that is the duplicate the generated types replace. The names are read from `api-types.ts`, so a
 * new export is guarded without touching this file.
 *
 * Every TypeScript app adds `noHandWrittenApiTypes()` to its flat config. A
 * payload that really differs from the generated component is a contract
 * finding: give it its own name, or disable the line with the finding as the
 * reason (`// eslint-disable-next-line no-restricted-syntax -- ...`).
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const API_TYPES = path.join(path.dirname(fileURLToPath(import.meta.url)), '..', 'src', 'api-types.ts');

/**
 * The type names `api-types.ts` exports.
 *
 * @param {string} [source] the module text; read from disk by default
 * @returns {string[]}
 */
export function generatedApiTypeNames(source = readFileSync(API_TYPES, 'utf-8')) {
  return [...source.matchAll(/^export type (\w+)\b/gm)].map((match) => match[1]);
}

/**
 * The flat-config block that rejects a hand-written shape under a generated
 * API type name in an app's `src/` (tests excluded).
 *
 * @param {string[]} [names] the guarded names; `api-types.ts` by default
 */
export function noHandWrittenApiTypes(names = generatedApiTypeNames()) {
  const name = `/^(${names.join('|')})$/`;
  const message =
    'Hand-written shape under a generated API type name (Phase 8, G8): alias or ' +
    "narrow the ls-client type instead (`type X = ApiX`, `Pick<ApiX, ...>`). A " +
    'payload that differs is a contract finding: give it its own name, or ' +
    'disable this line with the finding as the reason.';
  return {
    files: ['src/**/*.{ts,tsx}'],
    ignores: ['src/**/*.test.{ts,tsx}', 'src/**/*.spec.{ts,tsx}', 'src/**/__tests__/**'],
    rules: {
      'no-restricted-syntax': [
        'error',
        { selector: `TSInterfaceDeclaration[id.name=${name}]`, message },
        {
          selector: `TSTypeAliasDeclaration[id.name=${name}] > TSTypeLiteral.typeAnnotation`,
          message,
        },
        // The same shape made nullable or wrapped: `{ ... } | null`,
        // `{ ... }[]`, `Readonly<{ ... }>`. An intersection over a named type
        // stays allowed (it narrows or extends the generated one).
        { selector: `TSTypeAliasDeclaration[id.name=${name}] > TSUnionType > TSTypeLiteral`, message },
        { selector: `TSTypeAliasDeclaration[id.name=${name}] > TSArrayType > TSTypeLiteral`, message },
        {
          selector: `TSTypeAliasDeclaration[id.name=${name}] > TSTypeReference > TSTypeParameterInstantiation > TSTypeLiteral`,
          message,
        },
        { selector: `ClassDeclaration[id.name=${name}]`, message },
      ],
    },
  };
}
