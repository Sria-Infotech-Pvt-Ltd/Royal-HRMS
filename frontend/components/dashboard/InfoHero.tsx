"use client";

import { useT } from "@/hooks/useI18n";
import type { InfoHighlight } from "@/components/dashboard/InfoHighlights";

// The top of an information page that needs more than a title: a gradient panel with an icon, a headline and one sentence, beside a 2x2 grid of
// key numbers. Presentational only; every number it shows must be one the page itself states.

interface Props { icon: string; title: string; text: string; items: InfoHighlight[]; label: string }

export default function InfoHero({ icon, title, text, items, label }: Props) {
  const t = useT();
  return (
    <div className="info-hero">
      <div className="info-hero-main">
        <i className={`ti ${icon} info-hero-watermark`} aria-hidden="true" />
        <span className="info-hero-chip" aria-hidden="true"><i className={`ti ${icon}`} /></span>
        <h2 className="info-hero-title">{t(title)}</h2>
        <p className="info-hero-text">{t(text)}</p>
      </div>
      <div role="list" aria-label={t(label)} className="info-stats info-stats--grid2">
        {items.map(item => (
          <div key={item.label} role="listitem" className="info-stat">
            {item.icon && <span aria-hidden="true" className="info-chip"><i className={`ti ${item.icon}`} /></span>}
            <div>
              <div className="info-stat-value">{t(item.value)}</div>
              <div className="info-stat-label">{t(item.label)}</div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
