"use client";

// The profile panel's footer while skills are being edited. It takes the place of the panel's normal footer, outside the
// scrolling body, so it is always visible and never covers anything.

import { useT } from "@/hooks/useI18n";
import type { SkillsEditor } from "@/hooks/useSkillsEditor";

export default function SkillsEditFooter({ editor }: { editor: SkillsEditor }) {
  const t = useT();
  return (
    <div className="dfoot skills-foot">
      {editor.error && <span className="skills-foot-error" role="alert"><i className="ti ti-alert-circle" aria-hidden="true" /> {editor.error}</span>}
      <span className="spacer" />
      <button type="button" className="rvbtn" disabled={editor.isSaving} onClick={editor.cancel}>{t("Cancel")}</button>
      <button type="button" className="rvbtn pri" disabled={editor.isSaving || !editor.isDirty} aria-busy={editor.isSaving} onClick={editor.save}>
        {editor.isSaving ? <><i className="ti ti-loader-2 animate-spin" aria-hidden="true" /> {t("Saving…")}</> : t("Save Changes")}
      </button>
    </div>
  );
}
