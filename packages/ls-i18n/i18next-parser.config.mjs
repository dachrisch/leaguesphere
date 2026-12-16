// Shared i18next-parser configuration for LeagueSphere frontend apps.
//
// Apps run the parser from their own directory:
//
//   i18next 'src/**/*.{ts,tsx,js,jsx}' '!src/**/__tests__/**' \
//     --config ../packages/ls-i18n/i18next-parser.config.mjs
//
// When `--config` is passed, i18next-parser resolves `input` globs relative to
// the config file, not the app, so app scripts pass their globs on the command
// line. `output` is always resolved from the working directory.

export default {
  input: ['src/**/*.{ts,tsx,js,jsx}', '!src/**/__tests__/**'],
  output: 'src/i18n/locales/$LOCALE/$NAMESPACE.json',
  locales: ['de', 'en'],
  defaultNamespace: 'ui',
  namespaceSeparator: ':',
  keySeparator: '.',
  pluralSeparator: '_',
  contextSeparator: '_',
  keepRemoved: false,
  sort: true,
  createOldCatalogs: false,
};
