import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const root = existsSync(path.join(process.cwd(), "src/v2/styles.css"))
  ? process.cwd()
  : path.join(process.cwd(), "liveticker");
const styles = readFileSync(path.join(root, "src/v2/styles.css"), "utf8");

describe("v2 score card action styles", () => {
  it("keeps the live dot in the flex row with its full size and pulse", () => {
    expect(styles).toMatch(/\.lt-board-meta\s*\{[^}]*display:\s*flex/);
    expect(styles).toMatch(
      /\.lt-live-dot\s*\{[^}]*width:\s*6px[^}]*height:\s*6px/s,
    );
    expect(styles).toMatch(/\.lt-live-dot\s*\{[^}]*animation:\s*lt-pulse/);
    expect(styles).not.toMatch(/\.lt-board-meta-text\s*\{[^}]*overflow:\s*hidden/);
  });

  it("gives the button and link entries in every action menu the same type", () => {
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-action-item\s*\{[^}]*font-size:\s*13px/,
    );
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-action-item\s*\{[^}]*font-weight:\s*600/,
    );
    expect(styles).not.toMatch(/^\.lt-action-item\s*\{/m);
  });

  it("keeps the board typography on the meta text so actions inherit body text", () => {
    expect(styles).not.toMatch(
      /\.lt-board-head\s*\{[^}]*text-transform:\s*uppercase/,
    );
    expect(styles).not.toMatch(
      /\.lt-board-head\s*\{[^}]*letter-spacing:\s*0\.07em/,
    );
    expect(styles).not.toMatch(
      /\.lt-action-popover\s*\{[^}]*text-transform:\s*none/,
    );
    expect(styles).not.toMatch(
      /\.lt-action-popover\s*\{[^}]*letter-spacing:\s*normal/,
    );
  });

  it("keeps the feedback toast absolutely positioned so it cannot shift the layout", () => {
    expect(styles).toMatch(/\.lt-action-status\s*\{[^}]*position:\s*absolute/);
  });
});
