"use client";

// One KPI card on the Workforce dashboard: icon, live value, a period comparison with an up/down arrow, and an "i" button whose
// tooltip says how the number is worked out. The card opens the page the figure comes from; the "i" button is separate (not
// inside the card's button), shows the tooltip on hover or focus, toggles it on click, and Escape closes it wherever focus is
// (WCAG 1.4.13). Visibility is held in state only, so a closed tooltip stays closed while the pointer or focus is still there.

import { useEffect, useId, useState, type ReactNode } from "react";
import { Skel } from "@/components/dashboard/WorkforceWidgets";
import { useT } from "@/hooks/useI18n";
import type { Tone } from "@/lib/workforceDashboard";
import { WfxIcon } from "./WfxIcon";

export interface KpiChange { text: string; isGood: boolean; isUp: boolean }

interface Props {
  label: string;
  value: string;
  icon: ReactNode;
  tone: Tone;
  /** Comparison chip, e.g. "+5.8%"; null when there is nothing earlier to compare with. */
  change: KpiChange | null;
  /** Line under the value, e.g. "vs. last month". */
  sub: string;
  tooltip: string;
  loading: boolean;
  /** True when the value could not be loaded (or the viewer may not see it): shows a dash instead of a number. */
  isUnavailable: boolean;
  onOpen: () => void;
}

function KpiValue({ loading, isUnavailable, value, change }: Pick<Props, "loading" | "isUnavailable" | "value" | "change">) {
  const t = useT();
  if (loading) return <span className="wfx-kpi-value"><Skel w={56} h={26} /></span>;
  if (isUnavailable) return <span className="wfx-kpi-value">—<span className="sr-only">{t("Not available")}</span></span>;
  return (
    <>
      <span className="wfx-kpi-value">{value}</span>
      {change && (
        <span className={`wfx-kpi-change ${change.isGood ? "good" : "bad"}`}>
          <span aria-hidden="true">{change.isUp ? "▲" : "▼"}</span>{change.text}
        </span>
      )}
    </>
  );
}

export default function KpiTile({ label, value, icon, tone, change, sub, tooltip, loading, isUnavailable, onOpen }: Props) {
  const t = useT();
  const tipId = useId();
  const [isTipOpen, setIsTipOpen] = useState(false);
  useEffect(() => {
    if (!isTipOpen) return;
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === "Escape") setIsTipOpen(false); };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [isTipOpen]);
  return (
    <div className={`wfx-kpi-wrap${isTipOpen ? " tip-open" : ""}`}>
      <button type="button" className={`wfx-kpi ${tone}`} onClick={onOpen}>
        <span className={`wfx-kpi-ico ${tone}`}>{icon}</span>
        <span className="wfx-kpi-body">
          <span className="wfx-kpi-label">{label}</span>
          <span className="wfx-kpi-row"><KpiValue loading={loading} isUnavailable={isUnavailable} value={value} change={change} /></span>
          <span className="wfx-kpi-sub">{loading ? <Skel w={90} h={10} /> : sub}</span>
        </span>
      </button>
      <button
        type="button" className="wfx-kpi-info" aria-label={t("How {label} is calculated", { label })} aria-describedby={tipId}
        // Hover and focus already open it, so a mouse click or tap only keeps it open (toggling would close it straight away);
        // a keyboard click (detail 0) toggles.
        aria-expanded={isTipOpen} onClick={event => setIsTipOpen(open => (event.detail === 0 ? !open : true))}
        onMouseEnter={() => setIsTipOpen(true)} onMouseLeave={() => setIsTipOpen(false)}
        onFocus={() => setIsTipOpen(true)} onBlur={() => setIsTipOpen(false)}
      >
        {WfxIcon.info}
      </button>
      <span role="tooltip" id={tipId} className="wfx-tip">{tooltip}</span>
    </div>
  );
}
