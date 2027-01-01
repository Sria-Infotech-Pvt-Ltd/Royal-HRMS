"use client";

// Two short lists that need a look while live mode runs: days held for review (verified presence but no official record) and
// official punches that no longer match the automatic summary. Read only; the first 20 of each.
import { useT } from "@/hooks/useI18n";
import { useSmartGeoLiveList } from "@/hooks/useSmartGeoLive";
import { API } from "@/lib/api/endpoints";
import type { SmartGeoDriftRow, SmartGeoHeldRow } from "@/types/smartGeo";

export default function LiveReviewLists({ refreshKey }: { refreshKey: number }) {
  const t = useT();
  const held = useSmartGeoLiveList<SmartGeoHeldRow>(`${API.smartGeo.liveHeld(1)}&k=${refreshKey}`);
  const drift = useSmartGeoLiveList<SmartGeoDriftRow>(`${API.smartGeo.liveDrift(1)}&k=${refreshKey}`);
  const heldRows = held.page?.results ?? [];
  const driftRows = drift.page?.results ?? [];

  return (
    <div className="card">
      <div className="card-header"><div className="card-title"><i className="ti ti-eye-check" /> {t("Needs a look")}</div></div>
      <div className="card-body">
        <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>{t("Days held for review")} ({held.page?.count ?? 0})</div>
        <p style={{ margin: "0 0 6px", fontSize: 12.5, color: "var(--on-variant)" }}>{t("Verified presence but no official record. HR decides with a normal correction.")}</p>
        {heldRows.length === 0 && <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Nothing to review.")}</p>}
        <ul style={{ listStyle: "none", margin: "0 0 16px", padding: 0 }}>
          {heldRows.map(row => <li key={`${row.employeeId}-${row.date}`} style={{ fontSize: 13, padding: "4px 0" }}>{row.name} · {row.date}</li>)}
        </ul>
        <div style={{ fontSize: 13, fontWeight: 700, marginBottom: 4 }}>{t("Punches that no longer match")} ({drift.page?.count ?? 0})</div>
        <p style={{ margin: "0 0 6px", fontSize: 12.5, color: "var(--on-variant)" }}>{t("The official punch differs from what Smart Geo recorded, usually because someone corrected it.")}</p>
        {driftRows.length === 0 && <p style={{ fontSize: 13, color: "var(--on-variant)" }}>{t("Nothing to review.")}</p>}
        <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {driftRows.map(row => <li key={`${row.employeeId}-${row.date}-${row.punchType}`} style={{ fontSize: 13, padding: "4px 0" }}>{row.name} · {row.date} · {row.note}</li>)}
        </ul>
      </div>
    </div>
  );
}
