// @ts-check
/**
 * Shared i18n guard for the frontend flat configs: raw JSX text containing a
 * letter must come from t(). It merges into the `no-restricted-syntax` rule
 * of another config block (for example `noHandWrittenApiTypes()`), because a
 * later flat-config block replaces the whole rule array.
 */

export const JSX_LITERAL_RULE = {
  selector: "JSXText[value=/[A-Za-zÄÖÜäöüß]/]",
  message: "Wrap user-facing JSX text in t() (i18n guard).",
};

/**
 * Append the JSX literal selector to `config`'s `no-restricted-syntax` rule.
 * @template T
 * @param {T} config
 * @param {string[]} [ignores] additional files the guard (and this config) skips
 * @returns {T}
 */
export function withJsxLiteralGuard(config, ignores = []) {
  const rules = { ...(config?.rules ?? {}) };
  const existing = rules["no-restricted-syntax"];
  const selectors =
    Array.isArray(existing) && existing[0] === "error"
      ? existing.slice(1)
      : existing
        ? [existing]
        : [];
  rules["no-restricted-syntax"] = ["error", ...selectors, JSX_LITERAL_RULE];
  return {
    ...config,
    ignores: [...(config?.ignores ?? []), ...ignores],
    rules,
  };
}
