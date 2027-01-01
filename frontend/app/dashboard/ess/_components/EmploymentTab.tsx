"use client";

// Self-service "Employment" tab (ESS -> Employment). Deliberately its own
// component rather than reusing app/dashboard/separation/page.tsx directly:
// that page is the shared HR/admin-facing Separation & Exit list (scope
// toggle, employee-code filter, table of everyone's requests) and is still
// reachable from its own sidebar entry — this tab is the narrower,
// employee-only "my assignment + my resignation request" view.
//
// "Current assignment" reads the same /employees/me/ endpoint
// ProfileSummaryTab.tsx uses. "Lifecycle requests" reads the employee's own
// separation requests (GET /separation/requests/ already scopes to the
// caller when no scope=team/employee_id is passed — see
// apps/hrms/views/separation.py). Resigning submits through
// ResignationRequestModal.tsx -> the same POST /separation/requests/ used
// elsewhere (profile/_components/SeparationCard.tsx, separation/page.tsx).

import { useState } from "react";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { API_BASE } from "@/lib/config";
import { fmtDate, statusBadgeClass } from "@/app/dashboard/separation/_workflow";
import type { PaginatedResponse, SeparationRequest } from "@/types/separation";
import { noticeSummaryLabel, type NoticeSummary } from "@/lib/employmentTerms";
import ResignationRequestModal from "./ResignationRequestModal";
import WorkStatusPanel from "@/components/work-status/WorkStatusPanel";
import { useT } from "@/hooks/useI18n";

interface EmploymentProfileData {
  employee_id:                string;
  designation:                string;
  work_location:               string | null;
  branch:                      string;
  employment_status:            string | null;
  employment_status_display:    string;
  notice?:                      NoticeSummary;
  reporting_manager?:           { name: string | null } | null;
}

interface Props {
  onNavigateToDocuments: () => void;
}

export default function EmploymentTab({ onNavigateToDocuments }: Props) {
  const t = useT();
  const [showResign, setShowResign] = useState(false);

  const { data: profile } = useFetch<EmploymentProfileData>(API.employees.me);
  const { data: sepPage, loading: sepLoading, error: sepError, refetch: refetchSep } =
    useFetch<PaginatedResponse<SeparationRequest>>(`${API.separation.list}?page_size=5`);

  const requests = sepPage?.results ?? [];

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20, flexWrap: "wrap", gap: 12 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 20 }}>{t("Employment & lifecycle")}</h2>
          <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--on-variant)" }}>
            {t("Review your current assignment and submit formal employment actions.")}
          </p>
        </div>
        <button className="btn btn-filled" onClick={() => setShowResign(true)}>
          <i className="ti ti-logout" /> {t("Start resignation request")}
        </button>
      </div>

      <div className="grid-2" style={{ alignItems: "stretch", marginBottom: 16 }}>
        <CurrentAssignmentCard profile={profile} />
        <EmploymentDocumentsCard onNavigateToDocuments={onNavigateToDocuments} />
      </div>
      <WorkStatusPanel />
      <LifecycleRequestsCard requests={requests} loading={sepLoading} error={sepError} />

      {showResign && (
        <ResignationRequestModal
          noticePeriodDays={profile?.notice?.current_days}
          onClose={() => setShowResign(false)}
          onSubmitted={() => { setShowResign(false); refetchSep(); }}
        />
      )}
    </div>
  );
}

function Tile({ label, value }: { label: string; value: string }) {
  return (
    <div style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
      <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{label}</div>
      <div style={{ fontSize: 14, fontWeight: 600, color: "var(--on-bg)", marginTop: 4 }}>{value}</div>
    </div>
  );
}

function CurrentAssignmentCard({ profile }: { profile: EmploymentProfileData | null | undefined }) {
  const t = useT();
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-id-badge-2" /> {t("Current assignment")}</div>
      </div>
      <div className="ess-pair" style={{ padding: "4px 20px 20px", gap: 14 }}>
        <Tile label={t("EMPLOYMENT STATUS")} value={profile?.employment_status_display || "—"} />
        <Tile label={t("EMPLOYEE ID")} value={profile?.employee_id || "—"} />
        <Tile label={t("POSITION")} value={profile?.designation || "—"} />
        <Tile label={t("REPORTING MANAGER")} value={profile?.reporting_manager?.name || t("Not assigned")} />
        <Tile label={t("LOCATION")} value={profile?.work_location || profile?.branch || "—"} />
        <Tile label={t("NOTICE PERIOD")} value={noticeSummaryLabel(profile?.notice) || "—"} />
      </div>
    </div>
  );
}

function EmploymentDocumentsCard({ onNavigateToDocuments }: { onNavigateToDocuments: () => void }) {
  const t = useT();
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-file-certificate" /> {t("Employment documents")}</div>
      </div>
      <div style={{ padding: "4px 24px 20px" }}>
        {/* Real on-demand PDF, generated server-side from the caller's own
            employee record and the actual Company letterhead config — see
            apps/accounts/services_employment_letter.py and
            MyEmploymentLetterPdfView. Content-Disposition: attachment forces
            the download, so no target="_blank" is needed. */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 0", borderBottom: "1px solid var(--outline-v)", gap: 12 }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 14 }}>{t("Employment verification letter")}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("For bank, visa or tenancy verification")}</div>
          </div>
          <a
            href={`${API_BASE}${API.employees.myEmploymentLetterPdf}`}
            className="btn btn-ghost btn-sm"
          >
            <i className="ti ti-download" /> {t("Download")}
          </a>
        </div>
        <button
          type="button"
          onClick={onNavigateToDocuments}
          style={{ width: "100%", textAlign: "left", background: "transparent", border: "none", cursor: "pointer", padding: "12px 0 0", display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}
        >
          <div>
            <div style={{ fontWeight: 600, fontSize: 14, color: "var(--on-bg)" }}>{t("All employee documents")}</div>
            <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{t("Identity, education and company documents")}</div>
          </div>
          <i className="ti ti-chevron-right" style={{ color: "var(--on-variant)" }} />
        </button>
      </div>
    </div>
  );
}

function LifecycleRequestsCard({ requests, loading, error }: {
  requests: SeparationRequest[]; loading: boolean; error: string | null;
}) {
  const t = useT();
  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title"><i className="ti ti-list-check" /> {t("Lifecycle requests")}</div>
          <div className="page-sub" style={{ marginTop: 2 }}>{t("Formal requests require manager and HR review; submitting does not change your status immediately.")}</div>
        </div>
      </div>
      {error && <div className="alert alert-error" style={{ margin: "0 24px 16px" }}>{error}</div>}
      {loading ? (
        <div className="empty-state">
          <i className="ti ti-loader-2 spin" />
          <h3>{t("Loading…")}</h3>
        </div>
      ) : requests.length === 0 ? (
        <div style={{ padding: "4px 24px 20px" }}>
          <div style={{ fontWeight: 600, fontSize: 14 }}>{t("No lifecycle actions pending")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>
            {t("Any resignation or employment letter request will appear here.")}
          </div>
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t("Request")}</th>
                <th>{t("Proposed last day")}</th>
                <th>{t("Status")}</th>
                <th>{t("Submitted")}</th>
              </tr>
            </thead>
            <tbody>
              {requests.map(r => (
                <tr key={r.id}>
                  <td style={{ fontWeight: 600 }}>{r.separation_type_display}</td>
                  <td>{fmtDate(r.proposed_last_working_day)}</td>
                  <td><span className={`badge ${statusBadgeClass(r.status)}`}>{r.status_display}</span></td>
                  <td style={{ color: "var(--on-variant)" }}>{fmtDate(r.request_date)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
