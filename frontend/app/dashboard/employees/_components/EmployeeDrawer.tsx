"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { fullName, type Employee } from "../_data";
import DrawerPhoto from "./DrawerPhoto";
import EmployeeFullRecordBody from "./EmployeeFullRecordBody";
import EditRecordModal from "./EditRecordModal";
import InternshipPeriodControl from "./InternshipPeriodControl";
import IssueLetterModal from "./IssueLetterModal";
import { useSkillsEditor } from "@/hooks/useSkillsEditor";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";

interface Props {
  employee: Employee;
  onClose:  () => void;
  /** Called after Edit full record saves (or saves a draft), so the list behind refreshes. */
  onChanged?: () => void;
  /** "self" hides the admin-only "Edit full record"/reveal-sensitive controls — used by the ESS "Open full employee profile" view. */
  mode?: "admin" | "self";
  /** Self mode only: routes to the profile-correction request flow (ESS "My Profile" → edit form). Falls back to /dashboard/profile when omitted. */
  onRequestCorrection?: () => void;
  /** Self mode only: overrides the correction button's label — e.g. "Edit my record" for
      an admin/HR user editing their own record directly instead of filing a request. */
  correctionLabel?: string;
}

export default function EmployeeDrawer({ employee: openedEmployee, onClose, onChanged, mode = "admin", onRequestCorrection, correctionLabel }: Props) {
  const t = useT();
  const router = useRouter();
  const isAdmin = mode === "admin";
  const isSelf  = mode === "self";
  // Full-record editing uses the sectioned edit modal; the detail page remains
  // available separately for read-only profile tabs and history.
  const canEditRecord = usePermission("employees.edit");
  const mouseDownOnOverlay = useRef(false);
  const [editOpen, setEditOpen] = useState(false);
  // Counts saves of the edit form: the panel below is loaded again after each, so it shows what was just stored.
  const [saves, setSaves] = useState(0);
  const [letterOpen, setLetterOpen] = useState(false);
  const skillsEditor = useSkillsEditor();
  // Confirming an employee gives them a new ID and type while this panel is open: from then on everything here uses the new ones.
  const [renumbered, setRenumbered] = useState<Pick<Employee, "id" | "code" | "employeeType"> | null>(null);
  const employee = renumbered ? { ...openedEmployee, ...renumbered } : openedEmployee;

  // While skills are being edited, the skills section's own Save is the only one on the panel, and nothing leads away from it.
  const canLeavePanel = !skillsEditor.isEditing;

  /** Close, X or a click outside: asks first when skills are being edited and something is unsaved. */
  async function requestClose() {
    if (await skillsEditor.confirmClose()) onClose();
  }

  return (
    <div
      className="drawer-overlay open"
      onMouseDown={e => { mouseDownOnOverlay.current = e.target === e.currentTarget; }}
      onClick={e => { if (mouseDownOnOverlay.current && e.target === e.currentTarget) requestClose(); }}
    >
      <div className="drawer open emp-drawer" onClick={e => e.stopPropagation()}>
        <div className="dh">
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
            <DrawerPhoto employee={employee} canChange={isAdmin && canEditRecord} onChanged={onChanged} />
            <div style={{ minWidth: 0 }}>
              <div className="n">{fullName(employee)}{employee.hasEditDraft && <span className="ml-2 rounded px-1.5 py-0.5 text-[10px] font-semibold align-middle" style={{ background: "var(--amber-bg, #fef3c7)", color: "var(--amber-ink, #92400e)" }} title={t("You have unsaved draft changes for this employee")}>{t("Draft")}</span>}</div>
              <div className="i">{employee.code} · {employee.designation || "—"}</div>
            </div>
          </div>
          <button className="xbtn" onClick={requestClose} aria-label={t("Close")}>
            <i className="ti ti-x" />
          </button>
        </div>

        <div className="dbody">
          {isAdmin && <InternshipPeriodControl employee={employee} onChanged={onChanged} />}
          <EmployeeFullRecordBody key={saves} employee={employee} mode={mode} onChanged={onChanged} onRenumbered={setRenumbered} skillsEditor={skillsEditor} />
        </div>

        <div className="dfoot">
          <button className="rvbtn ghost" onClick={requestClose}>{t("Close")}</button>
          <span className="spacer" />
          {isSelf && canLeavePanel && (
            <>
              <button className="rvbtn" onClick={() => router.push("/dashboard/ess?tab=leave")}>{t("Request leave")}</button>
              <button className="rvbtn pri" onClick={onRequestCorrection ?? (() => router.push("/dashboard/ess?tab=profile"))}>
                {correctionLabel ?? t("Request profile correction")}
              </button>
            </>
          )}
          {isAdmin && canEditRecord && canLeavePanel && (
            <>
              <button className="rvbtn" onClick={() => setLetterOpen(true)}>
                <i className="ti ti-file-text" /> {t("Issue letter")}
              </button>
              <button className="rvbtn pri" onClick={() => setEditOpen(true)}>
                {t("Edit full record")}
              </button>
            </>
          )}
        </div>
      </div>

      {letterOpen && <IssueLetterModal employeeId={employee.id} employeeName={fullName(employee)} employeeEmail={employee.email} onClose={() => setLetterOpen(false)} />}
      {editOpen && <EditRecordModal employee={employee} onClose={() => setEditOpen(false)} onChanged={() => { setSaves(count => count + 1); onChanged?.(); }} />}
    </div>
  );
}
