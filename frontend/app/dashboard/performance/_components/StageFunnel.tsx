"use client";

import { useT } from "@/hooks/useI18n";
import { FUNNEL_STAGES, percentOf, type StageCounts } from "@/lib/performanceHub";
import type { AppraisalStatus } from "@/types/appraisal";

interface StageFunnelProps {
  counts:   StageCounts
  onSelect: (status: AppraisalStatus) => void
}

/** Where every appraisal for the chosen filters is right now. Click a step to list exactly those appraisals. */
export default function StageFunnel({ counts, onSelect }: StageFunnelProps) {
  const t = useT();
  if (counts.total === 0) {
    return <p className="perf-muted">{t("No appraisals yet. They appear here once a cycle is launched.")}</p>;
  }
  return (
    <ul className="perf-funnel" aria-label={t("Reviews by step")}>
      {FUNNEL_STAGES.map(stage => {
        const value = counts[stage.key];
        return (
          <li key={stage.key}>
            <button type="button" className="perf-funnel-row" onClick={() => onSelect(stage.key)} disabled={value === 0} title={t(stage.label)}>
              <span className="perf-funnel-label"><i className={`ti ${stage.icon}`} /> {t(stage.short)}</span>
              <span className="perf-funnel-bar"><span className={`tone-${stage.tone}`} style={{ width: `${percentOf(value, counts.total)}%` }} /></span>
              <span className="perf-funnel-count">{value}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
