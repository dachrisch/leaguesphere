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

/** Extra point / overtime score: one more point. */
export function PlusCircle(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 8v8M8 12h8" />
    </Svg>
  );
}

/** Penalty flag. */
export function Flag(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M6 21V4" />
      <path d="M6 4h11l-2.5 4L17 12H6" />
    </Svg>
  );
}

/** Interception: two sides meeting in the middle. */
export function Interception(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M3 12h7M7 9l3 3-3 3" />
      <path d="M21 12h-7M17 9l-3 3 3 3" />
      <path d="M12 5v14" />
    </Svg>
  );
}

/** First down: an arrow moving forward. */
export function ArrowRight(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M4 12h15M13 6l6 6-6 6" />
    </Svg>
  );
}

/** Safety: a shield. */
export function Shield(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M12 3l7 3v5.6c0 4.3-2.9 7.4-7 9.4-4.1-2-7-5.1-7-9.4V6l7-3Z" />
      <path d="M9 12.2l2.1 2.1 4-4.1" />
    </Svg>
  );
}

/** Timeout. */
export function Clock(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </Svg>
  );
}

/** Game clock: a stopwatch. */
export function Stopwatch(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="12" cy="13.5" r="7" />
      <path d="M12 10v3.5l2.2 1.5M9.5 3h5M12 3v3.5M18.5 6.5l1.5-1.5" />
    </Svg>
  );
}

/** A scrimmage play: the snap, drawn as a play triangle with the line. */
export function Play(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M6 4v16" />
      <path d="M10 7l9 5-9 5z" />
    </Svg>
  );
}

/** Fallback / period boundary: the referee's whistle. */
export function Whistle(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="10" cy="13" r="5" />
      <path d="M15 11h4l2 2-2 2h-4" />
      <path d="M10 8V5.5" />
    </Svg>
  );
}
