/**
 * Option D brand tokens for the passcheck header.
 *
 * Shared brand variables live in `league_manager/static/league_manager/css/brand.css`
 * (lane L0); this app keeps its own copy so no shared package or cross-app import is
 * needed for the runtime header.
 */
export const BRAND = {
  navy: '#16294B',
  orange: '#FF8A00',
  cream: '#F3EEE2',
  coral: '#E4572E',
} as const;

export const BRAND_ASSETS = {
  ballOnDark: '/static/league_manager/brand/logo-ball-swoosh-on-dark.svg',
  wordmarkLight: '/static/league_manager/brand/logo-wordmark-light.svg',
} as const;
