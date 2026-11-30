"use client";

// Headcount at the end of each of the last six months as an area chart (plain SVG, no chart library), with a 3/6-month filter.
// Every point is a real month-end count from /dashboard/trends/headcount/.

import { useId, useState } from "react";
import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import type { HeadcountTrendPoint } from "@/types/dashboard";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import WidgetState from "./WidgetState";

const WIDTH = 560;
const HEIGHT = 170;
const PAD = { left: 34, right: 16, top: 26, bottom: 24 };

function scale(points: HeadcountTrendPoint[]) {
  const counts = points.map(point => point.count);
  const low = Math.max(0, Math.floor((Math.min(...counts) * 0.9) / 5) * 5);
  const high = Math.max(low + 5, Math.ceil((Math.max(...counts) * 1.05) / 5) * 5);
  const x = (index: number) => PAD.left + (points.length === 1 ? 0.5 : index / (points.length - 1)) * (WIDTH - PAD.left - PAD.right);
  const y = (count: number) => PAD.top + (1 - (count - low) / (high - low)) * (HEIGHT - PAD.top - PAD.bottom);
  return { x, y, low, high };
}

function TrendChart({ points }: { points: HeadcountTrendPoint[] }) {
  const t = useT();
  const gradientId = `wfx-area-${useId().replace(/:/g, "")}`;
  const { x, y, low, high } = scale(points);
  const line = points.map((point, index) => `${index === 0 ? "M" : "L"}${x(index)},${y(point.count)}`).join(" ");
  const area = `${line} L${x(points.length - 1)},${HEIGHT - PAD.bottom} L${x(0)},${HEIGHT - PAD.bottom} Z`;
  const ticks = [low, Math.round((low + high) / 2), high];
  return (
    <svg className="wfx-trend-svg" viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={t("Headcount by month: {values}", { values: points.map(point => `${point.label} ${point.count}`).join(", ") })}>
      <defs>
        <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0" stopColor="var(--brand)" stopOpacity="0.28" />
          <stop offset="1" stopColor="var(--brand)" stopOpacity="0.02" />
        </linearGradient>
      </defs>
      {ticks.map(tick => (
        <g key={tick}>
          <line x1={PAD.left} x2={WIDTH - PAD.right} y1={y(tick)} y2={y(tick)} className="wfx-gridline" />
          <text x={PAD.left - 8} y={y(tick) + 4} textAnchor="end" className="wfx-axis">{tick}</text>
        </g>
      ))}
      <path d={area} fill={`url(#${gradientId})`} />
      <path d={line} fill="none" stroke="var(--brand)" strokeWidth="2.4" strokeLinejoin="round" />
      {points.map((point, index) => {
        const isLast = index === points.length - 1;
        return (
          <g key={point.label}>
            <circle cx={x(index)} cy={y(point.count)} r={isLast ? 5 : 4} className={isLast ? "wfx-dot last" : "wfx-dot"}><title>{`${point.label}: ${point.count}`}</title></circle>
            <text x={x(index)} y={y(point.count) - 11} textAnchor="middle" className={isLast ? "wfx-val last" : "wfx-val"}>{point.count}</text>
            <text x={x(index)} y={HEIGHT - 6} textAnchor="middle" className="wfx-axis">{point.label.split(" ")[0]}</text>
          </g>
        );
      })}
    </svg>
  );
}

export default function WorkforceTrendCard({ data }: { data: WorkforceDashboardData }) {
  const t = useT();
  const [months, setMonths] = useState<3 | 6>(6);
  const { headcountTrend } = data;
  const series = headcountTrend.data?.series ?? [];
  const points = series.slice(-months);
  const joined = points.length >= 2 ? points[points.length - 1].count - points[0].count : null;

  return (
    <section className="wf-card wfx-card wfx-trend" aria-labelledby="wfx-trend-title">
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfIcon.people}</span>
        <div>
          <h2 id="wfx-trend-title">{t("Workforce trend")}</h2>
          <p>{t("Headcount at the end of each month")}</p>
        </div>
        <label className="wfx-select">
          <span className="sr-only">{t("Period")}</span>
          <select value={months} onChange={event => setMonths(Number(event.target.value) === 3 ? 3 : 6)}>
            <option value={6}>{t("Last 6 months")}</option>
            <option value={3}>{t("Last 3 months")}</option>
          </select>
        </label>
      </header>
      <WidgetState
        loading={headcountTrend.loading} status={headcountTrend.status} error={headcountTrend.error}
        isEmpty={points.length === 0} emptyText={t("No headcount history yet.")} onRetry={headcountTrend.refetch}
      >
        <TrendChart points={points} />
        {joined !== null && (
          <p className="wfx-foot">
            {t("Net change over the period: {change}", { change: `${joined > 0 ? "+" : ""}${joined}` })}
            <Link href="/dashboard/employees" className="wf-link">{t("Open employees")}</Link>
          </p>
        )}
      </WidgetState>
    </section>
  );
}
