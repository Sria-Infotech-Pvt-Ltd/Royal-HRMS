"use client";

import { useT } from "@/hooks/useI18n";

// A row of key facts for an information page: an icon, a big value and a short caption. Presentational only.

export interface InfoHighlight { value: string; label: string; /** A Tabler icon class, e.g. "ti-calendar-clock". */ icon?: string }

export default function InfoHighlights({ items, label }: { items: InfoHighlight[]; label: string }) {
  const t = useT();
  return (
    <div role="list" aria-label={t(label)} className="info-stats">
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
  );
}
