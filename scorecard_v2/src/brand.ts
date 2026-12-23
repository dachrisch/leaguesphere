/**
 * LeagueSphere brand constants for the app header (option D).
 *
 * The React apps keep their own header rather than embedding the Django
 * template, so the brand colours and the dark-surface assets are repeated here
 * instead of importing a shared package. Keep them in step with
 * `league_manager/static/league_manager/css/brand.css` and ADR 0034.
 */
export const BRAND = {
  navy: "#16294B",
  orange: "#FF8A00",
  cream: "#F3EEE2",
  coral: "#E4572E",
} as const;

/** Logo assets served by Django; dark surfaces take the on-dark mark. */
export const BRAND_ASSETS = {
  markOnDark: "/static/league_manager/brand/logo-ball-swoosh-on-dark.svg",
  wordmarkLight: "/static/league_manager/brand/logo-wordmark-light.svg",
} as const;
