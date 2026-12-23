import { useEffect, useId, useRef, useState } from "react";
import type { MouseEvent, ReactNode } from "react";

interface ActionMenuProps {
  /** Accessible name of the disclosure trigger. */
  label: string;
  /** Icon shown in the trigger at every width. */
  icon: ReactNode;
  /** Optional visible label next to the icon (hidden on phones by CSS). */
  text?: string;
  /** Which edge of the trigger the popover aligns to. */
  align?: "left" | "right";
  /** Ordinary buttons and links in Tab order. */
  children: ReactNode;
}

/**
 * Disclosure popover: a real button with `aria-expanded` / `aria-controls`
 * and a popover of ordinary buttons and links (no `role="menu"`). Closes on
 * Escape, outside pointer press and after choosing an action; Escape and
 * choosing return focus to the trigger, an outside press leaves focus alone.
 */
export function ActionMenu({
  label,
  icon,
  text,
  align = "right",
  children,
}: ActionMenuProps) {
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const popoverId = useId();

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      triggerRef.current?.focus();
    };
    const onPointerDown = (event: PointerEvent) => {
      const path = event.composedPath();
      if (path.includes(triggerRef.current as EventTarget)) return;
      if (path.includes(popoverRef.current as EventTarget)) return;
      setOpen(false);
    };
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("pointerdown", onPointerDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open]);

  const onPopoverClick = (event: MouseEvent<HTMLDivElement>) => {
    const target = event.target as Element;
    if (!target.closest("button, a")) return;
    setOpen(false);
    triggerRef.current?.focus();
  };

  return (
    <div className={text ? "lt-action-menu lt-action-menu-labelled" : "lt-action-menu"}>
      <button
        ref={triggerRef}
        type="button"
        className="lt-action-trigger"
        aria-label={label}
        title={label}
        aria-expanded={open}
        aria-controls={popoverId}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="lt-action-icon" aria-hidden="true">
          {icon}
        </span>
        {text && <span className="lt-action-text">{text}</span>}
      </button>
      <div
        ref={popoverRef}
        id={popoverId}
        className={
          align === "left"
            ? "lt-action-popover lt-action-popover-left"
            : "lt-action-popover"
        }
        hidden={!open}
        onClick={onPopoverClick}
      >
        {open && children}
      </div>
    </div>
  );
}
