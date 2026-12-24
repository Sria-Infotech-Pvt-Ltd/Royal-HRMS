"use client";

// A branch's people with their Smart Geo and phone state, a tick box each, and the actions for one person.
import "./smartGeoTable.css";
import { useT } from "@/hooks/useI18n";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { DEVICE_STATE_LABEL } from "@/lib/smartGeoText";
import type { SmartGeoEmployee } from "@/types/smartGeo";

const CODE_EMAIL_LABEL = { sent: "Emailed", failed: "Email failed", no_email: "No email address", not_emailed: "Not emailed yet" } as const;
const CODE_EMAIL_COLOUR = { sent: "#2e9d55", failed: "#e53935", no_email: "#d1631a", not_emailed: "#8a8f98" } as const;

const DEVICE_COLOUR = { none: "#8a8f98", active: "#2e9d55", suspended: "#d1631a", revoked: "#e53935" } as const;

function Pill({ colour, label }: { colour: string; label: string }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 6, padding: "3px 10px", borderRadius: 99, fontSize: 12, fontWeight: 600, whiteSpace: "nowrap", color: colour, background: `color-mix(in srgb, ${colour} 12%, transparent)` }}>
      <span aria-hidden="true" style={{ width: 7, height: 7, borderRadius: "50%", background: colour }} />{label}
    </span>
  );
}

function CodeEmailBadge({ status, at }: { status: SmartGeoEmployee["codeEmail"]["status"]; at: string | null }) {
  const t = useT();
  const when = at ? new Date(at).toLocaleDateString("en-IN", { day: "2-digit", month: "short" }) : "";
  return <Pill colour={CODE_EMAIL_COLOUR[status]} label={`${t(CODE_EMAIL_LABEL[status])}${when ? ` · ${when}` : ""}`} />;
}

const ACTION_STYLE = { width: "100%", justifyContent: "center", padding: "7px 8px", fontSize: 12.5, whiteSpace: "nowrap" } as const;

export type RowAction = "turnOn" | "turnOff" | "phoneCode" | "removePhone" | "viewDay";

interface EmployeeTableProps {
  rows: SmartGeoEmployee[];
  isLoading: boolean;
  selected: ReadonlySet<string>;
  canChange: boolean;
  /** Ticking people is only for one branch at a time; the all-branches view has no tick boxes. */
  canSelect?: boolean;
  showBranch?: boolean;
  onToggle: (employeeId: string) => void;
  onToggleAll: (isChecked: boolean) => void;
  onAction: (action: RowAction, employee: SmartGeoEmployee) => void;
}

export default function EmployeeTable({ rows, isLoading, selected, canChange, canSelect = true, showBranch = false, onToggle, onToggleAll, onAction }: EmployeeTableProps) {
  const t = useT();
  const isAllSelected = rows.length > 0 && rows.every(row => selected.has(row.employeeId));

  return (
    <div className="table-wrap" style={{ border: "1px solid var(--outline-v)", borderRadius: 14, overflow: "hidden" }}>
      <table className="sg-table" style={{ width: "100%", tableLayout: "auto", verticalAlign: "middle" }}>
        <thead>
          <tr>
            <th style={{ width: 36 }}>
              <input type="checkbox" aria-label={t("Select everyone on this page")} checked={isAllSelected} disabled={!canChange || !canSelect || rows.length === 0}
                onChange={event => onToggleAll(event.target.checked)} />
            </th>
            <th>{t("Employee")}</th>
            {showBranch && <th>{t("Branch")}</th>}
            <th>{t("Smart Geo")}</th>
            <th>{t("Phone")}</th>
            <th>{t("Code email")}</th>
            <th aria-label={t("Actions")} />
          </tr>
        </thead>
        <tbody>
          {isLoading && <tr><td colSpan={showBranch ? 7 : 6} style={{ textAlign: "center", padding: 28, color: "var(--on-variant)" }}>{t("Loading…")}</td></tr>}
          {!isLoading && rows.length === 0 && <tr><td colSpan={showBranch ? 7 : 6} style={{ textAlign: "center", padding: 28, color: "var(--on-variant)" }}>{t("No employees found in this branch.")}</td></tr>}
          {rows.map(row => (
            <tr key={row.employeeId}>
              <td data-cell="select" style={{ verticalAlign: "middle" }}>
                <input type="checkbox" aria-label={t("Select {name}", { name: row.name })} checked={selected.has(row.employeeId)} disabled={!canChange || !canSelect}
                  onChange={() => onToggle(row.employeeId)} />
              </td>
              <td data-cell="name" style={{ verticalAlign: "middle" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <HolderAvatar name={row.name} photoUrl={row.profilePhotoUrl} style={{ width: 36, height: 36, borderRadius: "50%", flex: "none", display: "grid", placeItems: "center", fontSize: 13, fontWeight: 800, color: "#fff", background: "linear-gradient(135deg, var(--primary), color-mix(in srgb, var(--primary) 55%, #fff))" }} />
                  <span>
                    <div style={{ fontWeight: 600 }}>{row.name}</div>
                    <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{row.employeeCode}</div>
                    {row.codeRequestedAt && (
                      <div style={{ fontSize: 12, color: "var(--primary)", fontWeight: 600 }} title={row.codeRequestReason ? t("Employee's reason: {reason}", { reason: row.codeRequestReason }) : undefined}>
                        {t("Asked for a new phone code")}
                      </div>
                    )}
                    {row.codeRequestedAt && row.codeRequestReason && <div className="code-request-reason" style={{ fontSize: 12, color: "var(--on-variant)", maxWidth: 260, overflowWrap: "anywhere" }}>{t("Employee's reason: {reason}", { reason: row.codeRequestReason })}</div>}
                  </span>
                </div>
              </td>
              {showBranch && <td data-cell="branch" data-label={t("Branch")} style={{ verticalAlign: "middle" }}>{row.branchName || "—"}</td>}
              <td data-cell="geo" data-label={t("Smart Geo")} style={{ verticalAlign: "middle" }}><Pill colour={row.isEnabled ? "#2e86de" : "#8a8f98"} label={row.isEnabled ? t("On") : t("Off")} /></td>
              <td data-cell="phone" data-label={t("Phone")} style={{ verticalAlign: "middle" }}>{row.codePending && row.deviceState !== "active" ? <Pill colour="#2e86de" label={t("Code waiting")} /> : <Pill colour={DEVICE_COLOUR[row.deviceState]} label={t(DEVICE_STATE_LABEL[row.deviceState])} />}</td>
              <td data-cell="email" data-label={t("Code email")} style={{ verticalAlign: "middle" }}>{row.isEnabled && row.deviceState !== "active" ? <CodeEmailBadge status={row.codeEmail.status} at={row.codeEmail.at} /> : "—"}</td>
              <td data-cell="actions" style={{ textAlign: "right", whiteSpace: "nowrap", verticalAlign: "middle" }}>
                {canChange && (
                  <div style={{ display: "grid", gridTemplateColumns: "88px 104px 120px 64px", gap: 8, justifyContent: "end" }}>
                    <button className="btn btn-ghost" style={ACTION_STYLE} onClick={() => onAction(row.isEnabled ? "turnOff" : "turnOn", row)}>
                      {row.isEnabled ? t("Turn off") : t("Turn on")}
                    </button>
                    {row.isEnabled ? <button className="btn btn-ghost" style={ACTION_STYLE} onClick={() => onAction("phoneCode", row)}>{t("Phone code")}</button> : <span />}
                    {row.deviceState !== "none" && row.deviceState !== "revoked"
                      ? <button className="btn btn-ghost" style={ACTION_STYLE} onClick={() => onAction("removePhone", row)}>{t("Remove phone")}</button> : <span />}
                    <button className="btn btn-ghost" style={ACTION_STYLE} onClick={() => onAction("viewDay", row)}>{t("Day")}</button>
                  </div>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
