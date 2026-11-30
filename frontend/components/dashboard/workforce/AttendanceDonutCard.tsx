"use client";

// Today's attendance split as a donut: present (late arrivals, half days and open punches included), on leave and absent, from
// /dashboard/hr/attendance-summary/. Three theme colours that differ clearly from each other and from the track (WCAG 1.4.11).
// Each legend row opens the attendance page filtered to that status; the page itself decides which employees the viewer may see.

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import WidgetState from "./WidgetState";

const RADIUS = 52;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;

interface Slice { key: string; label: string; count: number; colour: string; href: string }

function Donut({ slices, total, centreLabel }: { slices: Slice[]; total: number; centreLabel: string }) {
  let offset = 0;
  const presentPct = total > 0 ? Math.round((slices[0].count / total) * 100) : 0;
  return (
    <div className="wfx-donut">
      <svg viewBox="0 0 132 132" aria-hidden="true">
        <circle cx="66" cy="66" r={RADIUS} className="wfx-donut-track" />
        {slices.map(slice => {
          const length = total > 0 ? (slice.count / total) * CIRCUMFERENCE : 0;
          const dash = <circle key={slice.key} cx="66" cy="66" r={RADIUS} fill="none" stroke={slice.colour} strokeWidth="16" strokeDasharray={`${length} ${CIRCUMFERENCE - length}`} strokeDashoffset={-offset} transform="rotate(-90 66 66)" />;
          offset += length;
          return dash;
        })}
      </svg>
      <span className="wfx-donut-centre"><b>{presentPct}%</b><small>{centreLabel}</small></span>
    </div>
  );
}

export default function AttendanceDonutCard({ data }: { data: WorkforceDashboardData }) {
  const t = useT();
  const { attendance } = data;
  const summary = attendance.data;
  const slices: Slice[] = [
    { key: "present", label: t("Present"), count: summary?.present ?? 0, colour: "var(--brand)", href: "/dashboard/attendance?status=present" },
    { key: "leave", label: t("On leave"), count: summary?.leave ?? 0, colour: "var(--info)", href: "/dashboard/attendance?status=on_leave" },
    { key: "absent", label: t("Absent"), count: summary?.absent ?? 0, colour: "var(--crit)", href: "/dashboard/attendance?status=absent" },
  ];
  const total = slices.reduce((sum, slice) => sum + slice.count, 0);

  return (
    <section className="wf-card wfx-card" aria-labelledby="wfx-att-title">
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfIcon.calendar}</span>
        <div>
          <h2 id="wfx-att-title">{t("Attendance today")}</h2>
          <p>{t("{count} late arrivals", { count: summary?.late ?? 0 })}</p>
        </div>
      </header>
      <WidgetState
        loading={attendance.loading} status={attendance.status} error={attendance.error}
        isEmpty={total === 0} emptyText={t("No attendance recorded yet today.")} onRetry={attendance.refetch}
      >
        <div className="wfx-att">
          <Donut slices={slices} total={total} centreLabel={t("Present")} />
          <ul className="wfx-legend">
            {slices.map(slice => (
              <li key={slice.key}>
                <Link href={slice.href}>
                  <i style={{ background: slice.colour }} aria-hidden="true" />
                  <span>{slice.label}</span>
                  <b>{slice.count}</b>
                  <small>({total > 0 ? Math.round((slice.count / total) * 100) : 0}%)</small>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      </WidgetState>
    </section>
  );
}
