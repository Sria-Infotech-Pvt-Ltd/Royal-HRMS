"use client";

import { useT } from "@/hooks/useI18n";
import "./suggestIconButton.css";

interface Props {
  onClick: () => void;
  /** What a click does, or why it cannot do it yet: the tooltip. */
  title?: string;
  /** "waiting": nothing to suggest from yet (faded; a click says why). "done": the field already holds the suggestion. */
  state?: "ready" | "waiting" | "done";
  isLoading?: boolean;
  /** Beside the field instead of inside it: for drop-downs, whose right edge holds their own arrow. */
  isBeside?: boolean;
}

/**
 * The small AI icon that fills a field in (display name, place of birth, city, state ...). Put it after the input inside a
 * <div className="ai-field">. Deliberately never `disabled`: a dead icon gives no reason, a click on a faded one does.
 */
export default function SuggestIconButton({ onClick, title, state = "ready", isLoading = false, isBeside = false }: Props) {
  const t = useT();
  const name = state === "done" ? t("Filled") : t("Suggest");
  const className = ["ai-suggest", state !== "ready" && `is-${state}`, isBeside && "is-beside"].filter(Boolean).join(" ");
  const icon = isLoading ? "ti-loader-2 spin" : state === "done" ? "ti-circle-check" : "ti-sparkles";
  return (
    <button type="button" onClick={onClick} className={className} aria-label={name} aria-busy={isLoading} title={title ?? name}>
      <i className={`ti ${icon}`} aria-hidden="true" />
    </button>
  );
}
