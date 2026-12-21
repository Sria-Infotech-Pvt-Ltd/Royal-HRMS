"use client";

import styles from "./hrHome.module.css";
import { countOrDash, relativeTime, totalPending, type PendingRequestRow } from "@/lib/hrHome";
import { notificationRoute } from "@/lib/notificationRoutes";
import type { RouteOpener } from "@/lib/routeAccess";
import type { PipelineCounts } from "@/hooks/useHrHomeData";
import type { Notification } from "@/types/notifications";
import { useT } from "@/hooks/useI18n";

const ROW_ICONS: Record<string, string> = {
  face: "ti-face-id", leave: "ti-calendar-off", wfh: "ti-home-2", expense: "ti-receipt", other: "ti-file-description",
};

interface PendingProps {
  rows: PendingRequestRow[];
  isLoading: boolean;
  /** Opens the Approvals page; undefined when this person may not open it. */
  onOpen?: () => void;
  openRoute: RouteOpener;
}

/** Each row opens Approvals on its own workflow, filtered to what the row counts. */
export function HrPendingRequestsCard({ rows, isLoading, onOpen, openRoute }: PendingProps) {
  const t = useT();
  const total = totalPending(rows);
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-inbox" /> {t("My Pending Requests")}{rows.length > 0 && !isLoading ? ` (${total})` : ""}</h2>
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
            <span className={`${styles.badge} ${row.count === 0 ? styles.badgeZero : ""}`}>{row.count}</span>
          </button>
        );
      })}
    </section>
  );
}

interface PipelineProps {
  pipeline: PipelineCounts;
  /** Opens the recruitment list (it has no per-stage filter, so every stage opens it); undefined without access. */
  onOpen?: () => void;
}

export function HrPipelineCard({ pipeline, onOpen }: PipelineProps) {
  const t = useT();
  const stages = [
    { key: "positions", label: "Open Positions", icon: "ti-briefcase", value: null, tone: styles.stageViolet },
    { key: "applications", label: "Applications", icon: "ti-users", value: pipeline.applications, tone: styles.stageBlue },
    { key: "screening", label: "Screening", icon: "ti-search", value: pipeline.screening, tone: styles.stageGreen },
    { key: "interviews", label: "Interviews", icon: "ti-calendar-event", value: pipeline.interviews, tone: styles.stageAmber },
    { key: "offer", label: "Offer Stage", icon: "ti-file-certificate", value: pipeline.offerStage, tone: styles.stageOrange },
  ];
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-filter" /> {t("Recruitment Pipeline")}</h2>
        {onOpen && <button type="button" className={styles.viewAll} onClick={onOpen}>{t("View All →")}</button>}
      </div>
      {stages.map(stage => {
        const title = stage.value === null ? t("No data source for this figure yet") : undefined;
        const body = (
          <>
            <span><i className={`ti ${stage.icon}`} />{t(stage.label)}</span>
            <span className={styles.stageValue}>{countOrDash(stage.value)}</span>
          </>
        );
        return onOpen
          ? <button key={stage.key} type="button" className={`${styles.stage} ${stage.tone} ${styles.stageLink}`} title={title} onClick={onOpen}>{body}</button>
          : <div key={stage.key} className={`${styles.stage} ${stage.tone}`} title={title}>{body}</div>;
      })}
    </section>
  );
}

interface ActivityProps {
  activities: Notification[];
  now: Date | null;
  isLoading: boolean;
  openRoute: RouteOpener;
}

/** The person's own latest notifications, which is where approvals and requests addressed to them are announced. Each
    opens the same page the notification bell opens for it. */
export function HrRecentActivitiesCard({ activities, now, isLoading, openRoute }: ActivityProps) {
  const t = useT();
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-history" /> {t("Recent Activities")}</h2>
      </div>
      {isLoading && <div className={styles.emptyFill}>{t("Loading…")}</div>}
      {!isLoading && activities.length === 0 && <div className={styles.emptyFill}>{t("No recent activity.")}</div>}
      {!isLoading && activities.map(activity => {
        const open = openRoute(notificationRoute(activity));
        const body = (
          <>
            <span className={styles.rowIcon}><i className="ti ti-user" /></span>
            <div>
              <div className={styles.activityText}><strong>{activity.title}</strong>{activity.message ? ` — ${activity.message}` : ""}</div>
              <div className={styles.activityTime}>{now ? relativeTime(activity.created_at, now) : ""}</div>
            </div>
          </>
        );
        return open
          ? <button key={activity.id} type="button" className={`${styles.activity} ${styles.activityLink}`} onClick={open}>{body}</button>
          : <div key={activity.id} className={styles.activity}>{body}</div>;
      })}
    </section>
  );
}

interface ComplianceProps {
  attendanceExceptions: number | null;
  /** Opens Attendance; undefined when this person may not open it. */
  onOpenAttendance?: () => void;
}

/** Document verifications and policy acknowledgements have no count source yet, so they show a dash. */
export function HrTeamComplianceCard({ attendanceExceptions, onOpenAttendance }: ComplianceProps) {
  const t = useT();
  const rows = [
    { key: "exceptions", label: "Attendance Exceptions", icon: "ti-alert-triangle", value: attendanceExceptions, onClick: onOpenAttendance },
    { key: "documents", label: "Document Verifications", icon: "ti-file-check", value: null, onClick: undefined },
    { key: "policies", label: "Policy Acknowledgements", icon: "ti-shield-check", value: null, onClick: undefined },
  ];
  return (
    <section className={styles.card}>
      <div className={styles.cardHead}>
        <h2 className={styles.cardTitle}><i className="ti ti-shield-check" /> {t("Team & Compliance")}</h2>
      </div>
      {rows.map(row => (
        <button key={row.key} type="button" className={styles.row} onClick={row.onClick} disabled={!row.onClick}
          title={row.value === null && !row.onClick ? t("No data source for this figure yet") : undefined}>
          <span className={styles.rowLeft}>
            <span className={styles.rowIcon}><i className={`ti ${row.icon}`} /></span>
            <span className={styles.rowLabel}>{t(row.label)}</span>
          </span>
          <span className={`${styles.badge} ${styles.badgeWarn}`}>{countOrDash(row.value)}</span>
        </button>
      ))}
    </section>
  );
}
