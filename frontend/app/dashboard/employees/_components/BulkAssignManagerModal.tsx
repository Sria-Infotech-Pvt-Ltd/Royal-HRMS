"use client";

// HR picks employees who have no manager at all (nobody above them in the organisation chart and no dotted-line manager), chooses one
// person, and makes them the dotted-line manager of all of them in one go. The server skips (with a reason) anyone it cannot change,
// and writes an audit entry per change.

import { useMemo, useState } from "react";
import Modal from "@/components/Modal";
import SearchableSelect from "@/components/SearchableSelect";
import { optionLabel } from "@/components/approvals/approverLabels";
import { useT } from "@/hooks/useI18n";
import FieldError from "@/components/shared/FieldError";
import { useToast } from "@/components/ToastProvider";
import { useApproverOptions } from "@/hooks/useApproverOptions";
import { useFetch } from "@/hooks/useFetch";
import { useApiErrors } from "@/hooks/useApiErrors";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { rowsOf } from "@/lib/listResponse";
import type { ApiEmployee } from "../[id]/_apiMapping";

interface AssignResult { assigned: string[]; skipped: { employee_id: string; reason: string }[] }
interface BulkAssignManagerModalProps { onClose: () => void; onDone: () => void }

const EMPLOYEE_LIST_URL = `${API.employees.list}?page_size=200`;

export default function BulkAssignManagerModal({ onClose, onDone }: BulkAssignManagerModalProps) {
  const t = useT();
  const { showToast } = useToast();
  const { fieldErrors, handleError, clearAll } = useApiErrors();
  const { data: employeePage, loading: isLoadingEmployees } = useFetch<{ results: ApiEmployee[] }>(EMPLOYEE_LIST_URL);
  const people = useApproverOptions("dotted_line");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [managerId, setManagerId] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [skipped, setSkipped] = useState<AssignResult["skipped"]>([]);

  const withoutManager = useMemo(
    () => rowsOf<ApiEmployee>(employeePage).filter(person => !person.reporting_manager?.name && !person.dotted_line_manager?.name),
    [employeePage],
  );

  function toggle(code: string) {
    setSelected(previous => {
      const next = new Set(previous);
      if (next.has(code)) next.delete(code); else next.add(code);
      return next;
    });
  }

  async function submit() {
    clearAll();
    setIsSaving(true);
    try {
      const { data } = await clientApi.post<{ data: AssignResult }>(API.employees.bulkAssignManager, {
        manager_id: managerId, employee_ids: [...selected],
      });
      showToast(t("{count} employee(s) assigned.", { count: data.data.assigned.length }), "success");
      setSkipped(data.data.skipped);
      setSelected(new Set());
      onDone();
      if (data.data.skipped.length === 0) onClose();
    } catch (err: unknown) {
      handleError(err, t("Could not assign the manager."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <Modal
      title={<div className="text-[18px] font-bold">{t("Assign")} <span style={{ color: "var(--primary)", fontStyle: "italic" }}>{t("dotted-line manager")}</span></div>}
      onClose={onClose}
      maxWidth={640}
      footer={
        <>
          <button className="btn btn-ghost" type="button" onClick={onClose} disabled={isSaving}>{t("Close")}</button>
          <button className="btn btn-filled" type="button" onClick={submit} disabled={isSaving || selected.size === 0 || !managerId}>
            {isSaving ? t("Assigning…") : t("Assign to {count} employee(s)", { count: selected.size })}
          </button>
        </>
      }
    >
      <div style={{ display: "grid", gap: 14 }}>
        <div className="f">
          <label>{t("Dotted-line manager")}</label>
          <SearchableSelect value={managerId} onChange={setManagerId} placeholder={t("Select a manager")} searchPlaceholder={t("Search by name, role, branch or department…")}
            options={people.options.map(person => ({ value: person.employee_id, label: optionLabel(person) }))} master={{ kind: "employee", list: people }} />
          <div className="hint">{t("The reporting manager follows the organisation chart. This person approves daily requests until the chart is filled, and stays the first approver afterwards.")}</div>
          <FieldError message={fieldErrors.manager_id} />
        </div>

        <div>
          <div className="flex items-center justify-between" style={{ marginBottom: 6 }}>
            <b style={{ fontSize: 13 }}>{t("Employees without any manager ({count})", { count: withoutManager.length })}</b>
            {withoutManager.length > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setSelected(new Set(withoutManager.map(person => person.employee_id)))}>
                {t("Select all")}
              </button>
            )}
          </div>
          <FieldError message={fieldErrors.employee_ids} />
          {isLoadingEmployees ? (
            <p className="hint">{t("Loading…")}</p>
          ) : withoutManager.length === 0 ? (
            <p className="hint">{t("Everyone has a manager.")}</p>
          ) : (
            <div style={{ maxHeight: 280, overflowY: "auto", border: "1px solid var(--outline-v)", borderRadius: 8 }}>
              {withoutManager.map(person => (
                <label key={person.employee_id} className="flex items-center gap-2" style={{ padding: "8px 12px", cursor: "pointer", fontSize: 13 }}>
                  <input type="checkbox" checked={selected.has(person.employee_id)} onChange={() => toggle(person.employee_id)} />
                  <span>{person.full_name}</span>
                  <span style={{ color: "var(--on-variant)" }}>{person.employee_id}</span>
                </label>
              ))}
            </div>
          )}
        </div>

        {skipped.length > 0 && (
          <div className="alert alert-warning" role="status">
            <i className="ti ti-alert-triangle" />
            <div>{t("{count} could not be changed:", { count: skipped.length })} {skipped.map(item => `${item.employee_id} (${item.reason})`).join("; ")}</div>
          </div>
        )}
      </div>
    </Modal>
  );
}
