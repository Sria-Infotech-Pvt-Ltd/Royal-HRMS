"use client";

// Historical (month-over-month) analytics widgets — Stage 2 of the
// System Admin dashboard analytics work. Each card fetches its own
// trailing-6-month series and renders a simple bar chart, same visual
// language as DeptHeadcountChart.tsx (plain divs, no chart library).

import { useRouter } from "next/navigation";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { buildApprovalsLink } from "@/lib/approvalLink";
import { useT } from "@/hooks/useI18n";
import { usePermission } from "@/hooks/usePermission";

interface HeadcountPoint { label: string; count: number }
interface LeavePoint { label: string; month?: string; approved: number; rejected: number }
/** `amount` is an exact decimal string from the API (money is never sent as a float); parsed only to draw the bars. */
interface PayrollCostPoint { label: string; month?: string; amount: string }

function LoadingRow() {
  const t = useT();
  return (
    <div style={{ padding: "24px 20px", display: "flex", alignItems: "center", gap: 8, fontSize: 13, color: "var(--on-variant)" }}>
      <i className="ti ti-loader-2 spin" style={{ color: "var(--primary)" }} /> {t("Loading…")}
    </div>
  );
}

function EmptyRow({ icon, text }: { icon: string; text: string }) {
  return (
    <div style={{ padding: "24px 20px", textAlign: "center", fontSize: 13, color: "var(--on-variant)" }}>
      <i className={`ti ${icon}`} style={{ fontSize: 22, display: "block", marginBottom: 6, opacity: 0.3 }} />
      {text}
    </div>
  );
}

export function HeadcountTrendCard() {
  const t = useT();
  const { data, loading } = useFetch<{ series: HeadcountPoint[] }>(API.dashboard.headcountTrend);
  const series = data?.series ?? [];
  const max = Math.max(1, ...series.map(s => s.count));

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-trending-up" /> {t("Headcount Growth (6 months)")}</div>
      </div>
      {loading ? <LoadingRow /> : series.length === 0 ? (
        <EmptyRow icon="ti-trending-up" text={t("No data available")} />
      ) : (
        <div style={{ padding: "16px 20px", display: "flex", alignItems: "flex-end", gap: 10, height: 140 }}>
          {series.map(point => (
            <div key={point.label} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 6, height: "100%", justifyContent: "flex-end" }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: "var(--on-bg)" }}>{point.count}</span>
              <div
                title={t("{label}: {count}", { label: point.label, count: point.count })}
                style={{
                  width: "100%", maxWidth: 32,
                  height: `${Math.max(4, (point.count / max) * 100)}px`,
                  background: "var(--primary)", borderRadius: "4px 4px 0 0",
                }}
              />
              <span style={{ fontSize: 10, color: "var(--on-variant)" }}>{point.label.split(" ")[0]}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// A legend entry ("Rejected") is a button too: it opens every request of that status, all months. Like the bars, it must not also trigger the
// link around the whole card.
function LegendLink({ label, colour, onOpen }: { label: string; colour: string; onOpen: () => void }) {
  const t = useT();
  return (
    <button
      type="button" title={t("Show all {status} leave requests", { status: label.toLowerCase() })}
      onClick={event => { event.stopPropagation(); onOpen(); }}
      onKeyDown={event => event.stopPropagation()}
      style={{ display: "inline-flex", alignItems: "center", background: "none", border: 0, padding: 0, cursor: "pointer", font: "inherit", color: "inherit" }}
    >
      <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 2, background: colour, marginRight: 4 }} />{label}
    </button>
  );
}

// One bar. With something behind it, it is a button that opens those requests; clicking it must not also trigger the card around it
// (the HR dashboard wraps the whole card in a link to the Leave page).
function TrendBar({ title, height, colour, isLinked, onOpen }: { title: string; height: number; colour: string; isLinked: boolean; onOpen: () => void }) {
  const t = useT();
  const bar = { width: 12, height: `${height}px`, background: colour, borderRadius: "3px 3px 0 0" } as const;
  if (!isLinked) return <div title={title} style={bar} />;
  return (
    <button
      type="button" title={t("{title}. Click to see them.", { title })} aria-label={title}
      onClick={event => { event.stopPropagation(); onOpen(); }}
      onKeyDown={event => event.stopPropagation()}
      style={{ ...bar, padding: 0, border: 0, cursor: "pointer" }}
    />
  );
}

export function LeaveTrendCard() {
  const t = useT();
  const router = useRouter();
  const { data, loading } = useFetch<{ series: LeavePoint[] }>(API.dashboard.leaveTrend);
  const series = data?.series ?? [];
  const max = Math.max(1, ...series.map(s => Math.max(s.approved, s.rejected)));
  const hasAny = series.some(s => s.approved > 0 || s.rejected > 0);

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-calendar-stats" /> {t("Leave Approvals vs Rejections (6 months)")}</div>
        <div style={{ display: "flex", gap: 10, fontSize: 11, color: "var(--on-variant)" }}>
          <LegendLink label={t("Approved")} colour="var(--success)" onOpen={() => router.push(buildApprovalsLink({ type: "leave", status: "approved" }))} />
          <LegendLink label={t("Rejected")} colour="var(--error)" onOpen={() => router.push(buildApprovalsLink({ type: "leave", status: "rejected" }))} />
        </div>
      </div>
      {loading ? <LoadingRow /> : !hasAny ? (
        <EmptyRow icon="ti-calendar-stats" text={t("No leave requests recorded in this period")} />
      ) : (
        <div style={{ padding: "16px 20px", display: "flex", alignItems: "flex-end", gap: 10, height: 140 }}>
          {series.map(point => (
            <div key={point.label} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 6, height: "100%", justifyContent: "flex-end" }}>
              <div style={{ display: "flex", gap: 3, alignItems: "flex-end", height: "100%" }}>
                <TrendBar
                  title={t("{label}: {count} approved", { label: point.label, count: point.approved })} height={Math.max(4, (point.approved / max) * 100)} colour="var(--success)"
                  isLinked={point.approved > 0} onOpen={() => router.push(buildApprovalsLink({ type: "leave", status: "approved", month: point.month }))}
                />
                <TrendBar
                  title={t("{label}: {count} rejected", { label: point.label, count: point.rejected })} height={Math.max(4, (point.rejected / max) * 100)} colour="var(--error)"
                  isLinked={point.rejected > 0} onOpen={() => router.push(buildApprovalsLink({ type: "leave", status: "rejected", month: point.month }))}
                />
              </div>
              <span style={{ fontSize: 10, color: "var(--on-variant)" }}>{point.label.split(" ")[0]}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function formatInr(amount: number): string {
  if (amount >= 100000) return `₹${(amount / 100000).toFixed(1)}L`;
  if (amount >= 1000) return `₹${(amount / 1000).toFixed(0)}K`;
  return `₹${amount}`;
}

export function PayrollCostTrendCard() {
  const t = useT();
  // Net pay totals need payroll.view (the endpoint refuses without it): without it nothing is requested or shown.
  const canViewPayroll = usePermission("payroll.view");
  const { data, loading } = useFetch<{ series: PayrollCostPoint[] }>(canViewPayroll ? API.dashboard.payrollCostTrend : null);
  if (!canViewPayroll) return null;
  // One point per pay month; the index fallback keeps keys unique for an older per-cycle response (several cycles can share a month label).
  const series = (data?.series ?? []).map((point, index) => ({ key: point.month ?? `${point.label}-${index}`, label: point.label, amount: Number(point.amount) }));
  const max = Math.max(1, ...series.map(s => s.amount));

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-report-money" /> {t("Payroll Cost (last {count} cycles)", { count: series.length || 6 })}</div>
      </div>
      {loading ? <LoadingRow /> : series.length === 0 ? (
        <EmptyRow icon="ti-report-money" text={t("No completed payroll cycles yet")} />
      ) : (
        <div style={{ padding: "16px 20px", display: "flex", alignItems: "flex-end", gap: 10, height: 140 }}>
          {series.map(point => (
            <div key={point.key} style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 6, height: "100%", justifyContent: "flex-end" }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: "var(--on-bg)" }}>{formatInr(point.amount)}</span>
              <div
                title={t("{label}: {count}", { label: point.label, count: formatInr(point.amount) })}
                style={{
                  width: "100%", maxWidth: 32,
                  height: `${Math.max(4, (point.amount / max) * 100)}px`,
                  background: "var(--warn)", borderRadius: "4px 4px 0 0",
                }}
              />
              <span style={{ fontSize: 10, color: "var(--on-variant)" }}>{point.label.split(" ")[0]}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
