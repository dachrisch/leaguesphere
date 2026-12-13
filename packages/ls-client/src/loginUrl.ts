/**
 * Where an SPA sends a session that expired while its bundle was running
 * (#3021).
 *
 * A static bundle cannot know where the Django URLconf puts the login page, so
 * it never hard-codes the route: the host template renders `{% url "login" %}`
 * into the page (see `gameday_designer/templates/gameday_designer/index.html`)
 * and the app reads it back here. Pages that run the bundle without that
 * template (unit tests, an isolated dev server) fall back to the route this
 * project serves.
 *
 * The route travels as a plain page global rather than as a `json_script`
 * payload read through the DOM: CodeQL's `js/xss-through-dom` treats DOM text
 * as untrusted for a `location.href` assignment, and no sanitizer makes that
 * two-hop flow worth endorsing. A server-rendered global keeps the navigation
 * out of the DOM's hands.
 */
export const DEFAULT_LOGIN_URL = '/login/';

declare global {
  interface Window {
    /** Rendered by the host template; a path such as `/login/`. */
    __LS_LOGIN_URL__?: string;
  }
}

/** The login route the page carries, else `DEFAULT_LOGIN_URL`. */
export function readLoginUrl(
  page: Pick<Window, '__LS_LOGIN_URL__'> = window
): string {
  return page.__LS_LOGIN_URL__ || DEFAULT_LOGIN_URL;
}
