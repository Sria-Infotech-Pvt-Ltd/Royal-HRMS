"use client";

// Filter chips for the people list, each with its count from the summary: everyone, switched on or off, phone registered, still needing a phone,
// code waiting, and people whose code email failed or has no address. The server does the filtering, so it covers the whole branch.
import { useT } from "@/hooks/useI18n";
import type { SmartGeoSummary } from "@/types/smartGeo";

export type RolloutFilter = "" | "on" | "off" | "registered" | "needs_phone" | "code_waiting" | "email_problem";

interface Props { summary: SmartGeoSummary | undefined; value: RolloutFilter; onChange: (filter: RolloutFilter) => void }

export default function RolloutFilters({ summary, value, onChange }: Props) {
  const t = useT();
  const counts: Record<RolloutFilter, number | undefined> = {
    "": summary?.people, on: summary?.switchedOn, off: summary?.switchedOff, registered: summary ? summary.phone.registered + summary.phone.suspended : undefined,
    needs_phone: summary ? summary.phone.codeWaiting + summary.phone.noPhone : undefined, code_waiting: summary?.phone.codeWaiting,
    email_problem: summary ? summary.codeEmail.failed + summary.codeEmail.noAddress : undefined,
  };
  const chips: { id: RolloutFilter; label: string; colour: string }[] = [
    { id: "", label: t("Everyone"), colour: "var(--primary)" }, { id: "on", label: t("Switched on"), colour: "#2e86de" }, { id: "off", label: t("Switched off"), colour: "#8a8f98" },
    { id: "registered", label: t("Phone registered"), colour: "#2e9d55" }, { id: "needs_phone", label: t("Still need a phone"), colour: "#d1631a" },
    { id: "code_waiting", label: t("Code waiting"), colour: "#2e86de" }, { id: "email_problem", label: t("Email problem"), colour: "#e53935" },
  ];
  return (
    <div role="group" aria-label={t("Filter people")} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginBottom: 14, padding: "10px 12px", borderRadius: 12, background: "var(--bg-mid)" }}>
      {chips.map(chip => {
        const isActive = value === chip.id;
        return (
          <button key={chip.id || "all"} type="button" aria-pressed={isActive} onClick={() => onChange(chip.id)}
            style={{ display: "inline-flex", alignItems: "center", gap: 7, height: 32, padding: "0 6px 0 12px", whiteSpace: "nowrap", borderRadius: 99, cursor: "pointer", fontSize: 12.5, fontWeight: 600, color: isActive ? "#fff" : "var(--on-bg)",
              background: isActive ? chip.colour : "var(--surface)", border: `1px solid ${isActive ? chip.colour : "var(--outline-v)"}` }}>
            {chip.label}
            <span style={{ minWidth: 22, lineHeight: "20px", padding: "0 6px", borderRadius: 99, fontSize: 11, fontWeight: 800, textAlign: "center", background: isActive ? "rgba(255,255,255,.25)" : "var(--bg-mid)" }}>{counts[chip.id] ?? "—"}</span>
          </button>
        );
      })}
    </div>
  );
}
