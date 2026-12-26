/**
 * LeagueSphere's logo files for the app header (ADR 0034), served by Django
 * and precached by the service worker (`PRECACHE_ASSETS` in views.py). The
 * brand colours come with the shared `site_header.css`.
 */
export const BRAND_ASSETS = {
  markOnDark: "/static/league_manager/brand/logo-ball-swoosh-on-dark.svg",
  wordmarkLight: "/static/league_manager/brand/logo-wordmark-light.svg",
} as const;
