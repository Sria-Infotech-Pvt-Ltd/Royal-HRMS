"use client";

// Self-service "Policies & assets" — three read surfaces plus one write path:
//
// - Company policies: real policy documents from the existing Document
//   Center (GET /documents/?category=policy — apps/accounts/views.py:
//   DocumentListCreateView.get, already open to any authenticated user).
//   No dedicated "policy" model/endpoint exists, so this reuses that data
//   rather than inventing a second policy list.
// - Assigned assets: read-only view of company assets issued to the current
//   employee, via the existing GET /onboarding/assets/ endpoint (see
//   AssignedAssetsCard below for why no backend change was needed there).
// - Asset requests: a NEW asset an employee wants issued has no backing
//   model of its own. Rather than add a dedicated Django app/model for a
//   single free-text request, this reuses the existing generic HR Help
//   support-request model (apps/hrms/models.py:HRHelpRequest) with a new
//   'asset_request' topic choice — same pattern every other HR Help topic
//   already follows, and it comes with a list/detail endpoint, status
//   workflow, and permission-scoped visibility for free.
// - Policy quick reference: static illustrative guidance only (explicitly
//   called out in the design as demo copy, not sourced from any policy
//   engine).

import { tr } from "@/lib/i18n/tr";
import { useState } from "react";
import Link from "next/link";
import { useFetch } from "@/hooks/useFetch";
import { usePermission } from "@/hooks/usePermission";
import { API } from "@/lib/api/endpoints";
import { DOCUMENTS_BASE, CATEGORY_META, type ApiDocument } from "../../documents/_data";
import { formatDate } from "@/lib/formatDate";
import AssetRequestModal, { type ApiHrHelpRequestLite, ASSET_REQUEST_TOPIC } from "./AssetRequestModal";

interface ApiAsset {
  id: string;
  asset_type: string;
  asset_type_display: string;
  tag_number: string;
  condition: string;
  issued_at: string;
  returned_at: string;
}
interface PagedResponse<T> { results: T[]; count: number }

const STATUS_BADGE: Record<string, string> = {
  open: "badge-warn", in_progress: "badge-info", resolved: "badge-success",
};

function formatMonthYear(iso: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}

export default function PoliciesAssetsTab() {
  const [isRequestModalOpen, setIsRequestModalOpen] = useState(false);

  const { data: assets, loading: assetsLoading, error: assetsError } =
    useFetch<ApiAsset[]>(API.onboarding.assets);
  const { data: policyPage, loading: policiesLoading, error: policiesError } =
    useFetch<PagedResponse<ApiDocument>>(`${DOCUMENTS_BASE}?category=policy&page_size=10`);
  const { data: requestPage, loading: requestsLoading, error: requestsError, refetch: refetchRequests } =
    useFetch<PagedResponse<ApiHrHelpRequestLite>>(`${API.hrHelp.list}?page_size=50&mine=1`);

  const assetList = assets ?? [];
  const policyList = policyPage?.results ?? [];
  const assetRequests = (requestPage?.results ?? []).filter(r => r.topic === ASSET_REQUEST_TOPIC);

  return (
    <div>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 20, flexWrap: "wrap", gap: 12 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 20 }}>{tr("Policies & assets")}</h2>
          <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--on-variant)" }}>
            {tr("Access company guidance and track assigned equipment.")}
          </p>
        </div>
        <button className="btn btn-filled" onClick={() => setIsRequestModalOpen(true)}>
          <i className="ti ti-plus" /> {tr("Request an asset")}
        </button>
      </div>

      <div className="grid-2" style={{ alignItems: "stretch", marginBottom: 20 }}>
        <CompanyPoliciesCard
          policies={policyList}
          loading={policiesLoading}
          error={policiesError}
        />
        <AssignedAssetsCard
          assets={assetList}
          loading={assetsLoading}
          error={assetsError}
          onReportIssue={() => setIsRequestModalOpen(true)}
        />
      </div>
      <AssetRequestsCard requests={assetRequests} loading={requestsLoading} error={requestsError} />
      <PolicyQuickReferenceGrid />

      {isRequestModalOpen && (
        <AssetRequestModal
          onClose={() => setIsRequestModalOpen(false)}
          onSubmitted={() => { setIsRequestModalOpen(false); refetchRequests(); }}
        />
      )}
    </div>
  );
}

function CompanyPoliciesCard({ policies, loading, error }: {
  policies: ApiDocument[]; loading: boolean; error: string | null;
}) {
  const canViewDocuments = usePermission("documents.view");
  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title"><i className="ti ti-file-text" /> {tr("Company policies")}</div>
          <div className="page-sub" style={{ marginTop: 2 }}>{tr("Read the current published version before raising an exception.")}</div>
        </div>
        {canViewDocuments && <Link href="/dashboard/documents" className="btn-link">{tr("All policies, forms and templates")}</Link>}
      </div>
      {error && <div className="alert alert-error" style={{ margin: "0 24px 16px" }}>{error}</div>}
      {loading ? (
        <div className="empty-state">
          <i className="ti ti-loader-2 spin" />
          <h3>{tr("Loading policies…")}</h3>
        </div>
      ) : policies.length === 0 ? (
        <div className="empty-state">
          <i className="ti ti-file-text" />
          <h3>{tr("No policy documents yet")}</h3>
          <p>{tr("Policy documents uploaded to the Document Center will appear here.")}</p>
        </div>
      ) : (
        <div style={{ padding: "4px 24px 16px" }}>
          {policies.map(doc => (
            <div key={doc.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 0", borderBottom: "1px solid var(--outline-v)", gap: 12 }}>
              <div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{doc.title}</div>
                {/* Real version/effective_date from the Document model when set (policy
                    documents only — see accounts/models.py:Document.version/effective_date).
                    Falls back to the plain category label for any document that has no
                    version set, rather than fabricating one. */}
                <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
                  {doc.version
                    ? <>v{doc.version}{doc.effective_date && <> · {tr("Effective {date}", { date: formatMonthYear(doc.effective_date) })}</>}</>
                    : tr(CATEGORY_META[doc.category].label)}
                </div>
              </div>
              <a className="btn btn-ghost btn-sm" href={doc.file_url} target="_blank" rel="noreferrer">
                <i className="ti ti-download" /> {tr("Download")}
              </a>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AssignedAssetsCard({ assets, loading, error, onReportIssue }: {
  assets: ApiAsset[]; loading: boolean; error: string | null; onReportIssue: () => void;
}) {
  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div className="card-title"><i className="ti ti-device-laptop" /> {tr("Assigned assets")}</div>
          <div className="page-sub" style={{ marginTop: 2 }}>{tr("Report a missing or damaged asset through an IT request.")}</div>
        </div>
      </div>
      {error && <div className="alert alert-error" style={{ margin: "0 24px 16px" }}>{error}</div>}
      {loading ? (
        <div className="empty-state">
          <i className="ti ti-loader-2 spin" />
          <h3>{tr("Loading assets…")}</h3>
        </div>
      ) : assets.length === 0 ? (
        <div style={{ padding: "4px 24px 20px" }}>
          <div style={{ fontWeight: 600, fontSize: 14 }}>{tr("No assets issued yet")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>
            {tr("Equipment issued to you (laptop, phone, access card) will be listed here.")}
          </div>
        </div>
      ) : (
        <div style={{ padding: "4px 24px 0" }}>
          {assets.map((a, idx) => {
            // Not yet issued (no issued_at) means tag_number is unset too —
            // "ASSIGNED" with a blank tag/date was misleading the employee
            // into thinking IT had already handed over equipment that
            // hasn't shipped yet.
            const pendingIssue = !a.returned_at && !a.issued_at;
            const badgeClass = a.returned_at ? "badge-neutral" : pendingIssue ? "badge-warn" : "badge-success";
            const badgeLabel = a.returned_at ? tr("RETURNED") : pendingIssue ? tr("PENDING ISSUE") : tr("ASSIGNED");
            return (
              <div
                key={a.id}
                style={{
                  display: "flex", alignItems: "center", justifyContent: "space-between",
                  padding: "12px 0", gap: 12,
                  borderBottom: idx === assets.length - 1 ? "none" : "1px solid var(--outline-v)",
                }}
              >
                <div>
                  <div style={{ fontWeight: 600, fontSize: 14 }}>{a.asset_type_display}</div>
                  <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
                    {pendingIssue
                      ? tr("Awaiting issue from IT")
                      : tr("Asset tag {tag} · Assigned {date}", { tag: a.tag_number || "—", date: formatDate(a.issued_at) || "—" })}
                  </div>
                </div>
                <span className={`badge ${badgeClass}`}>{badgeLabel}</span>
              </div>
            );
          })}
        </div>
      )}
      <div style={{ padding: "12px 24px 20px" }}>
        <button type="button" className="btn btn-ghost btn-sm" onClick={onReportIssue}>
          <i className="ti ti-alert-triangle" /> {tr("Report asset issue")}
        </button>
      </div>
    </div>
  );
}

function AssetRequestsCard({ requests, loading, error }: {
  requests: ApiHrHelpRequestLite[]; loading: boolean; error: string | null;
}) {
  return (
    <div className="card" style={{ marginBottom: 20 }}>
      <div className="card-header">
        <div className="card-title"><i className="ti ti-clipboard-list" /> {tr("Asset requests")}</div>
      </div>
      {error && <div className="alert alert-error" style={{ margin: "0 24px 16px" }}>{error}</div>}
      {loading ? (
        <div className="empty-state">
          <i className="ti ti-loader-2 spin" />
          <h3>{tr("Loading requests…")}</h3>
        </div>
      ) : requests.length === 0 ? (
        <div style={{ padding: "4px 24px 20px" }}>
          <div style={{ fontWeight: 600, fontSize: 14 }}>{tr("No asset requests")}</div>
          <div style={{ fontSize: 12.5, color: "var(--on-variant)", marginTop: 2 }}>{tr("IT & Facilities will track requests here.")}</div>
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{tr("Request")}</th>
                <th>{tr("Status")}</th>
                <th>{tr("Submitted")}</th>
              </tr>
            </thead>
            <tbody>
              {requests.map(r => (
                <tr key={r.id}>
                  <td style={{ maxWidth: 420 }}>{r.message}</td>
                  <td><span className={`badge ${STATUS_BADGE[r.status]}`}>{r.status_display}</span></td>
                  <td style={{ color: "var(--on-variant)" }}>{formatDate(r.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const QUICK_REFERENCE = [
  { label: "LEAVE",      text: "Submit dates and reason; manager checks balance and coverage." },
  { label: "ATTENDANCE", text: "Original punches are retained when a correction is approved." },
  { label: "EXPENSES",   text: "Provide date, amount, receipt reference and business purpose." },
  { label: "ASSETS",     text: "Assigned equipment is tracked; damage or loss is routed to IT." },
];

// Reuses the exact gray "var(--bg-mid)" tile pattern ProfileSummaryTab.tsx
// uses for "My record at a glance", rather than inventing a second card
// visual style for the same kind of label/value tile.
function PolicyQuickReferenceGrid() {
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><i className="ti ti-info-circle" /> {tr("Policy quick reference")}</div>
      </div>
      <p style={{ margin: "0 24px 8px", fontSize: 12, color: "var(--on-variant)" }}>
        {tr("A short summary only — the published policy document above is the authority if the two differ.")}
      </p>
      <div className="ess-pair" style={{ padding: "4px 24px 24px", gap: 14 }}>
        {QUICK_REFERENCE.map(tile => (
          <div key={tile.label} style={{ background: "var(--bg-mid)", borderRadius: "var(--radius)", padding: "12px 16px" }}>
            <div style={{ fontSize: 11, fontWeight: 700, color: "var(--on-variant)", letterSpacing: "0.04em" }}>{tr(tile.label)}</div>
            <div style={{ fontSize: 13, fontWeight: 500, color: "var(--on-bg)", marginTop: 4 }}>{tr(tile.text)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}
