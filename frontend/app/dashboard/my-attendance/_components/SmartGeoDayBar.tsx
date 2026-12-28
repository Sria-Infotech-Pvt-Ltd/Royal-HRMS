"use client";

// The stay of one day as a bar from first arrival to last departure; each break is an amber slice of it.
import { useT } from "@/hooks/useI18n";
import { formatClock } from "@/lib/smartGeoDay";
import type { DayBar } from "@/lib/smartGeoHistory";

interface SmartGeoDayBarProps {
  bar: DayBar;
}

export default function SmartGeoDayBar({ bar }: SmartGeoDayBarProps) {
  const t = useT();
  return (
    <div>
      <div className="sgh-bar" role="img" aria-label={`${formatClock(bar.startAt)} – ${formatClock(bar.endAt)}`}>
        {bar.segments.map(segment => (
          <span
            key={segment.number}
            className="sgh-bar-break"
            style={{ left: `${segment.leftPercent}%`, width: `${segment.widthPercent}%` }}
            title={`${t("Break {number}", { number: segment.number })}: ${formatClock(segment.startAt)} – ${segment.endAt ? formatClock(segment.endAt) : t("Now")}`}
          />
        ))}
      </div>
      <div className="sgh-bar-ends"><span>{formatClock(bar.startAt)}</span><span>{formatClock(bar.endAt)}</span></div>
      <div className="sgh-legend">
        <span><span className="sgh-dot" style={{ background: "var(--success)" }} />{t("Inside")}</span>
        <span><span className="sgh-dot" style={{ background: "var(--warn)" }} />{t("Breaks")}</span>
      </div>
    </div>
  );
}
