"use client";

// The width of the left panel on a page with two panels side by side, which people can drag wider or narrower. The choice is
// remembered in this browser. A window that becomes too small only shows the panel narrower; the chosen width comes back later.

import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

export interface SplitLimits {
  /** Where the browser remembers the width. */
  storageKey: string;
  defaultWidth: number;
  minWidth: number;
  /** What the right panel always keeps. */
  minRightWidth: number;
}

export const SPLIT_GAP = 16;
const KEY_STEP = 24;

/** The widest the left panel may become. The default always fits, so a small window looks the way it did without resizing. */
export function maxSplitWidth(containerWidth: number, { defaultWidth, minRightWidth }: SplitLimits): number {
  return Math.max(defaultWidth, Math.floor(containerWidth - SPLIT_GAP - minRightWidth));
}

function readStoredWidth(storageKey: string): number | null {
  if (typeof window === "undefined") return null;
  try {
    const width = Number(window.localStorage.getItem(storageKey));
    return Number.isFinite(width) && width > 0 ? width : null;
  } catch {
    return null;
  }
}

function storeWidth(storageKey: string, width: number): void {
  try {
    window.localStorage.setItem(storageKey, String(width));
  } catch {
    // Storage can be switched off (private browsing). Resizing still works; it is just not remembered.
  }
}

export function useSplitWidth(limits: SplitLimits) {
  const { storageKey, defaultWidth, minWidth } = limits;
  const [chosenWidth, setChosenWidth] = useState(() => readStoredWidth(storageKey) ?? defaultWidth);
  const [container, setContainer] = useState<HTMLElement | null>(null);
  const [containerWidth, setContainerWidth] = useState<number | null>(null);
  const drag = useRef<{ startX: number; startWidth: number; direction: number; width: number } | null>(null);

  useEffect(() => {
    if (!container || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(entries => setContainerWidth(entries[0].contentRect.width));
    observer.observe(container);
    return () => observer.disconnect();
  }, [container]);

  // Not measured yet: trust the chosen width.
  const maxWidth = containerWidth === null ? Math.max(defaultWidth, chosenWidth) : maxSplitWidth(containerWidth, limits);
  const clamp = (width: number) => Math.round(Math.min(maxWidth, Math.max(minWidth, width)));
  const width = clamp(chosenWidth);
  // In a right-to-left language the panel sits on the right, so moving left makes it wider.
  const directionNow = () => (container && getComputedStyle(container).direction === "rtl" ? -1 : 1);

  function choose(next: number) {
    const chosen = clamp(next);
    setChosenWidth(chosen);
    storeWidth(storageKey, chosen);
  }

  const toggle = () => choose(width > defaultWidth ? defaultWidth : maxWidth);

  function finishDrag() {
    const last = drag.current;
    drag.current = null;
    if (last && last.width !== last.startWidth) storeWidth(storageKey, last.width);
  }

  const handleProps = {
    onPointerDown(event: PointerEvent<HTMLDivElement>) {
      if (event.button !== 0) return;
      event.currentTarget.setPointerCapture(event.pointerId);
      drag.current = { startX: event.clientX, startWidth: width, direction: directionNow(), width };
    },
    onPointerMove(event: PointerEvent<HTMLDivElement>) {
      if (!drag.current) return;
      const { startX, startWidth, direction } = drag.current;
      drag.current.width = clamp(startWidth + (event.clientX - startX) * direction);
      setChosenWidth(drag.current.width);
    },
    onPointerUp: finishDrag,
    onPointerCancel: finishDrag,
    onDoubleClick: toggle,
    onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
      const actions: Record<string, () => void> = {
        ArrowLeft: () => choose(width - KEY_STEP * directionNow()),
        ArrowRight: () => choose(width + KEY_STEP * directionNow()),
        Home: () => choose(minWidth),
        End: () => choose(maxWidth),
        Enter: toggle,
      };
      const action = actions[event.key];
      if (!action) return;
      event.preventDefault();
      action();
    },
  };

  return { width, maxWidth, setContainer, handleProps };
}
