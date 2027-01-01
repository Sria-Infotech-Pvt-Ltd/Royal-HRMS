"use client";

// Who may change a position and org unit directly, without an approval: an administrator picks the people, for one company code or all.

import { useState } from "react";
import SearchableSelect from "@/components/SearchableSelect";
import { useConfirm } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { usePositionEditors } from "@/hooks/usePositionEditors";
import { parseApiError } from "@/lib/apiError";
import type { PositionChangeSettings, PositionEditor } from "@/types/positionChange";

export default function PositionChangeEditors({ branches }: { branches: PositionChangeSettings["branches"] }) {
  const t = useT();
  const { showToast } = useToast();
  const confirm = useConfirm();
  const access = usePositionEditors();
  const [person, setPerson] = useState("");
  const [branch, setBranch] = useState("");
  const [problem, setProblem] = useState("");
  const { settings } = access;

  async function run(work: () => Promise<void>, doneMessage: string): Promise<boolean> {
    setProblem("");
    try {
      await work();
      showToast(doneMessage, "success");
      return true;
    } catch (failure: unknown) {
      setProblem(t(parseApiError(failure, "The access could not be saved. Please try again.").message));
      return false;
    }
  }

  async function add() {
    if (!person) { setProblem(t("Pick an employee.")); return; }
    if (await run(() => access.addEditor(person, branch), t("Access given."))) { setPerson(""); setBranch(""); }
  }

  async function remove(editor: PositionEditor) {
    const place = editor.branch_name ?? t("All company codes");
    const isSure = await confirm({ title: t("Take back this access?"), body: t("{name} will no longer change positions directly for: {place}.", { name: editor.name, place }), confirmLabel: t("Remove"), danger: true });
    if (isSure) await run(() => access.removeEditor(editor.id), t("Access removed."));
  }

  return (
    <div className="pcr-settings" style={{ borderTop: "1px solid var(--line-soft)" }}>
      <div className="sechead">{t("WHO MAY CHANGE POSITION AND ORG UNIT")}</div>
      <p className="hint">{t("These people change the position and org unit of an employee directly, without an approval. The change needs a reason and is recorded. Nobody can change their own position.")}</p>
      {access.error && (
        <div className="note warn" role="alert">{t(access.error)} <button type="button" className="rvbtn ghost" onClick={access.refetch}>{t("Retry")}</button></div>
      )}
      {settings && !settings.is_ready && <div className="note warn" role="status">{t(settings.waiting_message)}</div>}
      {settings && settings.editors.length > 0 && (
        <ul className="pcr-files">
          {settings.editors.map(editor => (
            <li key={editor.id}>
              <i className="ti ti-user-edit" aria-hidden />
              <span>{editor.name} ({editor.employee_id})</span>
              <small>{editor.branch_name ?? t("All company codes")}{editor.is_effective ? "" : ` · ${t("not in use: may no longer edit employees")}`}</small>
              <button type="button" className="rvbtn ghost" disabled={access.isSaving} onClick={() => remove(editor)} aria-label={t("Remove {name}", { name: editor.name })}><i className="ti ti-x" aria-hidden /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="g2">
        <div className="f">
          <label>{t("Employee")}</label>
          <SearchableSelect value={person} onChange={setPerson} placeholder={t("Select an employee…")} searchPlaceholder={t("Search by name, role, branch or department…")} disabled={!settings?.is_ready}
            options={(settings?.eligible ?? []).map(user => ({ value: user.id, label: [`${user.name} (${user.employee_id})`, user.role, user.branch].filter(Boolean).join(" · ") }))} />
          <div className="hint">{t("Only people who may edit employee records are listed.")}</div>
        </div>
        <div className="f">
          <label htmlFor="pcr-editor-branch">{t("Company code")}</label>
          <select id="pcr-editor-branch" className="finput" value={branch} disabled={!settings?.is_ready} onChange={event => setBranch(event.target.value)}>
            <option value="">{t("All company codes")}</option>
            {branches.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </div>
      </div>
      <FieldError message={problem} />
      <div><button type="button" className="rvbtn" disabled={access.isSaving || !settings?.is_ready} onClick={add}><i className="ti ti-plus" aria-hidden /> {t("Give access")}</button></div>
    </div>
  );
}
