"use client";

// The banner at the top of the Workforce dashboard: breadcrumb and date, the greeting, the two page actions, and the AIRA
// mark with the assistant mascot. The mascot and "Ask AIRA" open the same assistant as the floating button.

import { useT } from "@/hooks/useI18n";
import { PRODUCT } from "@/lib/brand";
import { openAssistant } from "@/lib/assistantEvents";
import { WfxIcon } from "./WfxIcon";

interface Props {
  dateLabel: string;
  greeting: string;
  canExport: boolean;
  isExporting: boolean;
  onReviewPriorities: () => void;
  onExport: () => void;
}

export default function DashboardHero({ dateLabel, greeting, canExport, isExporting, onReviewPriorities, onExport }: Props) {
  const t = useT();
  return (
    <section className="wfx-hero wf-reveal" aria-labelledby="wfx-hero-title">
      <div className="wfx-hero-main">
        <div className="wf-eyebrow">{t("Dashboard / Overview")}{dateLabel && <> <span aria-hidden="true">·</span> {dateLabel}</>}</div>
        <h1 id="wfx-hero-title">{t("Workforce")} <em className="hl">{t("dashboard")}</em></h1>
        <p className="wfx-hero-lede">{greeting}{t("A live view of people operations, payroll readiness and work requiring attention.")}</p>
        <div className="wfx-hero-actions">
          <button type="button" className="wf-btn pri" onClick={onReviewPriorities}>{WfxIcon.chart} {t("Review priorities")}</button>
          {canExport && (
            <button type="button" className="wf-btn" onClick={onExport} disabled={isExporting}>
              {isExporting ? t("Exporting…") : t("Export report")}
            </button>
          )}
        </div>
      </div>

      <div className="wfx-hero-brand" aria-hidden="true">
        <span className="wfx-hero-word">{PRODUCT.name}<svg className="wfx-hero-spark" viewBox="0 0 24 24"><path d="M12 0 C13 8 16 11 24 12 C16 13 13 16 12 24 C11 16 8 13 0 12 C8 11 11 8 12 0 Z" /></svg></span>
        <span className="wfx-hero-tag">{PRODUCT.tagline}</span>
        <span className="wfx-hero-areas">{PRODUCT.areas.map(area => <span key={area}>{area}</span>)}</span>
      </div>

      <button type="button" className="wfx-hero-bot" onClick={openAssistant} aria-label={t("Ask AIRA")}>
        {/* eslint-disable-next-line @next/next/no-img-element -- the same mascot file as the floating assistant button */}
        <img src="/bot.png" alt="" draggable={false} />
        <span className="wfx-hero-ask">{WfxIcon.sparkle} {t("Ask AIRA")}</span>
      </button>
    </section>
  );
}
