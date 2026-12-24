"use client";

import styles from "./hrHome.module.css";
import { HR_HOME_LINKS, countOrDash, greetingFor } from "@/lib/hrHome";
import HolderAvatar from "@/app/dashboard/org-chart/_components/HolderAvatar";
import { useOwnPhoto } from "@/hooks/useOwnPhoto";
import type { RouteOpener } from "@/lib/routeAccess";
import type { DashboardOverview } from "@/types/dashboard";
import type { PipelineCounts } from "@/hooks/useHrHomeData";
import { useT } from "@/hooks/useI18n";

interface BannerProps {
  /** The screen's title; the HR dashboard's by default. The Manager dashboard shares this banner. */
  title?: string;
  name: string;
  designation: string;
  /** Null until mounted, so the greeting is not computed on the server (it would not match the browser's clock). */
  now: Date | null;
  /** Opens the person's own workspace (/dashboard/ess, open to everyone signed in). */
  onOpenWorkspace?: () => void;
}

export function HrHomeBanner({ title = "HR Dashboard", name, designation, now, onOpenWorkspace }: BannerProps) {
  const t = useT();
  const photoUrl = useOwnPhoto();
  const firstName = name.trim().split(/\s+/)[0] ?? "";
  return (
    <section className={styles.banner}>
      <div className={styles.bannerLeft}>
        <HolderAvatar name={name} photoUrl={photoUrl} className={styles.avatar} />
        <div>
          <h1 className={styles.bannerTitle}>{t(title)}</h1>
          <p className={styles.bannerSub}>
            {now ? t("{greeting}, {name}", { greeting: t(greetingFor(now.getHours())), name: firstName }) : firstName}
            {designation && <><span>|</span>{designation}</>}
          </p>
        </div>
      </div>
      {onOpenWorkspace && (
        <button type="button" className={styles.bannerButton} onClick={onOpenWorkspace}>
          <i className="ti ti-user" /> {t("My Workspace")} <i className="ti ti-arrow-right" />
        </button>
      )}
    </section>
  );
}

interface TilesProps {
  overview: DashboardOverview | null;
  pendingApprovals: number | null;
  pipeline: PipelineCounts;
  isLoading: boolean;
  openRoute: RouteOpener;
}

export interface StatTile {
  key: string;
  label: string;
  icon: string;
  value: number | null;
  sub?: string;
  subGood?: boolean;
  /** Opens the screen this figure comes from; without it the tile is not a link. */
  onOpen?: () => void;
}

/** A row of stat tiles. A tile whose value is null shows a dash: a figure with no data source is never invented. */
export function StatTiles({ tiles, isLoading }: { tiles: StatTile[]; isLoading: boolean }) {
  const t = useT();
  return (
    <div className={styles.tiles}>
      {tiles.map(tile => {
        const body = (
          <>
            <div className={styles.tileIcon}><i className={`ti ${tile.icon}`} /></div>
            <div style={{ minWidth: 0 }}>
              <div className={styles.tileLabel}>{t(tile.label)}</div>
              <div className={styles.tileValue}>{isLoading && tile.value === null ? "…" : countOrDash(tile.value)}</div>
              {tile.sub && <div className={`${styles.tileSub} ${tile.subGood ? styles.tileSubGood : ""}`}>{t(tile.sub)}</div>}
            </div>
          </>
        );
        return tile.onOpen
          ? <button key={tile.key} type="button" className={`${styles.tile} ${styles.tileLink}`} onClick={tile.onOpen}>{body}</button>
          : <div key={tile.key} className={styles.tile}>{body}</div>;
      })}
    </div>
  );
}

/** The six stat tiles, each opening the screen its figure comes from (when the person may open it). A figure with no data
    source (open requisitions) is a dash, not a number, and links nowhere. */
export function HrHomeTiles({ overview, pendingApprovals, pipeline, isLoading, openRoute }: TilesProps) {
  const t = useT();
  const tiles: StatTile[] = [
    {
      key: "employees", label: "Total Employees", icon: "ti-users", value: overview?.total_headcount ?? null,
      sub: overview && overview.new_this_month > 0 ? t("↑ +{count} this month", { count: overview.new_this_month }) : undefined, subGood: true,
      onOpen: openRoute(HR_HOME_LINKS.employees),
    },
    { key: "requests", label: "Open Requests", icon: "ti-file-text", value: overview?.open_requests ?? null, onOpen: openRoute(HR_HOME_LINKS.approvals) },
    { key: "approvals", label: "Pending Approvals", icon: "ti-calendar-check", value: pendingApprovals, onOpen: openRoute(HR_HOME_LINKS.approvals) },
    { key: "requisitions", label: "Open Requisitions", icon: "ti-users-group", value: null, sub: "not tracked yet" },
    { key: "interviews", label: "Active Interviews", icon: "ti-briefcase", value: pipeline.interviews, onOpen: openRoute(HR_HOME_LINKS.recruitment) },
    {
      key: "onboarding", label: "Onboarding", icon: "ti-calendar-event", value: overview?.onboarding_in_progress ?? null, sub: "in progress",
      onOpen: openRoute(HR_HOME_LINKS.onboarding),
    },
  ];
  return <StatTiles tiles={tiles} isLoading={isLoading} />;
}
