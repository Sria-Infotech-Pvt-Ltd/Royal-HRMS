"use client";

// Who is in live mode, with a button to move each person back to shadow, and a search to move someone else into live mode.
import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoEmployees } from "@/hooks/useSmartGeoEmployees";
import { useSmartGeoLiveList } from "@/hooks/useSmartGeoLive";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoPilotRow } from "@/types/smartGeo";
import ReasonModal from "./ReasonModal";

const MIN_SEARCH = 2;

interface Props {
  refreshKey: number;
  isBusy: boolean;
  onSetMode: (employeeId: string, mode: "live" | "shadow", reason: string) => Promise<boolean>;
}

interface Target { employeeId: string; name: string; mode: "live" | "shadow" }

export default function LivePilotCard({ refreshKey, isBusy, onSetMode }: Props) {
  const t = useT();
  const [search, setSearch] = useState("");
  const [target, setTarget] = useState<Target | null>(null);
  const pilot = useSmartGeoLiveList<SmartGeoPilotRow>(`${API.smartGeo.livePilot(1)}&k=${refreshKey}`);
  const hasSearch = search.trim().length >= MIN_SEARCH;
  const found = useSmartGeoEmployees(null, 1, hasSearch ? search.trim() : "", "");
  const candidates = hasSearch ? (found.page?.results ?? []).filter(row => row.isEnabled && row.mode !== "live").slice(0, 8) : [];
  const rows = pilot.page?.results ?? [];

  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="card-header"><div className="card-title"><i className="ti ti-users" /> {t("People in live mode")}</div></div>
      <div className="card-body">
        {rows.length === 0 && !pilot.loading && <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Nobody is in live mode yet. Start with one or two people.")}</p>}
        <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {rows.map(row => (
            <li key={row.employeeId} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, padding: "8px 0", borderBottom: "1px solid var(--outline-v)" }}>
              <span style={{ fontSize: 13.5 }}>{row.name} <span style={{ fontSize: 12, color: "var(--on-variant)" }}>· {t("since {date}", { date: new Date(row.since).toLocaleDateString() })}</span></span>
              <button className="btn btn-ghost" disabled={isBusy} onClick={() => setTarget({ employeeId: row.employeeId, name: row.name, mode: "shadow" })}>{t("Back to shadow")}</button>
            </li>
          ))}
        </ul>
        {pilot.page && pilot.page.count > rows.length && <p style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Showing the first {shown} of {total} people.", { shown: rows.length, total: pilot.page.count })}</p>}
        <div style={{ marginTop: 16, maxWidth: 360 }}>
          <label className="field-label" htmlFor="live-add-search">{t("Move a person to live mode")}</label>
          <input id="live-add-search" className="field-input" type="search" value={search} placeholder={t("Search by name or employee code")} onChange={event => setSearch(event.target.value)} />
        </div>
        {hasSearch && candidates.length === 0 && !found.loading && <p style={{ fontSize: 12.5, color: "var(--on-variant)" }}>{t("Nobody found. Only people with Smart Geo switched on can be moved to live mode.")}</p>}
        <ul style={{ listStyle: "none", margin: "8px 0 0", padding: 0 }}>
          {candidates.map(row => (
            <li key={row.employeeId} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, padding: "6px 0" }}>
              <span style={{ fontSize: 13.5 }}>{row.name} <span style={{ fontSize: 12, color: "var(--on-variant)" }}>· {row.employeeCode}</span></span>
              <button className="btn btn-filled" disabled={isBusy} onClick={() => setTarget({ employeeId: row.employeeId, name: row.name, mode: "live" })}>{t("Move to live")}</button>
            </li>
          ))}
        </ul>
      </div>
      {target && (
        <ReasonModal
          title={target.mode === "live" ? t("Move to live mode") : t("Move back to shadow mode")} isBusy={isBusy} onClose={() => setTarget(null)}
          confirmLabel={target.mode === "live" ? t("Move to live") : t("Back to shadow")}
          intro={target.mode === "live"
            ? t("{name} will get real official punches from verified arrivals and departures once live mode is on for the company.", { name: target.name })
            : t("{name} goes back to recording only. Punches already written stay.", { name: target.name })}
          onConfirm={async reason => { if (await onSetMode(target.employeeId, target.mode, reason)) { setTarget(null); pilot.refetch(); } }}
        />
      )}
    </div>
  );
}
