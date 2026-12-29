"use client";

// A description written in Project Budgeting. Line breaks are kept; a long one is cut after a few lines and can be opened.

import { useState, type CSSProperties } from "react";
import { useT } from "@/hooks/useI18n";

const LINES_SHOWN = 3;
const LINES_SHOWN_IN_SUMMARY = 2;
const LONG_TEXT_LENGTH = 200;

interface Props {
  text: string | undefined;
  /** In a summary card: always short, without the button (the card itself opens the full view). */
  isSummary?: boolean;
}

const clampedTo = (lines: number): CSSProperties => ({ display: "-webkit-box", WebkitLineClamp: lines, WebkitBoxOrient: "vertical", overflow: "hidden" });

export default function WorkDescription({ text, isSummary = false }: Props) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const shown = text?.trim();
  if (!shown) return null;
  const isLong = shown.length > LONG_TEXT_LENGTH || shown.split("\n").length > LINES_SHOWN;
  const clamp = isSummary ? clampedTo(LINES_SHOWN_IN_SUMMARY) : isLong && !isOpen ? clampedTo(LINES_SHOWN) : {};

  return (
    <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 2 }}>
      <div style={{ whiteSpace: "pre-line", overflowWrap: "break-word", ...clamp }}>{shown}</div>
      {isLong && !isSummary && (
        <button type="button" onClick={() => setIsOpen(!isOpen)} aria-expanded={isOpen}
          style={{ background: "none", border: 0, padding: "2px 0", font: "inherit", fontSize: 11, fontWeight: 600, color: "var(--primary)", cursor: "pointer" }}>
          {isOpen ? t("Collapse") : t("Show more")}
        </button>
      )}
    </div>
  );
}
