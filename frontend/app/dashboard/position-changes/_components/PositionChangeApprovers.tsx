"use client";

// Who approves position changes: one line per person and company code. With nobody named for a company code, its own HR people approve.

import { useState } from "react";
import SearchableSelect from "@/components/SearchableSelect";
import { useConfirm } from "@/components/DialogProvider";
import { useToast } from "@/components/ToastProvider";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { parseApiError } from "@/lib/apiError";
import type { PositionChangeApprover, PositionChangeSettings } from "@/types/positionChange";

interface Props {
  settings: PositionChangeSettings;
  isSaving: boolean;
  onAdd: (user: string, branch: string) => Promise<void>;
  onRemove: (id: string) => Promise<void>;
}

export default function PositionChangeApprovers({ settings, isSaving, onAdd, onRemove }: Props) {
  const t = useT();
  const { showToast } = useToast();
  const confirm = useConfirm();
  const [person, setPerson] = useState("");
  const [branch, setBranch] = useState("");
  const [problem, setProblem] = useState("");

  async function run(work: () => Promise<void>, doneMessage: string): Promise<boolean> {
    setProblem("");
    try {
      await work();
      showToast(doneMessage, "success");
      return true;
    } catch (failure: unknown) {
      setProblem(t(parseApiError(failure, "The approvers could not be saved. Please try again.").message));
      return false;
    }
  }

  async function add() {
    if (!person) { setProblem(t("Pick an employee.")); return; }
    if (await run(() => onAdd(person, branch), t("Approver added."))) { setPerson(""); setBranch(""); }
  }

  async function remove(approver: PositionChangeApprover) {
    const place = approver.branch_name ?? t("All company codes");
    const isSure = await confirm({ title: t("Remove this approver?"), body: t("{name} will no longer be the named approver for: {place}.", { name: approver.name, place }), confirmLabel: t("Remove"), danger: true });
    if (isSure) await run(() => onRemove(approver.id), t("Approver removed."));
  }

  return (
    <div className="pcr-settings" style={{ borderTop: "1px solid var(--line-soft)" }}>
      <div className="sechead">{t("APPROVERS")}</div>
      <p className="hint">{t("Name the people who approve position changes. Without a named person, the HR people of the employee's company code approve. Nobody can approve a request they raised or one about themselves.")}</p>
      {settings.approvers.length > 0 && (
        <ul className="pcr-files">
          {settings.approvers.map(approver => (
            <li key={approver.id}>
              <i className="ti ti-user-check" aria-hidden />
              <span>{approver.name} ({approver.employee_id})</span>
              <small>{approver.branch_name ?? t("All company codes")}</small>
              <button type="button" className="rvbtn ghost" disabled={isSaving} onClick={() => remove(approver)} aria-label={t("Remove {name}", { name: approver.name })}><i className="ti ti-x" aria-hidden /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="g2">
        <div className="f">
          <label>{t("Employee")}</label>
          <SearchableSelect value={person} onChange={setPerson} placeholder={t("Select an employee…")} options={settings.eligible_approvers.map(user => ({ value: user.id, label: `${user.name} (${user.employee_id})` }))} />
          <div className="hint">{t("Only people whose role allows HR approvals are listed.")}</div>
        </div>
        <div className="f">
          <label htmlFor="pcr-approver-branch">{t("Company code")}</label>
          <select id="pcr-approver-branch" className="finput" value={branch} onChange={event => setBranch(event.target.value)}>
            <option value="">{t("All company codes")}</option>
            {settings.branches.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </div>
      </div>
      <FieldError message={problem} />
      <div><button type="button" className="rvbtn" disabled={isSaving} onClick={add}><i className="ti ti-plus" aria-hidden /> {t("Add approver")}</button></div>
    </div>
  );
}
