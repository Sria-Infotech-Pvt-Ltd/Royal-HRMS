"use client";

// Roll-out progress, kept compact: one row of counts with a small progress ring, then two slim breakdowns (phones, code emails).
// Counts cover the whole branch (or every branch), not just the rows listed below. "Emailed" means the mail server accepted the
// message; the app cannot tell whether the person opened it.
import { useT } from "@/hooks/useI18n";
import type { SmartGeoSummary as Summary } from "@/types/smartGeo";

interface Props { summary: Summary | undefined; isLoading: boolean; scopeLabel: string }

function Stat({ label, value, total, tone }: { label: string; value: number; total?: number; tone: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 14px", borderRadius: 10, border: "1px solid var(--outline-v)", background: "var(--surface)", minWidth: 0 }}>
      <span aria-hidden="true" style={{ width: 4, alignSelf: "stretch", borderRadius: 4, background: tone, flex: "none" }} />
      <span style={{ minWidth: 0 }}>
        <span style={{ display: "block", fontSize: 11, fontWeight: 700, letterSpacing: ".04em", textTransform: "uppercase", color: "var(--on-variant)", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{label}</span>
        <span style={{ fontSize: 20, fontWeight: 800, lineHeight: 1.2, color: "var(--on-bg)" }}>
          {value}{total !== undefined && <span style={{ fontSize: 12, fontWeight: 600, color: "var(--on-variant)" }}> / {total}</span>}
        </span>
      </span>
    </div>
  );
}

function Ring({ percent, label }: { percent: number; label: string }) {
  const radius = 26;
  const length = 2 * Math.PI * radius;
  return (
    <div role="img" aria-label={`${label}: ${percent}%`} style={{ position: "relative", width: 64, height: 64, flex: "none", alignSelf: "center" }}>
      <svg width="64" height="64" viewBox="0 0 64 64" aria-hidden="true">
        <circle cx="32" cy="32" r={radius} fill="none" stroke="var(--bg-mid)" strokeWidth="7" />
        <circle cx="32" cy="32" r={radius} fill="none" stroke="#2e9d55" strokeWidth="7" strokeLinecap="round" strokeDasharray={`${(percent / 100) * length} ${length}`} transform="rotate(-90 32 32)" />
      </svg>
      <div style={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", fontSize: 14, fontWeight: 800 }}>{percent}%</div>
    </div>
  );
}

function Breakdown({ title, rows }: { title: string; rows: { label: string; value: number; colour: string }[] }) {
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  return (
    <div style={{ padding: "10px 12px", borderRadius: 10, border: "1px solid var(--outline-v)", background: "var(--surface)" }}>
      <div style={{ fontSize: 12.5, fontWeight: 700, marginBottom: 6 }}>{title}</div>
      <div role="img" aria-label={title} style={{ display: "flex", height: 6, borderRadius: 99, overflow: "hidden", background: "var(--bg-mid)" }}>
        {rows.filter(row => row.value > 0).map(row => <span key={row.label} style={{ width: `${(row.value / total) * 100}%`, background: row.colour }} />)}
      </div>
      <ul style={{ listStyle: "none", margin: "8px 0 0", padding: 0, display: "grid", gap: 4, gridTemplateColumns: "repeat(2, minmax(0, 1fr))", columnGap: 16 }}>
        {rows.map(row => (
          <li key={row.label} style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 12 }}>
            <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: "50%", background: row.colour, flex: "none" }} />
            <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{row.label}</span>
            <b>{row.value}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function SmartGeoSummary({ summary, isLoading, scopeLabel }: Props) {
  const t = useT();
  if (!summary) return <div className="card" style={{ padding: 14, color: "var(--on-variant)" }}>{isLoading ? t("Loading…") : t("Could not load the roll-out summary.")}</div>;
  const { phone, codeEmail } = summary;
  const percent = summary.switchedOn === 0 ? 0 : Math.round((phone.registered / summary.switchedOn) * 100);
  return (
    <section className="card" style={{ marginBottom: 16 }} aria-label={t("Roll-out progress")}>
      <div className="card-header" style={{ padding: "10px 16px" }}>
        <div className="card-title" style={{ fontSize: 14 }}><i className="ti ti-chart-donut-3" /> {t("Roll-out progress")} <span style={{ fontWeight: 500, color: "var(--on-variant)" }}>· {scopeLabel}</span></div>
      </div>
      <div className="card-body" style={{ display: "grid", gap: 10, padding: "12px 16px" }}>
        <div style={{ display: "flex", alignItems: "stretch", gap: 14, flexWrap: "wrap" }}>
          <Ring percent={percent} label={t("Registered")} />
          <div style={{ flex: 1, display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(140px, 1fr))", minWidth: 0 }}>
            <Stat label={t("People")} value={summary.people} tone="var(--primary)" />
            <Stat label={t("Switched on")} value={summary.switchedOn} total={summary.people} tone="#2e86de" />
            <Stat label={t("Phone registered")} value={phone.registered} total={summary.switchedOn} tone="#2e9d55" />
            <Stat label={t("Still need a phone")} value={phone.codeWaiting + phone.noPhone} tone="#d1631a" />
          </div>
        </div>
        <div style={{ display: "grid", gap: 10, gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))" }}>
          <Breakdown title={t("Phones")} rows={[
            { label: t("Registered"), value: phone.registered, colour: "#2e9d55" },
            { label: t("Code waiting to be used"), value: phone.codeWaiting, colour: "#2e86de" },
            { label: t("No phone and no code yet"), value: phone.noPhone, colour: "#d1631a" },
            { label: t("Signed out"), value: phone.suspended, colour: "#8a8f98" },
          ]} />
          <Breakdown title={t("Phone code emails")} rows={[
            { label: t("Emailed"), value: codeEmail.emailed, colour: "#2e9d55" },
            { label: t("Email failed"), value: codeEmail.failed, colour: "#e53935" },
            { label: t("No email address on file"), value: codeEmail.noAddress, colour: "#d1631a" },
            { label: t("Not emailed yet"), value: codeEmail.notEmailed, colour: "#8a8f98" },
          ]} />
        </div>
        <p style={{ margin: 0, fontSize: 11.5, color: "var(--on-variant)" }}>
          <i className="ti ti-info-circle" aria-hidden="true" /> {t("Emailed means the mail server accepted the message. It cannot show whether the person opened it.")}
        </p>
      </div>
    </section>
  );
}
