"use client";

// The bar at the end of the Employee Skills section while skills are being edited: what is unsaved, Cancel and Save Changes. It stays at
// the bottom of the panel while the section is on the screen, above the open skill list, so Save is in sight after every added skill.

import type { MouseEvent } from "react";
import { useT } from "@/hooks/useI18n";
import type { SkillsEditor } from "@/hooks/useSkillsEditor";

// The search box keeps the focus while the bar is clicked: losing it would close the open list and move the bar from under the pointer.
const keepFocus = (event: MouseEvent) => event.preventDefault();

function Status({ editor }: { editor: SkillsEditor }) {
  const t = useT();
  const { changeCount, error, isDirty } = editor;
  if (error) return <span className="skills-foot-error" role="alert"><i className="ti ti-alert-circle" aria-hidden="true" /> {error}</span>;
  if (!isDirty) return <span className="skills-foot-status">{t("Add or remove skills, then save.")}</span>;
  return (
    <span className="skills-foot-status is-dirty" role="status">
      {changeCount === 1 ? t("{count} unsaved change", { count: 1 }) : t("{count} unsaved changes", { count: changeCount })}
    </span>
  );
}

export default function SkillsEditFooter({ editor }: { editor: SkillsEditor }) {
  const t = useT();
  return (
    <div className={`skills-foot${editor.isDirty ? " is-dirty" : ""}`} onMouseDown={keepFocus}>
      <Status editor={editor} />
      <div className="skills-foot-actions">
        <button type="button" className="rvbtn" disabled={editor.isSaving} onClick={editor.cancel}>{t("Cancel")}</button>
        <button type="button" className="rvbtn pri" disabled={editor.isSaving || !editor.isDirty} aria-busy={editor.isSaving} onClick={editor.save}>
          {editor.isSaving
            ? <><i className="ti ti-loader-2 animate-spin" aria-hidden="true" /> {t("Saving…")}</>
            : <><i className="ti ti-device-floppy" aria-hidden="true" /> {t("Save Changes")}</>}
        </button>
      </div>
    </div>
  );
}
