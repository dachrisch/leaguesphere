import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/**
 * A deep link scrolls the game card to the top of the viewport, where the
 * sticky site header covers it. jsdom has no layout, so guard the offset and
 * its header height against the header's own stylesheet.
 */
const root = existsSync(path.join(process.cwd(), "src/v2/styles.css"))
  ? process.cwd()
  : path.join(process.cwd(), "liveticker");
const styles = readFileSync(path.join(root, "src/v2/styles.css"), "utf8");
const header = readFileSync(
  path.join(root, "../league_manager/static/league_manager/css/site_header.css"),
  "utf8",
);

/** The phone value first, then the one of the 1200 px breakpoint. */
const headerHeights = (css) =>
  [...css.matchAll(/--ls-header-height:\s*(\d+px)/g)].map((match) => match[1]);

describe("deep link scroll offset", () => {
  it("keeps the card below the sticky site header", () => {
    expect(styles).toMatch(
      /\.lt-game-detail\s*\{[^}]*scroll-margin-top:\s*calc\(var\(--ls-header-height\) \+ \d+px\)/,
    );
  });

  it("uses the header's own heights and breakpoint", () => {
    expect(headerHeights(header)).toHaveLength(2);
    expect(headerHeights(styles)).toEqual(headerHeights(header));
    for (const css of [styles, header]) {
      expect(css).toMatch(
        /@media \(min-width: 1200px\) \{\s*[^{}]+\{\s*--ls-header-height/,
      );
    }
  });
});
