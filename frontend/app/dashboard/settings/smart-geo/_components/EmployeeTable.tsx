"use client";

// A branch's people with their Smart Geo and phone state, a tick box each, and the actions for one person.
import { useT } from "@/hooks/useI18n";
import { DEVICE_STATE_LABEL } from "@/lib/smartGeoText";
import type { SmartGeoEmployee } from "@/types/smartGeo";

export type RowAction = "turnOn" | "turnOff" | "phoneCode" | "removePhone";

interface EmployeeTableProps {
  rows: SmartGeoEmployee[];
  isLoading: boolean;
  selected: ReadonlySet<string>;
  canChange: boolean;
  onToggle: (employeeId: string) => void;
  onToggleAll: (isChecked: boolean) => void;
  onAction: (action: RowAction, employee: SmartGeoEmployee) => void;
}

export default function EmployeeTable({ rows, isLoading, selected, canChange, onToggle, onToggleAll, onAction }: EmployeeTableProps) {
  const t = useT();
  const isAllSelected = rows.length > 0 && rows.every(row => selected.has(row.employeeId));

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th style={{ width: 36 }}>
              <input type="checkbox" aria-label={t("Select everyone on this page")} checked={isAllSelected} disabled={!canChange || rows.length === 0}
                onChange={event => onToggleAll(event.target.checked)} />
            </th>
            <th>{t("Employee")}</th>
            <th>{t("Smart Geo")}</th>
            <th>{t("Phone")}</th>
            <th aria-label={t("Actions")} />
          </tr>
        </thead>
        <tbody>
          {isLoading && <tr><td colSpan={5} style={{ textAlign: "center", padding: 28, color: "var(--on-variant)" }}>{t("Loading…")}</td></tr>}
          {!isLoading && rows.length === 0 && <tr><td colSpan={5} style={{ textAlign: "center", padding: 28, color: "var(--on-variant)" }}>{t("No employees found in this branch.")}</td></tr>}
          {rows.map(row => (
            <tr key={row.employeeId}>
              <td>
                <input type="checkbox" aria-label={t("Select {name}", { name: row.name })} checked={selected.has(row.employeeId)} disabled={!canChange}
                  onChange={() => onToggle(row.employeeId)} />
              </td>
              <td>
                <div style={{ fontWeight: 600 }}>{row.name}</div>
                <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{row.employeeCode}</div>
                {row.codeRequestedAt && <div style={{ fontSize: 12, color: "var(--primary)", fontWeight: 600 }}>{t("Asked for a new phone code")}</div>}
              </td>
              <td>{row.isEnabled ? t("On") : t("Off")}</td>
              <td>{t(DEVICE_STATE_LABEL[row.deviceState])}</td>
              <td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                {canChange && (
                  <>
                    <button className="btn btn-ghost" onClick={() => onAction(row.isEnabled ? "turnOff" : "turnOn", row)}>
                      {row.isEnabled ? t("Turn off") : t("Turn on")}
                    </button>
                    {row.isEnabled && <button className="btn btn-ghost" onClick={() => onAction("phoneCode", row)}>{t("Phone code")}</button>}
                    {row.deviceState !== "none" && row.deviceState !== "revoked" && (
                      <button className="btn btn-ghost" onClick={() => onAction("removePhone", row)}>{t("Remove phone")}</button>
                    )}
                  </>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
