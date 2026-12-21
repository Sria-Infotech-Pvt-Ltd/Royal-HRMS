"use client";

import styles from "@/components/dashboard/hrhome/hrHome.module.css";
import { relativeTime } from "@/lib/hrHome";
import { donutArcs, totalTeamPending, type TeamApprovalRow, type TeamBreakdown } from "@/lib/managerHome";
import { KIND_LABELS } from "@/lib/approvalOverview";
import { buildApprovalsLink } from "@/lib/approvalLink";
import type { RouteOpener } from "@/lib/routeAccess";
import type { ApprovalKind } from "@/app/dashboard/approvals/_data";
import type { ManagerActivityEntry } from "@/types/managerDashboard";
import { useT } from "@/hooks/useI18n";

const RADIUS = 62;

interface OverviewProps {
  breakdown: TeamBreakdown;
  isLoading: boolean;
  onOpenTeam: (() => void) | null;
  openRoute: RouteOpener;
}

/** Today's team split, from each direct report's attendance status. Each legend row opens the Attendance page filtered to that
    status (it lists only this manager's team), when the manager may open that page. */
export function TeamOverviewCard({ breakdown, isLoading, onOpenTeam, openRoute }: OverviewProps) {
  const t = useT();
  const arcs = donutArcs(breakdown, RADIUS);
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-chart-donut" /> {t("Team Overview")}</h2>
        {onOpenTeam && <button type="button" className={styles.viewAll} onClick={onOpenTeam}>{t("View Team →")}</button>}
      </div>
      {isLoading ? <div className={styles.emptyFill}>{t("Loading…")}</div> : (
        <div className={styles.donutWrap}>
          <div className={styles.donut}>
            <svg viewBox="0 0 160 160" width="168" height="168" role="img" aria-label={t("Team attendance today")}>
              <circle cx="80" cy="80" r={RADIUS} fill="none" stroke="color-mix(in srgb, var(--brand) 8%, transparent)" strokeWidth="18" />
              {arcs.map(arc => (
                <circle key={arc.key} cx="80" cy="80" r={RADIUS} fill="none" stroke={arc.color} strokeWidth="18"
                  strokeDasharray={arc.dash} strokeDashoffset={arc.offset} transform="rotate(-90 80 80)" />
              ))}
            </svg>
            <div className={styles.donutCentre}>
              <div className={styles.donutTotal}>{breakdown.total}</div>
              <div className={styles.donutCaption}>{t("Team")}<br />{t("Members")}</div>
            </div>
          </div>
          <div className={styles.legend}>
            {arcs.map(arc => {
              const open = arc.href ? openRoute(arc.href) : undefined;
              const body = (
                <>
                  <span><span className={styles.legendDot} style={{ background: arc.color }} />{t(arc.label)}</span>
                  <span className={styles.legendValue}>{arc.value}</span>
                </>
              );
              return open
                ? <button key={arc.key} type="button" className={`${styles.legendRow} ${styles.legendLink}`} onClick={open}>{body}</button>
                : <div key={arc.key} className={styles.legendRow}>{body}</div>;
            })}
          </div>
        </div>
      )}
    </section>
  );
}

const ROW_ICONS: Record<string, string> = {
  leave: "ti-beach", wfh: "ti-home-2", expense: "ti-receipt", attendance_correction: "ti-clock-edit", separation: "ti-user-minus",
};

interface ApprovalsProps {
  rows: TeamApprovalRow[];
  isLoading: boolean;
  // Undefined when the manager may not open the Approvals page — that page would bounce them back to their workspace.
  onOpen?: () => void;
  openRoute: RouteOpener;
}

/** Each row opens Team Approvals on its own workflow, showing what is pending. */
export function PendingTeamApprovalsCard({ rows, isLoading, onOpen, openRoute }: ApprovalsProps) {
  const t = useT();
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-inbox" /> {t("Pending Team Approvals")}{rows.length > 0 && !isLoading ? ` (${totalTeamPending(rows)})` : ""}</h2>
        {onOpen && <button type="button" className={styles.viewAll} onClick={onOpen}>{t("View All →")}</button>}
      </div>
      {isLoading && <div className={styles.emptyFill}>{t("Loading…")}</div>}
      {!isLoading && rows.length === 0 && <div className={styles.emptyFill}>{t("No approval workflows are assigned to you.")}</div>}
      {!isLoading && rows.map(row => {
        const open = openRoute(row.href);
        return (
          <button key={row.key} type="button" className={styles.row} onClick={open} disabled={!open}>
            <span className={styles.rowLeft}>
              <span className={styles.rowIcon}><i className={`ti ${ROW_ICONS[row.key] ?? "ti-file"}`} /></span>
              <span>
                <div className={styles.rowLabel}>{t(row.label)}</div>
                <div className={styles.rowSub}>{t(row.sub)}</div>
              </span>
            </span>
            <span className={`${styles.badge} ${row.count === 0 ? styles.badgeZero : styles.badgeWarn}`}>{row.count}</span>
          </button>
        );
      })}
    </section>
  );
}

interface ActivityProps {
  activity: ManagerActivityEntry[];
  now: Date | null;
  isLoading: boolean;
}

/** What the manager's direct reports have done recently, from the audit trail the manager endpoint already returns. */
export function RecentTeamActivityCard({ activity, now, isLoading }: ActivityProps) {
  const t = useT();
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-history" /> {t("Recent Team Activity")}</h2>
      </div>
      {isLoading && <div className={styles.emptyFill}>{t("Loading…")}</div>}
      {!isLoading && activity.length === 0 && <div className={styles.emptyFill}>{t("No recent team activity.")}</div>}
      {!isLoading && activity.slice(0, 4).map((entry, index) => (
        <div key={`${entry.employee_id}-${entry.created_at}-${index}`} className={styles.activity}>
          <span className={styles.rowIcon}><i className="ti ti-user" /></span>
          <div>
            <div className={styles.activityText}><strong>{entry.employee_name || entry.employee_id}</strong> — {entry.description}</div>
            <div className={styles.activityTime}>{now ? relativeTime(entry.created_at, now) : ""}</div>
          </div>
        </div>
      ))}
    </section>
  );
}

interface MonthProps {
  counts: Record<ApprovalKind, number>;
  kinds: ApprovalKind[];
  /** YYYY-MM of "this month"; null before the viewer's clock is read (the link then covers every month). */
  month: string | null;
  openRoute: RouteOpener;
}

const TONES = [styles.stageViolet, styles.stageBlue, styles.stageAmber, styles.stageGreen, styles.stageOrange];

/** Requests submitted this month that are still waiting on this manager (the lists only hold what is waiting for them). Each
    workflow opens Team Approvals filtered to its pending requests submitted this month. */
export function TeamRequestsMonthCard({ counts, kinds, month, openRoute }: MonthProps) {
  const t = useT();
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-calendar-stats" /> {t("Team Requests (This Month)")}</h2>
      </div>
      <p style={{ margin: "0 0 10px", fontSize: 12, color: "var(--on-variant)" }}>{t("Submitted this month and still waiting for your decision.")}</p>
      {kinds.length === 0 && <div className={styles.emptyFill}>{t("No approval workflows are assigned to you.")}</div>}
      {kinds.map((kind, index) => {
        const open = openRoute(buildApprovalsLink({ type: kind, status: "pending", month }));
        const tone = TONES[index % TONES.length];
        const body = (
          <>
            <span>{t(KIND_LABELS[kind])}</span>
            <span className={styles.stageValue}>{counts[kind]}</span>
          </>
        );
        return open
          ? <button key={kind} type="button" className={`${styles.stage} ${tone} ${styles.stageLink}`} onClick={open}>{body}</button>
          : <div key={kind} className={`${styles.stage} ${tone}`}>{body}</div>;
      })}
    </section>
  );
}
