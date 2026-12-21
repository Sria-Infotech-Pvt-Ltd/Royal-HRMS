"use client";

import { useT } from "@/hooks/useI18n";

export type HubTab = "overview" | "queue" | "approvals" | "cycles" | "settings"

interface PerformanceHeaderProps {
  tab:     HubTab
  /** The sections this user may open, in order. */
  tabs:    HubTab[]
  onTab:   (tab: HubTab) => void
  onBack:  () => void
  /** Counts shown on a tab, e.g. appraisals waiting for HR or for the approver. */
  badges:  Partial<Record<HubTab, number>>
}

const TAB_META: Record<HubTab, { label: string; icon: string; isAttention: boolean }> = {
  overview:  { label: "Overview",     icon: "ti-layout-dashboard", isAttention: false },
  queue:     { label: "Review queue", icon: "ti-list-check",       isAttention: true },
  approvals: { label: "Approvals",    icon: "ti-gavel",            isAttention: true },
  cycles:    { label: "Cycles",       icon: "ti-calendar-time",    isAttention: false },
  settings:  { label: "Settings",     icon: "ti-adjustments",      isAttention: false },
}

/** Title, Back, and the sections of the hub. (New cycles are created from the Overview and Cycles tabs, not from here.) */
export default function PerformanceHeader({ tab, tabs, onTab, onBack, badges }: PerformanceHeaderProps) {
  const t = useT();
  return (
    <>
      <div className="page-header">
        <div>
          <div className="page-title">{t("Performance reviews")}</div>
          <div className="page-sub">{t("Run review cycles and follow every appraisal from self-assessment to publication.")}</div>
        </div>
        <div className="page-actions">
          <button type="button" className="btn btn-ghost" onClick={onBack}><i className="ti ti-arrow-left" /> {t("Back")}</button>
        </div>
      </div>

      {tabs.length > 1 && (
        <div className="perf-tabs" role="tablist" aria-label={t("Performance sections")}>
          {tabs.map(key => {
            const meta = TAB_META[key];
            const count = badges[key] ?? 0;
            return (
              <button
                key={key} type="button" role="tab" id={`perf-tab-${key}`} aria-selected={tab === key} aria-controls="perf-panel"
                className={`perf-tab${tab === key ? " on" : ""}`} onClick={() => onTab(key)}
              >
                <i className={`ti ${meta.icon}`} /> {t(meta.label)}
                {count > 0 && <span className={`perf-tab-badge${meta.isAttention ? " attn" : ""}`}>{count}</span>}
              </button>
            );
          })}
        </div>
      )}
    </>
  );
}
