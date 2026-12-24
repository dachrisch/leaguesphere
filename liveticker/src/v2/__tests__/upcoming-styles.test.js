import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const root = existsSync(path.join(process.cwd(), "src/v2/styles.css"))
  ? process.cwd()
  : path.join(process.cwd(), "liveticker");
const styles = readFileSync(path.join(root, "src/v2/styles.css"), "utf8");

describe("v2 upcoming panel styles", () => {
  it("limits the panel heading rule so the follow sheet keeps its own title style", () => {
    expect(styles).not.toMatch(/\.lt-no-live\s+h2\s*\{/);
    expect(styles).toMatch(
      /\.lt-no-live-title\s*\{[^}]*font-family:\s*var\(--lt-display\)/,
    );
    expect(styles).toMatch(
      /\.lt-sheet-title\s*\{[^}]*font-size:\s*18px/,
    );
  });

  it("lines the bell up with the countdown", () => {
    expect(styles).toMatch(
      /\.lt-no-live-side\s*\{[^}]*align-items:\s*center/,
    );
  });
});
