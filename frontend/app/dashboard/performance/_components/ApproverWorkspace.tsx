"use client";

// Performance, for someone who approves appraisals or their compensation but does not run the review cycles: the
// appraisals waiting for their decision, each opening the full appraisal with the steps they may take.

import { useState } from "react";
import { useApprovalQueue } from "@/hooks/useApprovalQueue";
import { useT } from "@/hooks/useI18n";
import AppraisalDetailModal from "./AppraisalDetailModal";
import ApprovalsTab from "./ApprovalsTab";

/** `isStandalone`: the whole page (with its own heading), for someone who reviews no team. */
export default function ApproverWorkspace({ isStandalone = false }: { isStandalone?: boolean }) {
  const t = useT();
  const approvals = useApprovalQueue(true);
  const [openId, setOpenId] = useState<string | null>(null);
  const section = (
    <section className="module-card perf-approvals">
      <h2>{t("Appraisals waiting for your decision")}</h2>
      <p>{t("Approve appraisals, decide recommended increments and promotions, and apply approved increments to salary.")}</p>
      <ApprovalsTab data={approvals.data} isLoading={approvals.isLoading} error={approvals.error} onPage={approvals.setPage} onOpen={setOpenId} />
      {openId && <AppraisalDetailModal reviewId={openId} onClose={() => setOpenId(null)} onChanged={approvals.reload} />}
    </section>
  );
  if (!isStandalone) return section;
  return (
    <div className="plain-stack">
      <div className="pagehead">
        <div>
          <h1>{t("Appraisal")} <em>{t("approvals")}</em></h1>
          <p className="lede">{t("Final approval of appraisals and their increment and promotion decisions.")}</p>
        </div>
      </div>
      {section}
    </div>
  );
}
