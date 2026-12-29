"use client";

// The drawer's action row — "Perform an action" / "Basic pay" / "Leave" —
// each shown ONLY when the viewer's real permissions allow it:
//   Perform an action : employees.edit (applies directly) or
//                       employees.raise_action (raises for approval)
//   Basic pay         : payroll.view (read) — payroll.edit adds the form
//   Leave             : leave.view
//   Change position   : only the employee's own reporting manager, as the server says (services_position_change_access.py)
// A Payroll Admin therefore sees Basic pay + Leave; a Reporting Manager sees
// Perform an action (raise) + Leave; HR sees all three.
// Disable / Enable Employee and Reset Password (sign-in only) are added for an account administrator when the server says
// they may act on this employee (can_manage_account: not themselves, nobody with higher access).

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";
import { useEmployeeAccountMenu } from "@/hooks/useEmployeeAccountMenu";
import { fullName, type Employee } from "../_data";
import ChangePositionButton from "@/components/positionChange/ChangePositionButton";
import { usePositionChangeState } from "@/hooks/usePositionChangeState";
import EmployeeAccountDialogs from "./EmployeeAccountDialogs";
import PerformActionModal from "./PerformActionModal";
import EmployeeBasicPayModal from "./EmployeeBasicPayModal";
import EmployeeLeaveModal from "./EmployeeLeaveModal";

type Open = "action" | "pay" | "leave" | null;

interface Props {
  employee: Employee;
  /** Called after an action is applied/raised so the drawer can refresh its history. */
  onChanged: () => void;
  isExited?: boolean;
  /** From the employee detail: this viewer may disable/enable/reset this employee's sign-in. */
  canManageAccount?: boolean;
  isLoginDisabled?: boolean;
}

export default function EmployeeDrawerActions({ employee, onChanged, isExited = false, canManageAccount = false, isLoginDisabled = false }: Props) {
  const t = useT();
  const canEdit   = usePermission("employees.edit");
  const canRaise  = usePermission("employees.raise_action");
  const canPay    = usePermission("payroll.view");
  const canLeave  = usePermission("leave.view");
  const canEditPay = usePermission("payroll.edit");
  const canEditRecord = canEdit;
  const [open, setOpen] = useState<Open>(null);
  const accountMenu = useEmployeeAccountMenu({ uuid: employee.uuid, loginDisabled: isLoginDisabled, isExited });
  const accountActions = canManageAccount ? accountMenu.actions : [];

  const positionChange = usePositionChangeState(isExited ? "" : employee.code);
  const canChangePosition = positionChange.data?.can_raise === true;

  const canAct = (canEdit || canRaise) && !isExited;
  if (!canAct && !canPay && !canLeave && !canChangePosition && accountActions.length === 0) return null;

  return (
    <>
      <div className="emp-record-actions">
        {canAct   && <button className="rvbtn" type="button" onClick={() => setOpen("action")}>{t("Perform an action")}</button>}
        {positionChange.data && canChangePosition && (
          <ChangePositionButton employeeCode={employee.code} state={positionChange.data} onSaved={() => { positionChange.refetchQuietly(); onChanged(); }} />
        )}
        {canPay   && <button className="rvbtn" type="button" onClick={() => setOpen("pay")}>{t("Basic pay")}</button>}
        {canLeave && <button className="rvbtn" type="button" onClick={() => setOpen("leave")}>{t("Leave")}</button>}
        {accountActions.map(action => (
          <button key={action.label} className="rvbtn" type="button" onClick={action.onClick}
                  style={action.tone === "danger" ? { color: "var(--crit)" } : undefined}>
            <i className={`ti ${action.icon}`} aria-hidden="true" /> {t(action.label)}
          </button>
        ))}
      </div>
      <div className="hint">
        {canEditRecord
          ? <>{t("Press")} <b>{t("Edit full record")}</b> {t("to correct existing data. Use an")} <b>{t("action")}</b> {t("for effective-dated changes.")}</>
          : canRaise
            ? <>{t("Use an")} <b>{t("action")}</b> {t("for effective-dated changes — it is sent to the approvers on its route, and nothing changes until they approve.")}</>
            : canEditPay
              ? <>{t("Use")} <b>{t("Basic pay")}</b> {t("to revise this employee's pay with an effective date. Other changes to the record are made by HR.")}</>
              : <>{t("This record is read-only for your role.")}</>}
      </div>

      {open === "action" && (
        <PerformActionModal employee={employee} onClose={() => setOpen(null)} onApplied={onChanged} />
      )}
      {open === "pay"   && <EmployeeBasicPayModal employee={employee} onClose={() => { setOpen(null); onChanged(); }} />}
      {open === "leave" && <EmployeeLeaveModal employee={employee} onClose={() => setOpen(null)} />}
      {accountMenu.dialog && employee.uuid && (
        <EmployeeAccountDialogs
          dialog={accountMenu.dialog} onClose={accountMenu.closeDialog} onChanged={onChanged}
          target={{
            uuid: employee.uuid, name: fullName(employee), code: employee.code,
            department: employee.orgUnitName || employee.department, designation: employee.designation, isDisabled: isLoginDisabled,
          }}
        />
      )}
    </>
  );
}
