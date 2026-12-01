"use client";

// My Appraisals — every employee: own appraisals (current and history); reviewers also see the
// appraisals waiting for them, and managers their team's appraisals.

import { useState } from "react";
import { useRouter } from "next/navigation";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { type AppraisalRow } from "@/lib/performance";
import { AppraisalTable } from "../appraisals/_components/AppraisalSetup";

type Tab = "mine" | "review" | "team";
interface My { mine: AppraisalRow[]; to_review: AppraisalRow[]; hr_pending: AppraisalRow[]; team: AppraisalRow[] }

export default function MyAppraisalsPage() {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("mine");
  const { data, loading, error } = useFetch<My>(API.appraisals.my);
  const open = (r: AppraisalRow) => router.push(`/dashboard/my-appraisals/${r.id}`);
  const pending = (data?.to_review.length ?? 0) + (data?.hr_pending.length ?? 0);
  const current = (data?.mine ?? []).filter(r => ["self_review", "manager_review", "final_review", "finalized"].includes(r.stage));

  const tabBtn = (id: Tab, icon: string, label: string) => (
    <button className={`tab${tab === id ? " active" : ""}`} onClick={() => setTab(id)}>
      <i className={`ti ${icon}`} style={{ marginRight: 5 }} />{label}
    </button>
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">My Appraisals</div>
          <div className="page-sub">Your self-appraisals, results and history{pending ? ", and reviews waiting for you" : ""}.</div>
        </div>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {loading && <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>}
      {data && (
        <>
          {current.filter(r => r.stage === "self_review" || r.stage === "finalized").map(r => (
            <div key={r.id} className="alert alert-info mb-16" style={{ cursor: "pointer" }} onClick={() => open(r)}>
              <i className="ti ti-info-circle" /> {r.stage === "self_review"
                ? <>Your self-review for <b>{r.cycle_name}</b> is open{r.returned ? " (returned for correction)" : ""}.</>
                : <>Your appraisal <b>{r.cycle_name}</b> is finalized — please review and acknowledge it.</>} Open
            </div>
          ))}
          <div className="tabs">
            {tabBtn("mine", "ti-user", "My Appraisals")}
            {(pending > 0 || data.team.length > 0) && tabBtn("review", "ti-checklist", `To Review${pending ? ` (${pending})` : ""}`)}
            {data.team.length > 0 && tabBtn("team", "ti-users", "My Team")}
          </div>
          <div className="card card-body">
            {tab === "mine" && <AppraisalTable rows={data.mine} onOpen={open} />}
            {tab === "review" && (
              <>
                <AppraisalTable rows={data.to_review} onOpen={open} />
                {data.hr_pending.length > 0 && (
                  <>
                    <div style={{ fontWeight: 600, margin: "16px 0 8px" }}>Waiting for HR</div>
                    <AppraisalTable rows={data.hr_pending} onOpen={open} />
                  </>
                )}
              </>
            )}
            {tab === "team" && <AppraisalTable rows={data.team} onOpen={open} />}
          </div>
        </>
      )}
    </div>
  );
}
