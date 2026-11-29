"use client";

// One KPI card on the Workforce dashboard: icon, live value, a period comparison with an up/down arrow, and a tooltip that
// says how the number is worked out. The whole card opens the page the figure comes from.

import { useId, type ReactNode } from "react";
import { Skel } from "@/components/dashboard/WorkforceWidgets";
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

export default function KpiTile({ label, value, icon, tone, change, sub, tooltip, loading, isUnavailable, onOpen }: Props) {
  const tipId = useId();
  return (
    <button type="button" className={`wfx-kpi ${tone}`} onClick={onOpen} aria-describedby={tipId}>
      <span className={`wfx-kpi-ico ${tone}`}>{icon}</span>
      <span className="wfx-kpi-body">
        <span className="wfx-kpi-label">{label}<span className="wfx-kpi-info">{WfxIcon.info}</span></span>
        <span className="wfx-kpi-row">
          <span className="wfx-kpi-value">{loading ? <Skel w={56} h={26} /> : isUnavailable ? "—" : value}</span>
          {!loading && !isUnavailable && change && (
            <span className={`wfx-kpi-change ${change.isGood ? "good" : "bad"}`}>
              <span aria-hidden="true">{change.isUp ? "▲" : "▼"}</span>{change.text}
            </span>
          )}
        </span>
        <span className="wfx-kpi-sub">{loading ? <Skel w={90} h={10} /> : sub}</span>
      </span>
      <span role="tooltip" id={tipId} className="wfx-tip">{tooltip}</span>
    </button>
  );
}
