"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { confirmDialog } from "@/components/DialogProvider";
import { useApprovalQueue } from "@/hooks/useApprovalQueue";
import { useT } from "@/hooks/useI18n";
import { usePerformanceHub } from "@/hooks/usePerformanceHub";
import { useUrlTab } from "@/hooks/useUrlTab";
import { statCardLabel } from "@/lib/performanceHub";
import type { AppraisalStatus } from "@/types/appraisal";
import type { ApiCycle, HubFilters, StatCardKey } from "@/types/performanceHub";
import PerformanceHeader, { type HubTab } from "./PerformanceHeader";
import HubFilterBar from "./HubFilterBar";
import OverviewTab from "./OverviewTab";
import ReviewQueueTab from "./ReviewQueueTab";
import ApprovalsTab from "./ApprovalsTab";
import CyclesTab from "./CyclesTab";
import SettingsTab from "./SettingsTab";
import CreateCycleModal from "./CreateCycleModal";
import CyclePreviewModal from "./CyclePreviewModal";
import AppraisalDetailModal from "./AppraisalDetailModal";

type Dialog = { kind: "create" } | { kind: "preview"; cycle: ApiCycle } | { kind: "review"; id: string } | null;

const APPROVER_TABS: HubTab[] = ["overview", "queue", "approvals", "cycles", "settings"];
const HR_TABS: HubTab[] = ["overview", "queue", "cycles", "settings"];

/** Performance, as HR runs it: real-count overview, the review queue, approvals (for approvers), cycles and settings. */
export default function PerformanceHub({ canApprove }: { canApprove: boolean }) {
  const t = useT();
  const router = useRouter();
  const hub = usePerformanceHub();
  const approvals = useApprovalQueue(canApprove);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [today] = useState(() => new Date());

  const tabs = canApprove ? APPROVER_TABS : HR_TABS;
  const [tab, setTab] = useUrlTab<HubTab>(tabs, "overview");
  const stats = hub.data?.stats ?? null;
  const timelineCycle = hub.cycles.find(cycle => cycle.id === hub.filters.cycle) ?? hub.cycles.find(cycle => cycle.status === "active") ?? null;
  const refreshAll = () => { hub.reload(); approvals.reload(); };
  const openQueue = (patch: Partial<HubFilters>) => { hub.updateFilters({ card: "", status: "", ...patch }); setTab("queue"); };
  const openLaunch = (id: string) => {
    const cycle = hub.cycles.find(item => item.id === id);
    if (cycle) setDialog({ kind: "preview", cycle });
  };
  const closeCycle = async (id: string) => {
    if (await confirmDialog(t("Close this review cycle? Appraisals still in progress keep their status; closed cycles cannot be reopened."))) hub.closeCycle(id);
  };
  const goBack = () => (window.history.length > 1 ? router.back() : router.push("/dashboard"));

  return (
    <div className="cand-page">
      <PerformanceHeader tab={tab} tabs={tabs} onTab={setTab} onBack={goBack}
        badges={{ queue: stats ? stats.hr_pending + stats.ready_to_publish : 0, approvals: approvals.data?.count ?? 0, cycles: hub.cycles.length }} />

      {hub.error && (
        <div className="alert alert-error"><i className="ti ti-alert-circle" /><div>{hub.error}</div>
          <button type="button" className="btn-link" style={{ marginLeft: "auto" }} onClick={hub.reload}>{t("Try again")}</button>
        </div>
      )}

      <div id="perf-panel" role="tabpanel" aria-labelledby={`perf-tab-${tab}`} className="perf-panel">
        {(tab === "overview" || tab === "queue") && (
          <HubFilterBar filters={hub.filters} cycles={hub.data?.cycles ?? []} branches={hub.branches} departments={hub.data?.filters.departments ?? []}
            employeeTypes={hub.data?.filters.employee_types ?? []} showSearch={tab === "queue"} onChange={hub.updateFilters} onClear={hub.clearFilters} />
        )}
        {tab === "overview" && (
          <OverviewTab stats={stats} cycle={timelineCycle} drafts={hub.cycles.filter(cycle => cycle.status === "draft")} today={today} isLoading={hub.isLoading}
            onOpenCard={(card: StatCardKey) => openQueue({ card })} onOpenStatus={(status: AppraisalStatus) => openQueue({ status })}
            onOpenCycles={() => setTab("cycles")} onCreate={() => setDialog({ kind: "create" })} onLaunch={openLaunch} />
        )}
        {tab === "queue" && (
          <ReviewQueueTab data={hub.data} filters={hub.filters} isLoading={hub.isLoading} cardLabel={t(statCardLabel(hub.filters.card))}
            onFilter={hub.updateFilters} onOpen={id => setDialog({ kind: "review", id })} />
        )}
        {tab === "approvals" && (
          <ApprovalsTab data={approvals.data} isLoading={approvals.isLoading} error={approvals.error} onPage={approvals.setPage} onOpen={id => setDialog({ kind: "review", id })} />
        )}
        {tab === "cycles" && (
          <CyclesTab cycles={hub.cycles} today={today} isLoading={hub.isLoading} busyId={hub.busyId} error={hub.actionError} onDismissError={hub.clearActionError}
            onCreate={() => setDialog({ kind: "create" })} onLaunch={openLaunch} onClose={closeCycle} />
        )}
        {tab === "settings" && <SettingsTab />}
      </div>

      {dialog?.kind === "create" && (
        <CreateCycleModal branches={hub.branches} branchList={hub.branchList} departmentSuggestions={hub.data?.filters.departments ?? []} onClose={() => setDialog(null)}
          onCreated={cycle => { hub.reload(); setDialog({ kind: "preview", cycle }); }} />
      )}
      {dialog?.kind === "preview" && (
        <CyclePreviewModal cycle={dialog.cycle} onClose={() => { setDialog(null); hub.reload(); }} onLaunched={() => { setDialog(null); hub.reload(); setTab("overview"); }} />
      )}
      {dialog?.kind === "review" && <AppraisalDetailModal reviewId={dialog.id} onClose={() => setDialog(null)} onChanged={refreshAll} />}
    </div>
  );
}
