"use client";

// Two panels side by side with a divider between them that can be dragged. Give it the two panels as children. The width lives in
// here, so dragging moves the panels without drawing their contents again (a long tree would make it slow). On a phone the panels
// stack and the divider is hidden.

import type { ReactNode } from "react";
import { SPLIT_GAP, useSplitWidth, type SplitLimits } from "@/hooks/useSplitWidth";
import "./resizableSplit.css";

interface Props extends SplitLimits {
  /** false: the first panel takes the whole width and there is no divider. */
  isSplit: boolean;
  /** Says what the divider does: its tooltip, and its name for screen readers. */
  handleLabel: string;
  className?: string;
  children: ReactNode;
}

export default function ResizableSplit({ isSplit, handleLabel, className = "", children, ...limits }: Props) {
  const { width, maxWidth, setContainer, handleProps } = useSplitWidth(limits);
  return (
    <div ref={setContainer} className={`split ${className}`} style={{ gap: SPLIT_GAP, gridTemplateColumns: isSplit ? `${width}px minmax(0, 1fr)` : "minmax(0, 1fr)" }}>
      {children}
      {isSplit && (
        <div className="split-handle" style={{ insetInlineStart: width, width: SPLIT_GAP }} role="separator" tabIndex={0} aria-orientation="vertical"
          aria-label={handleLabel} title={handleLabel} aria-valuenow={width} aria-valuemin={limits.minWidth} aria-valuemax={maxWidth} {...handleProps}>
          <span className="split-grip" />
        </div>
      )}
    </div>
  );
}
