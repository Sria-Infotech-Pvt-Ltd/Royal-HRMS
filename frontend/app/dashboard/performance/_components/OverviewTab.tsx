"use client";

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import { formatDate } from "@/lib/formatDate";
import { STAT_CARDS, stageCounts } from "@/lib/performanceHub";
import type { AppraisalStatus } from "@/types/appraisal";
import type { ApiCycle, HubStats, StatCardKey } from "@/types/performanceHub";
import CycleTimeline from "./CycleTimeline";
import StageFunnel from "./StageFunnel";

interface OverviewTabProps {
  stats:       HubStats | null
  /** The cycle the timeline shows: the one filtered on, or the first active one. */
  cycle:       ApiCycle | null
  drafts:      ApiCycle[]
  today:       Date
  isLoading:   boolean
  onOpenCard:  (card: StatCardKey) => void
  onOpenStatus: (status: AppraisalStatus) => void
  onOpenCycles: () => void
  onCreate:    () => void
  onLaunch:    (id: string) => void
}

const MY_LINKS = [
  { href: "/dashboard/ess?tab=growth",     icon: "ti-target-arrow",  title: "My goals and feedback", text: "See your goals and ask for feedback." },
  { href: "/dashboard/ess?tab=appraisals", icon: "ti-file-certificate", title: "My appraisal",        text: "Write your self review and see your outcome." },
];

function StatCards({ stats, onOpenCard }: Pick<OverviewTabProps, "stats" | "onOpenCard">) {
  const t = useT();
  return (
    <div className="stats-grid perf-cards">
      {STAT_CARDS.map(card => (
        <button key={card.key} type="button" className="stat-card cand-stat" onClick={() => onOpenCard(card.key)} disabled={!stats}>
          <div className={`stat-icon ${card.tone}`}><i className={`ti ${card.icon}`} /></div>
          <div className="stat-label">{t(card.label)}</div>
          <div className="stat-value perf-stat-value">{stats ? stats[card.key] : "—"}</div>
          <div className="stat-sub">{t("Open the list")}</div>
        </button>
      ))}
    </div>
  );
}

function Attention({ stats, onOpenCard }: Pick<OverviewTabProps, "stats" | "onOpenCard">) {
  const t = useT();
  const items: { key: StatCardKey; text: string }[] = [
    { key: "hr_pending", text: t("Ready to calibrate") },
    { key: "ready_to_publish", text: t("Approved and ready to publish") },
    { key: "without_reviewer", text: t("Need a reviewer assigned") },
    { key: "overdue", text: t("Past their deadline") },
    { key: "disagreements", text: t("Acknowledged with disagreement") },
  ];
  const rows = items.filter(item => (stats?.[item.key] ?? 0) > 0);
  if (rows.length === 0) return <div className="perf-allclear"><i className="ti ti-circle-check" /> {t("Nothing needs your attention right now.")}</div>;
  return (
    <ul className="perf-attention">
      {rows.map(item => (
        <li key={item.key}>
          <span className="perf-tab-badge attn">{stats?.[item.key]}</span>
          <span className="perf-attention-text"><strong>{item.text}</strong></span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onOpenCard(item.key)}>{t("Open")}</button>
        </li>
      ))}
    </ul>
  );
}

function NoCycle({ drafts, onLaunch, onCreate }: Pick<OverviewTabProps, "drafts" | "onLaunch" | "onCreate">) {
  const t = useT();
  return (
    <div className="card perf-start">
      <i className="ti ti-calendar-plus perf-start-icon" />
      <h3>{t("No review cycle is running")}</h3>
      <p>{drafts.length > 0 ? t("Launch one of your drafts, or create a new cycle.") : t("Create a cycle to start collecting self reviews and manager reviews.")}</p>
      {drafts.length > 0 && (
        <ul className="perf-drafts">
          {drafts.map(draft => (
            <li key={draft.id}>
              <span><strong>{draft.name}</strong> · {t("{start} to {end}", { start: formatDate(draft.period_start), end: formatDate(draft.period_end) })}</span>
              <button type="button" className="btn btn-filled btn-sm" onClick={() => onLaunch(draft.id)}>{t("Preview and launch")}</button>
            </li>
          ))}
        </ul>
      )}
      <button type="button" className="btn btn-filled" onClick={onCreate}><i className="ti ti-plus" /> {t("New review cycle")}</button>
    </div>
  );
}

/** The first thing HR sees: real counts for the chosen filters, the cycle's timeline, where every appraisal is, and what needs doing now. */
export default function OverviewTab(props: OverviewTabProps) {
  const t = useT();
  const { stats, cycle, today, isLoading } = props;
  const counts = stageCounts(stats?.by_status);

  return (
    <div className="perf-stack">
      <StatCards stats={stats} onOpenCard={props.onOpenCard} />
      {!isLoading && stats?.active_cycles === 0 && !cycle ? (
        <NoCycle drafts={props.drafts} onLaunch={props.onLaunch} onCreate={props.onCreate} />
      ) : (
        <div className="perf-grid">
          <section className="card perf-card">
            <header><h3><i className="ti ti-timeline" /> {cycle ? t("{name} timeline", { name: cycle.name }) : t("Cycle timeline")}</h3></header>
            {cycle ? <CycleTimeline cycle={cycle} today={today} /> : <p className="perf-muted">{isLoading ? t("Loading…") : t("Choose a cycle to see its timeline.")}</p>}
          </section>
          <section className="card perf-card">
            <header><h3><i className="ti ti-filter" /> {t("Where every review is")}</h3><span className="perf-muted">{t("{count} total", { count: counts.total })}</span></header>
            <StageFunnel counts={counts} onSelect={props.onOpenStatus} />
          </section>
          <section className="card perf-card">
            <header><h3><i className="ti ti-bell-ringing" /> {t("Needs your attention")}</h3></header>
            <Attention stats={stats} onOpenCard={props.onOpenCard} />
          </section>
          <section className="card perf-card">
            <header><h3><i className="ti ti-bolt" /> {t("Quick actions")}</h3></header>
            <div className="perf-quick">
              <button type="button" className="perf-quick-tile" onClick={props.onCreate}><i className="ti ti-plus" /><strong>{t("New review cycle")}</strong><span>{t("Set the period and due dates.")}</span></button>
              <button type="button" className="perf-quick-tile" onClick={props.onOpenCycles}><i className="ti ti-calendar-time" /><strong>{t("Manage cycles")}</strong><span>{t("Launch, close and review past cycles.")}</span></button>
              {MY_LINKS.map(link => (
                <Link key={link.href} className="perf-quick-tile" href={link.href}><i className={`ti ${link.icon}`} /><strong>{t(link.title)}</strong><span>{t(link.text)}</span></Link>
              ))}
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
