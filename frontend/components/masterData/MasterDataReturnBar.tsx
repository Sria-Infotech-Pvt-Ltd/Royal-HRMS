"use client";

// Shown above a maintenance page that was opened with "(+) Add" from a form: what to do here, and the way back.

import { createPortal } from "react-dom";
import { useT } from "@/hooks/useI18n";
import { RETURN_BAR_CLASS, useMasterDataReturn, type ReturnPhase } from "@/hooks/useMasterDataReturn";
import { MASTER_DATA } from "@/lib/masterData";

const MESSAGES: Record<Exclude<ReturnPhase, "hidden">, string> = {
  adding: "Add the new {name} here. Your form is still open in the other tab.",
  returning: "Saved. Taking you back to your form…",
  saved: "Saved. It is now in the list on your form.",
  cannotClose: "You can close this tab. Your form is still open in the other tab.",
};

export default function MasterDataReturnBar() {
  const t = useT();
  const { kind, phase, goBack, stay, dismiss } = useMasterDataReturn();
  if (!kind || phase === "hidden") return null;

  const isSaved = phase !== "adding";
  // About to leave: shown above any pop-up the page opened after saving, so "Stay here" can always be reached.
  const isFloating = phase === "returning" || phase === "cannotClose";
  const bar = (
    <div className={`${RETURN_BAR_CLASS}${isSaved ? " is-saved" : ""}${isFloating ? " is-floating" : ""}`} role="status">
      <i className={`ti ${isSaved ? "ti-circle-check" : "ti-arrow-back-up"}`} aria-hidden="true" />
      <span className="master-return-text">{t(MESSAGES[phase], { name: t(MASTER_DATA[kind].label) })}</span>
      <span className="master-return-actions">
        {phase === "returning" && <button type="button" className="btn btn-ghost btn-sm" onClick={stay}>{t("Stay here")}</button>}
        {phase === "cannotClose"
          ? <button type="button" className="btn btn-ghost btn-sm" onClick={dismiss}>{t("Dismiss")}</button>
          : <button type="button" className="btn btn-filled btn-sm" onClick={goBack}>{t("Back to your form")}</button>}
      </span>
    </div>
  );
  return isFloating ? createPortal(bar, document.body) : bar;
}
