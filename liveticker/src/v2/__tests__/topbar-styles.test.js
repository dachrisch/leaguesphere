import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Guard the phone header: at 390px the league must remain a readable line
 * above the title instead of being hidden by a media query.
 */
const root = existsSync(path.join(process.cwd(), "src/v2/styles.css"))
  ? process.cwd()
  : path.join(process.cwd(), "liveticker");
const styles = readFileSync(path.join(root, "src/v2/styles.css"), "utf8");

describe("v2 topbar styles", () => {
  it("never hides the league", () => {
    expect(styles).not.toMatch(/\.lt-topbar-league[^{}]*\{[^{}]*display:\s*none/);
  });

  it("stacks league and title in the phone breakpoint", () => {
    const start = styles.indexOf("@media (max-width: 639px)");
    expect(start).toBeGreaterThan(-1);
    const block = styles.slice(start, styles.indexOf("\n}\n", start));

    expect(block).toMatch(/\.lt-topbar-id\s*\{[^}]*flex-direction:\s*column/);
    expect(block).toMatch(/\.lt-topbar-league\s*\{[^}]*font-size:\s*11px/);
  });

  it("keeps one breakpoint convention: phones below 640, desktop from 640", () => {
    expect(styles).not.toMatch(/@media[^{]*\(max-width:\s*640px\)/);
    expect(styles).toMatch(/@media \(max-width: 639px\)/);
    expect(styles).toMatch(/@media \(min-width: 640px\)/);
  });

  it("out-specifies the paragraph reset for the possession gap", () => {
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-possession\s*\{[^}]*margin-top:\s*3px/,
    );
    expect(styles).not.toMatch(/^\.lt-possession\s*\{/m);
  });

  it("keeps the title one ellipsised line", () => {
    expect(styles).toMatch(/\.lt-topbar-title\s*\{[^}]*text-overflow:\s*ellipsis/);
    expect(styles).toMatch(/\.lt-topbar-title\s*\{[^}]*white-space:\s*nowrap/);
  });

  it("gives the connection line a clear gap above the header", () => {
    expect(styles).toMatch(/\.lt-connection\s*\{[^}]*margin:[^;]*8px/);
  });

  it("puts the details line on its own full-width row below the title row", () => {
    const start = styles.indexOf("@media (max-width: 639px)");
    const block = styles.slice(start, styles.indexOf("\n}\n", start));
    expect(block).toMatch(/\.lt-action-text\s*\{[^}]*display:\s*none/);
    expect(styles).toMatch(/\.lt-topbar-meta\s*\{[^}]*margin-top:\s*4px/);
  });

  it("keeps the calendar menu flush with the header", () => {
    expect(styles).not.toMatch(/\.lt-calendar\s*\{[^}]*margin-top:\s*12px/);
  });

  it("sizes the popover with existing tokens and never wider than the viewport", () => {
    expect(styles).toMatch(
      /\.lt-action-popover\s*\{[^}]*border:\s*1px solid var\(--lt-line-strong\)/,
    );
    expect(styles).toMatch(
      /\.lt-action-popover\s*\{[^}]*border-radius:\s*var\(--lt-radius-sm\)/,
    );
    expect(styles).toMatch(
      /\.lt-action-popover\s*\{[^}]*background:\s*var\(--lt-surface\)/,
    );
    expect(styles).toMatch(/\.lt-action-popover\s*\{[^}]*width:\s*260px/);
    expect(styles).toMatch(
      /\.lt-action-popover\s*\{[^}]*max-width:\s*calc\(100vw - 24px\)/,
    );
    expect(styles).toMatch(/\.lt-action-item\s*\{[^}]*min-height:\s*44px/);
    expect(styles).toMatch(/\.lt-action-trigger\s*\{[^}]*min-height:\s*44px/);
  });

  it("gives header triggers the old surface and border but leaves card triggers borderless", () => {
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-topbar \.lt-action-trigger\s*\{[^}]*border-color:\s*var\(--lt-line\)/,
    );
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-topbar \.lt-action-trigger\s*\{[^}]*background:\s*var\(--lt-surface\)/,
    );
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-action-trigger\s*\{[^}]*border:\s*1px solid transparent/,
    );
    expect(styles).not.toMatch(
      /\.lt-board-head[^{}]*\.lt-action-trigger\s*\{[^}]*background:/,
    );
  });

  it("centres the one-line halves label on desktop with no halves table", () => {
    const start = styles.indexOf("@media (min-width: 640px)");
    const block = styles.slice(start, styles.indexOf("\n}\n", start));
    expect(block).toMatch(/\.lt-halves-line\s*\{[^}]*text-align:\s*center/);
    expect(styles).not.toMatch(/\.lt-halves\s*\{/);
    expect(styles).not.toMatch(/\.lt-board-card\s*\{[^}]*overflow:\s*hidden/);
  });

  it("lets the team-specific possession colour out-specify the base rule without !important", () => {
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-team-home \.lt-possession\s*\{[^}]*color:\s*#c0392b/,
    );
    expect(styles).toMatch(
      /#liveticker-v2-app \.lt-team-away \.lt-possession\s*\{[^}]*color:\s*#198754/,
    );
    expect(styles).not.toMatch(/color:[^;]*!important/);
  });

  it("gives the field SVG a full-width 56px box and a spaced bar", () => {
    expect(styles).toMatch(/\.lt-field-svg\s*\{[^}]*width:\s*100%/);
    expect(styles).toMatch(/\.lt-field-svg\s*\{[^}]*height:\s*56px/);
    expect(styles).toMatch(/\.lt-field-bar\s*\{[^}]*margin:\s*12px/);
  });

  it("makes the header schedule link recognisable and touch-friendly", () => {
    expect(styles).toMatch(/\.lt-topbar-schedule\s*\{[^}]*min-height:\s*44px/);
    expect(styles).toMatch(
      /\.lt-topbar-schedule\s*\{[^}]*text-decoration:\s*underline/,
    );
    expect(styles).not.toMatch(/\.lt-stats-halves\s*\{/);
  });

  it("keeps the schedule tap area from adding height or covering the live tabs", () => {
    expect(styles).toMatch(
      /\.lt-topbar-schedule\s*\{[^}]*margin-block:\s*-20px -8px/,
    );
    expect(styles).not.toMatch(
      /\.lt-topbar-schedule\s*\{[^}]*padding:\s*0 4px/,
    );
  });
});
