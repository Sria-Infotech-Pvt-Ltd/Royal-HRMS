"use client";

// Work waiting on HR, most urgent first: blocked payroll records (critical in the week before the pay date), then approvals,
// timesheets, exits and work-from-home requests, then attendance exceptions, candidate and onboarding reviews, probations due and
// Face ID registrations, then document compliance. Counts come from the overview and the HR action queue (which sends a kind only
// to people who may act on it); each row opens the page where the work is done.

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import type { WorkforceDashboardData } from "@/hooks/useWorkforceDashboard";
import { localIsoDate, priorityItems } from "@/lib/workforceDashboard";
import { useAfterMount } from "@/hooks/useAfterMount";
import type { DashboardOverview } from "@/types/dashboard";
import { WfIcon } from "@/components/dashboard/WorkforceWidgets";
import WidgetState from "./WidgetState";
import { WfxIcon } from "./WfxIcon";

const VISIBLE_ROWS = 5;
// Module-level so useAfterMount gets a stable function; the viewer's own day decides how near the pay date is.
const todayIso = () => localIsoDate(new Date());

interface Props { overview: DashboardOverview | null; overviewLoading: boolean; data: WorkforceDashboardData }

export default function PriorityInboxCard({ overview, overviewLoading, data }: Props) {
  const t = useT();
  const { actionQueue, payroll } = data;
  const today = useAfterMount(todayIso, "");
  // A paid or closed cycle has no pay date ahead: its past pay date must not keep blocked records critical.
  const cycle = payroll.data;
  const payDate = cycle && !["paid", "closed"].includes(cycle.cycle_status) ? cycle.pay_date : "";
  const items = priorityItems(actionQueue.data, overview, payDate, today);
  const isLoading = overviewLoading || actionQueue.loading;

  return (
    <section className="wf-card wfx-card" aria-labelledby="wfx-inbox-title" id="wfx-priority-inbox" tabIndex={-1}>
      <header className="wfx-card-head">
        <span className="wfx-head-ico">{WfxIcon.target}</span>
        <div>
          <h2 id="wfx-inbox-title">{t("Priority inbox")}</h2>
          <p>{t("Most urgent first")}</p>
        </div>
        {!isLoading && items.length > 0 && <span className="wfx-badge">{t("{count} items", { count: items.length })}</span>}
      </header>
      <WidgetState
        loading={isLoading} status={overview ? null : actionQueue.status} error={overview ? null : actionQueue.error}
        isEmpty={items.length === 0} emptyText={t("All clear: nothing is waiting on you.")} onRetry={actionQueue.refetch}
      >
        <ul className="wfx-inbox">
          {items.slice(0, VISIBLE_ROWS).map(item => (
            <li key={item.key}>
              <Link href={item.href} className={`wfx-inbox-row ${item.tone}`}>
                <span className={`wfx-dot-ico ${item.tone}`} aria-hidden="true" />
                <span className="wfx-inbox-text">{item.label}</span>
                {WfIcon.chevron}
              </Link>
            </li>
          ))}
        </ul>
        {items.length > VISIBLE_ROWS && <Link href="/dashboard/approvals" className="wf-link wfx-foot-link">{t("View all in Approvals")}</Link>}
      </WidgetState>
    </section>
  );
}
