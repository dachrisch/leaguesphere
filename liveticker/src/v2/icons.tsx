/**
 * The v2 ticker's icon set: small, inline, stroke-only SVGs.
 *
 * Every icon inherits `currentColor`, is `aria-hidden` (the visible label
 * next to it carries the meaning) and defaults to 20px. Recreated from the
 * visual style of `scorecard_v2/src/components/icons.tsx` — never imported
 * from there (no cross-app source imports).
 */
import type { ReactNode } from "react";

export interface IconProps {
  /** Rendered width/height in px; the viewBox stays 24×24. */
  size?: number;
  className?: string;
}

interface SvgProps extends IconProps {
  children: ReactNode;
}

function Svg({ children, size = 20, className }: SvgProps) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      fill="none"
      focusable="false"
      height={size}
      stroke="currentColor"
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      viewBox="0 0 24 24"
      width={size}
    >
      {children}
    </svg>
  );
}

/** American football: tilted ball with laces. */
export function Football(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M4.6 19.4c-2.3-2.3-2.3-7.4 1-10.7s8.4-3.3 10.7-1 2.3 7.4-1 10.7-8.4 3.3-10.7 1Z" />
      <path d="m8 16 8-8M10.5 11.5l2 2M12 10l2 2M9 13l2 2" />
    </Svg>
  );
}
