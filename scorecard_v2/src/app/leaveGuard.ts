/**
 * Ask before browser back / swipe-back leaves an open game.
 *
 * The app is a single page and rewrites its URL with `replaceState`, so it
 * owns no history stack. A sentinel entry is pushed once per game: the first
 * back lands on the previous entry and fires `popstate`, where the official
 * can cancel (push a fresh sentinel at the *current* URL) or confirm (go back
 * once more to the real target). Cleanup pops the sentinel so setup→tracking
 * →finalize cannot stack them. No `beforeunload`: #2204 removed the leave-site
 * prompt because every write is already in the outbox.
 */
export function installLeaveGuard(
  active: boolean,
  message: string,
): () => void {
  if (!active) {
    return () => {};
  }

  const pushSentinel = (): void => {
    globalThis.history.pushState(
      { scorecardGuard: true },
      "",
      globalThis.location.href,
    );
  };
  pushSentinel();

  let leaving = false;
  const detach = (): void => {
    globalThis.removeEventListener("popstate", onPopState);
  };
  const onPopState = (): void => {
    if (leaving) { // pragma: no branch -- the listener is detached on confirm, so a second pop cannot reach it
      return;
    }
    if (globalThis.confirm(message)) {
      leaving = true;
      // The popstate already left the sentinel; do not pop again here.
      detach();
      globalThis.history.back();
      return;
    }
    pushSentinel();
  };

  globalThis.addEventListener("popstate", onPopState);

  function cleanup(): void {
    detach();
    if (!leaving && globalThis.history.state?.scorecardGuard === true) {
      // Pop our own sentinel; the listener is gone, so this is silent.
      globalThis.history.back();
    }
  }

  return cleanup;
}
