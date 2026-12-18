"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import { usePermission } from "@/hooks/usePermission";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { getEffectiveBranch, isUnrestrictedUser } from "@/lib/auth";
import {
  Branch,
  Candidate,
  CandidateSource,
  CandidateStatus,
  RECRUITMENT_API,
  RecruitmentStats,
  fmtDate,
  initials,
  InterviewSchedule,
  interviewNotYetHeld,
  interviewSchedulePassed,
  MODE_LABELS,
  notYetHeldSchedule,
} from "./_data";
import { AddCandidateModal }          from "./AddCandidateModal";
import { MarkCandidateModal }         from "./MarkCandidateModal";
import { LogsModal }                  from "./LogsModal";
import { EditCandidateModal }         from "./EditCandidateModal";
import { CandidateBulkImportModal }   from "./CandidateBulkImportModal";
import { ApplicationModal }           from "./ApplicationModal";
import { SOURCE_LABELS }              from "@/lib/applicationForms";

// ─── Tiny helpers ─────────────────────────────────────────────────────────────

type EditPurpose = "edit" | "schedule" | "next_round" | "reopen";

const STATUS_META: Record<CandidateStatus, { label: string; cls: string; icon: string }> = {
  pending:              { label: "Pending",            cls: "badge-neutral", icon: "ti-clock" },
  screening:            { label: "Screening",          cls: "badge-info",    icon: "ti-eye" },
  interview_scheduled:  { label: "Interview Scheduled",cls: "badge-info",    icon: "ti-calendar" },
  interview_done:       { label: "Interview Done",     cls: "badge-warn",    icon: "ti-clipboard-check" },
  selected:             { label: "Selected",           cls: "badge-success", icon: "ti-check" },
  offer_sent:           { label: "Offer Sent",         cls: "badge-success", icon: "ti-send" },
  rejected:             { label: "Rejected",           cls: "badge-error",   icon: "ti-x" },
  converted:            { label: "Converted",          cls: "badge-neutral", icon: "ti-user-check" },
};

function StatusBadge({ status }: { status: CandidateStatus }) {
  const meta = STATUS_META[status] ?? STATUS_META.pending;
  return (
    <span className={`badge ${meta.cls}`}>
      <i className={`ti ${meta.icon}`} /> {meta.label}
    </span>
  );
}

function StatusDropdown({
  candidate,
  choices,
  onChanged,
  onMarkRequest,
  onNotYetHeld,
  onEditRequest,
  onError,
}: {
  candidate: Candidate;
  choices: { value: CandidateStatus; label: string }[];
  onChanged: (updated: Candidate) => void;
  onMarkRequest: (candidate: Candidate, targetStatus: "selected" | "rejected") => void;
  onNotYetHeld: (candidate: Candidate, targetStatus: CandidateStatus) => void;
  onEditRequest: (candidate: Candidate, purpose: EditPurpose) => void;
  onError: (message: string) => void;
}) {
  const [updating, setUpdating] = useState(false);

  if (choices.length === 0) return null;

  // Once an interview is scheduled the candidate does not go back to Pending / Screening
  // (the backend refuses it too): the interview is changed through Edit, or the candidate rejected.
  const interviewStage = candidate.status === "interview_scheduled" || candidate.status === "interview_done";
  const allowed = interviewStage
    ? choices.filter(o => o.value !== "pending" && o.value !== "screening")
    : choices;
  // Ensure current status is always visible even if not in the choices list
  const hasCurrentStatus = allowed.some(o => o.value === candidate.status);
  const options = hasCurrentStatus
    ? allowed
    : [{ value: candidate.status, label: STATUS_META[candidate.status]?.label ?? candidate.status }, ...allowed];

  async function handleChange(newStatus: CandidateStatus) {
    if (newStatus === candidate.status) return;
    // Another interview after Interview Done is a new round, and taking a rejected candidate back
    // into the pipeline is a reapplication — both keep the earlier rounds in Interview History.
    if (candidate.status === "interview_done" && newStatus === "interview_scheduled") {
      onEditRequest(candidate, "next_round");
      return;
    }
    // Scheduling an interview needs its details: the interview form opens, and saving it sets
    // Interview Scheduled and sends the invitation. The status is unchanged until then.
    if ((candidate.status === "pending" || candidate.status === "screening") && newStatus === "interview_scheduled") {
      onEditRequest(candidate, "schedule");
      return;
    }
    if (candidate.status === "rejected"
        && (newStatus === "pending" || newStatus === "screening" || newStatus === "interview_scheduled")) {
      onEditRequest(candidate, "reopen");
      return;
    }
    // Interview Done / Selected need an interview that has taken place — the select stays on
    // the saved status while the popup offers to correct the schedule.
    if ((newStatus === "interview_done" || newStatus === "selected")
        && interviewNotYetHeld(candidate.interview_date, candidate.interview_time)) {
      onNotYetHeld(candidate, newStatus);
      return;
    }
    // selected / rejected go through the modal (email template + preview)
    if (newStatus === "selected" || newStatus === "rejected") {
      onMarkRequest(candidate, newStatus);
      return;
    }
    setUpdating(true);
    try {
      const res = await RECRUITMENT_API.setStatus(candidate.id, { status: newStatus });
      onChanged(res.data?.data ?? { ...candidate, status: newStatus });
    } catch (err: unknown) {
      const schedule = notYetHeldSchedule(err);
      if (schedule) {
        onNotYetHeld({ ...candidate, ...schedule }, newStatus);
        return;
      }
      if ((err as { response?: { data?: { data?: { code?: string } } } })?.response?.data?.data?.code
          === "interview_details_required") {
        onEditRequest(candidate, "schedule");
        return;
      }
      onError((err as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? "The status could not be changed. Please try again.");
    } finally {
      setUpdating(false);
    }
  }

  return (
    <select
      className="field-input field-select"
      style={{ fontSize: ".78rem", padding: "4px 28px 4px 8px", minWidth: 140, opacity: updating ? 0.6 : 1 }}
      value={candidate.status}
      disabled={updating}
      onChange={e => handleChange(e.target.value as CandidateStatus)}
      suppressHydrationWarning
    >
      {options.map(o => (
        <option key={o.value} value={o.value}>{o.label}</option>
      ))}
    </select>
  );
}

function Avatar({ name, size = 32 }: { name: string; size?: number }) {
  return (
    <div className="user-avatar" style={{ width: size, height: size, fontSize: size * 0.38, flexShrink: 0 }}>
      {initials(name)}
    </div>
  );
}

// ─── Main Page ────────────────────────────────────────────────────────────────

export default function InterviewListPage() {
  const { showToast }  = useToast();
  const { confirm, dialog: confirmDialog } = useConfirmDialog();
  const canCreate      = usePermission("recruitment.create");
  const canEditRec     = usePermission("recruitment.edit");
  const user            = useCurrentUser();
  const unrestricted    = isUnrestrictedUser(user);
  const effectiveBranch = getEffectiveBranch(user);
  const [candidates,    setCandidates]    = useState<Candidate[]>([]);
  const [stats,         setStats]         = useState<RecruitmentStats | null>(null);
  const [loading,       setLoading]       = useState(true);
  const [error,         setError]         = useState("");

  const [search,        setSearch]        = useState("");
  const [statusFilter,  setStatusFilter]  = useState<"" | CandidateStatus>("");
  const [branchFilter,  setBranchFilter]  = useState<number | "">("");
  const [branches,      setBranches]      = useState<Branch[]>([]);
  // "all" = no filter; "" = candidates whose source was not recorded (older records).
  const [sourceFilter,  setSourceFilter]  = useState<"all" | CandidateSource>("all");
  const [applicationFor, setApplicationFor] = useState<Candidate | null>(null);

  const [statusChoices, setStatusChoices] = useState<{ value: CandidateStatus; label: string }[]>([]);
  const [page,          setPage]          = useState(1);
  const [totalPages,    setTotalPages]    = useState(1);
  const [totalCount,    setTotalCount]    = useState(0);

  const [showAdd,       setShowAdd]       = useState(false);
  const [showBulkImport, setShowBulkImport] = useState(false);
  const [markData,      setMarkData]      = useState<{ candidate: Candidate; targetStatus: "selected" | "rejected" } | null>(null);
  const [logsFor,       setLogsFor]       = useState<Candidate | null>(null);
  const [sendingPortal, setSendingPortal] = useState<number | null>(null);
  const [portalMsg,     setPortalMsg]     = useState<string | null>(null);
  const [portalErr,     setPortalErr]     = useState<string | null>(null);
  const [editTarget,    setEditTarget]    = useState<Candidate | null>(null);
  const [editPurpose,   setEditPurpose]   = useState<EditPurpose>("edit");

  function openEdit(c: Candidate, purpose: EditPurpose = "edit") {
    setEditPurpose(purpose);
    setEditTarget(c);
  }

  // Duplicate email on Add: show that candidate (list filtered to it, with its history).
  async function openExistingCandidate(id: number) {
    setShowAdd(false);
    try {
      const res = await RECRUITMENT_API.detail(id);
      const existing = res.data.data;
      setSearch(existing.email);
      fetchAll(existing.email, statusFilter, branchFilter, 1);
      setLogsFor(existing);
    } catch {
      showToast("The existing candidate could not be opened.", "error");
    }
  }

  const searchRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const initialFetchDone = useRef(false);

  const [branchesLoaded, setBranchesLoaded] = useState(false);

  // Fetch active branches once on mount
  useEffect(() => {
    clientApi
      .get<{ data: { results: Branch[] } }>(API.branches.list, {
        params: { status: "active", page_size: 100 },
      })
      .then(r => setBranches(r.data?.data?.results ?? []))
      .catch(() => {})
      .finally(() => setBranchesLoaded(true));
  }, []);

  // Branch-restricted users (everyone except system_admin) only ever see
  // their own branch — the id that matches their branch name in the list.
  const myBranch = branches.find(b => b.branch_name === effectiveBranch);

  const fetchAll = useCallback(async (
    q?: string,
    s?: string,
    b?: number | "",
    p?: number,
    src?: "all" | CandidateSource,
  ) => {
    const source = src ?? sourceFilter;
    setLoading(true);
    setError("");
    try {
      const cRes = await RECRUITMENT_API.list({
        search: q || undefined,
        status: s || undefined,
        branch: b || undefined,
        page:   p ?? 1,
        source: source === "all" ? undefined : source,
      });
      const raw = cRes.data?.data;
      setCandidates(Array.isArray(raw?.results) ? raw.results : []);
      setTotalPages(raw?.total_pages ?? 1);
      setTotalCount(raw?.count ?? 0);
      setPage(raw?.page ?? 1);
      if (raw?.status_choices?.length) setStatusChoices(raw.status_choices);
    } catch {
      setError("Failed to load candidates.");
      setCandidates([]);
    } finally {
      setLoading(false);
    }
    try {
      const sRes = await RECRUITMENT_API.stats();
      setStats(sRes.data?.data ?? null);
    } catch {
      // stats are cosmetic — ignore failure
    }
  }, [sourceFilter]);

  // Wait for the user (and, if branch-restricted, the branch list) to resolve
  // before the very first fetch — otherwise it would briefly go out unscoped.
  // If a restricted user's branch name has no matching Branch record, fail
  // closed (fetch nothing) rather than falling back to "All Branches".
  useEffect(() => {
    if (initialFetchDone.current || !user || !branchesLoaded) return;
    initialFetchDone.current = true;
    const initialBranch = unrestricted ? "" : (myBranch ? myBranch.id : -1);
    if (!unrestricted) setBranchFilter(initialBranch);
    fetchAll(search, statusFilter, initialBranch, 1);
  }, [user, branchesLoaded, unrestricted, myBranch, fetchAll, search, statusFilter]);

  function handleSearch(val: string) {
    setSearch(val);
    if (searchRef.current) clearTimeout(searchRef.current);
    searchRef.current = setTimeout(() => fetchAll(val, statusFilter, branchFilter, 1), 350);
  }

  function handleStatusFilter(val: "" | CandidateStatus) {
    setStatusFilter(val);
    fetchAll(search, val, branchFilter, 1);
  }

  function handleSourceFilter(val: "all" | CandidateSource) {
    setSourceFilter(val);
    fetchAll(search, statusFilter, branchFilter, 1, val);
  }

  function handleBranchFilter(val: number | "") {
    setBranchFilter(val);
    fetchAll(search, statusFilter, val, 1);
  }

  function handlePageChange(newPage: number) {
    fetchAll(search, statusFilter, branchFilter, newPage);
  }

  function onCandidateAdded(_c: Candidate) {
    setShowAdd(false);
    fetchAll(search, statusFilter, branchFilter, 1);
  }

  function onStatusChanged(updated: Candidate) {
    setCandidates(prev => prev.map(c => c.id === updated.id ? updated : c));
    setMarkData(null);
    fetchAll(search, statusFilter, branchFilter, page);
  }

  async function handleSendPortalLogin(candidateId: number) {
    setSendingPortal(candidateId);
    setPortalMsg(null);
    setPortalErr(null);
    try {
      const res = await RECRUITMENT_API.sendPortalLogin(candidateId);
      setPortalMsg(res.data?.message ?? "Portal login sent.");
      fetchAll(search, statusFilter, branchFilter);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })
        ?.response?.data?.message ?? "Failed to send portal login.";
      setPortalErr(msg);
    } finally {
      setSendingPortal(null);
    }
  }

  // Interview Done / Selected refused because the interview is not recorded or still ahead.
  // Cancel leaves the status as it is; the other button opens the existing edit modal.
  function promptInterviewNotHeld(c: Candidate, target: CandidateStatus) {
    const label = STATUS_META[target]?.label ?? target;
    confirm({
      title: "Interview not yet completed",
      confirmLabel: "Edit Interview Details",
      message: c.interview_date
        ? <>The interview with <b>{c.name}</b> is scheduled for{" "}
            <b>{fmtDate(c.interview_date)}{c.interview_time ? `, ${c.interview_time.slice(0, 5)}` : ""} (IST)</b>.
            It can be marked <b>{label}</b> once it has taken place. If it was held earlier,
            update the interview date and time first.</>
        : <>No interview date is recorded for <b>{c.name}</b>. Add the interview details
            before marking the candidate <b>{label}</b>.</>,
      action: () => openEdit(c),
    });
  }

  function confirmResend(c: Candidate) {
    confirm({
      title: "Resend Login",
      confirmLabel: "Resend Login",
      message: <>Send <b>{c.name}</b> a new temporary password? Their current password stops working once the
        email is sent. Onboarding details they have already filled in are kept.</>,
      action: () => handleResendPortalLogin(c.id),
    });
  }

  async function handleResendPortalLogin(candidateId: number) {
    setSendingPortal(candidateId);
    setPortalMsg(null);
    setPortalErr(null);
    try {
      const res = await RECRUITMENT_API.resendPortalLogin(candidateId);
      setPortalMsg(res.data?.message ?? "Portal login resent.");
      fetchAll(search, statusFilter, branchFilter);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })
        ?.response?.data?.message ?? "Failed to resend portal login.";
      setPortalErr(msg);
    } finally {
      setSendingPortal(null);
    }
  }

  const activeBranch = branches.find(b => b.id === branchFilter);

  const statCards = [
    { label: "Total",    value: stats?.total    ?? "—", icon: "ti-users",      iconCls: "si-primary" },
    { label: "Pending",  value: stats?.pending  ?? "—", icon: "ti-clock",      iconCls: "si-warn" },
    { label: "Selected", value: stats?.selected ?? "—", icon: "ti-user-check", iconCls: "si-success" },
    { label: "Rejected", value: stats?.rejected ?? "—", icon: "ti-user-x",     iconCls: "si-error" },
  ];

  return (
    <>
      {confirmDialog}
      {/* Header */}
      <div className="page-header">
        <div>
          <div className="page-title">Interview List</div>
          <div className="page-sub">
            {activeBranch
              ? <>Showing candidates for <strong>{activeBranch.branch_name}</strong></>
              : "Manage all interview candidates and their status"}
          </div>
        </div>
        <div className="page-actions" style={{ gap: 10 }}>
          {/* Search */}
          <div className="search-bar">
            <i className="ti ti-search" />
            <input
              placeholder="Search candidates…"
              value={search}
              onChange={e => handleSearch(e.target.value)}
              suppressHydrationWarning
            />
          </div>

          {/* Branch filter dropdown — locked to their own branch for branch-restricted users */}
          <div style={{ position: "relative", display: "flex", alignItems: "center", gap: 6 }}>
            {unrestricted ? (
              <>
                <select
                  className="field-input field-select"
                  style={{ minWidth: 180, paddingLeft: 32 }}
                  value={branchFilter}
                  onChange={e => handleBranchFilter(e.target.value ? Number(e.target.value) : "")}
                  suppressHydrationWarning
                >
                  <option value="">All Branches</option>
                  {branches.map(b => (
                    <option key={b.id} value={b.id}>
                      {b.branch_name} ({b.branch_code})
                    </option>
                  ))}
                </select>
                <i
                  className="ti ti-building"
                  style={{
                    position: "absolute", left: 10, top: "50%",
                    transform: "translateY(-50%)", color: "var(--on-variant)",
                    pointerEvents: "none",
                  }}
                />
              </>
            ) : (
              <select
                className="field-input field-select"
                style={{ minWidth: 180, paddingLeft: 32, background: "var(--bg-low)", cursor: "not-allowed" }}
                value={effectiveBranch}
                disabled
                title="Scoped to your branch"
                suppressHydrationWarning
              >
                <option value={effectiveBranch}>{effectiveBranch || "—"}</option>
              </select>
            )}
            {!unrestricted && <i className="ti ti-lock" style={{ color: "var(--on-variant)", fontSize: 14 }} />}
          </div>

          <Link className="btn btn-ghost" href="/dashboard/interview-list/applications">
            <i className="ti ti-link" /> Application Links
          </Link>

          {canCreate && (
            <>
              <button className="btn btn-ghost" onClick={() => setShowBulkImport(true)} suppressHydrationWarning>
                <i className="ti ti-file-upload" /> Bulk Import
              </button>
              <button className="btn btn-filled" onClick={() => setShowAdd(true)}>
                <i className="ti ti-plus" /> Add Candidate
              </button>
            </>
          )}
        </div>
      </div>

      {/* Stats */}
      <div className="stats-grid">
        {statCards.map(s => (
          <div key={s.label} className="stat-card">
            <div className={`stat-icon ${s.iconCls}`}><i className={`ti ${s.icon}`} /></div>
            <div className="stat-label">{s.label}</div>
            <div className="stat-value">{s.value}</div>
          </div>
        ))}
      </div>

      {/* Portal login feedback */}
      {portalMsg && (
        <div className="alert alert-success" style={{ marginBottom: 16 }}>
          <i className="ti ti-circle-check" /><div>{portalMsg}</div>
          <button style={{ marginLeft: "auto", background: "none", border: "none", cursor: "pointer" }} onClick={() => setPortalMsg(null)}>✕</button>
        </div>
      )}
      {portalErr && (
        <div className="alert alert-error" style={{ marginBottom: 16 }}>
          <i className="ti ti-alert-circle" /><div>{portalErr}</div>
          <button style={{ marginLeft: "auto", background: "none", border: "none", cursor: "pointer" }} onClick={() => setPortalErr(null)}>✕</button>
        </div>
      )}

      {/* Info banner */}
      <div className="alert alert-info" style={{ marginBottom: 16 }}>
        <i className="ti ti-info-circle" />
        <div>Move candidates through the pipeline stages. Send portal login to selected candidates so they can fill their onboarding wizard.</div>
      </div>

      {/* Table */}
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <i className="ti ti-users" />
            {activeBranch ? `${activeBranch.branch_name} Candidates` : "All Candidates"} ({totalCount})
          </span>
          <select
            className="field-input field-select"
            style={{ width: 180 }}
            value={statusFilter}
            onChange={e => handleStatusFilter(e.target.value as "" | CandidateStatus)}
            suppressHydrationWarning
          >
            <option value="">All Status</option>
            {statusChoices.map(s => (
              <option key={s.value} value={s.value}>{s.label}</option>
            ))}
          </select>
          <select
            className="field-input field-select"
            style={{ width: 180 }}
            aria-label="Filter by source"
            value={sourceFilter}
            onChange={e => handleSourceFilter(e.target.value as "all" | CandidateSource)}
            suppressHydrationWarning
          >
            <option value="all">All Sources</option>
            {(Object.keys(SOURCE_LABELS) as CandidateSource[]).filter(k => k !== "").map(k => (
              <option key={k} value={k}>{SOURCE_LABELS[k]}</option>
            ))}
            <option value="">{SOURCE_LABELS[""]}</option>
          </select>
        </div>

        {error && (
          <div className="alert alert-error" style={{ margin: "0 20px 16px" }}>
            <i className="ti ti-alert-circle" /><div>{error}</div>
          </div>
        )}

        <div className="table-wrap">
          {loading ? (
            <div className="text-center py-10"><i className="ti ti-loader-2 spin text-3xl" /></div>
          ) : !Array.isArray(candidates) || candidates.length === 0 ? (
            <div className="empty-state">
              <i className="ti ti-users" />
              <h3>{activeBranch ? `No candidates in ${activeBranch.branch_name}` : "No candidates found"}</h3>
              <p>{activeBranch ? "Add a candidate to this branch to get started." : "Add a candidate or adjust your filters."}</p>
            </div>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Candidate</th><th>Position</th><th>Branch</th>
                  <th>Interview Date</th><th>Mode</th><th>Status</th><th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {candidates.map(c => (
                  <tr key={c.id}>
                    <td>
                      <div className="flex items-center gap-3">
                        <Avatar name={c.name} size={32} />
                        <div>
                          <strong>{c.name}</strong>
                          <div className="text-xs text-[var(--on-variant)]">{c.email}</div>
                          {c.referral_by !== null && (
                            <div style={{ fontSize: 11, color: "#7c3aed", display: "flex", alignItems: "center", gap: 3, marginTop: 2 }}>
                              <i className="ti ti-user-plus" style={{ fontSize: 10 }} />
                              Referred by {c.referral_by_name || "Employee"}
                            </div>
                          )}
                          {c.source === "public_link" && (
                            <div style={{ fontSize: 11, color: "var(--primary)", display: "flex", alignItems: "center", gap: 3, marginTop: 2 }}>
                              <i className="ti ti-link" style={{ fontSize: 10 }} />
                              Applied via link
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    <td>{c.position_applied}</td>
                    <td>
                      {c.branch_name
                        ? <span className="badge badge-neutral" style={{ fontSize: 11 }}>{c.branch_name}</span>
                        : <span className="text-xs text-[var(--on-variant)]">—</span>}
                    </td>
                    <td>{fmtDate(c.interview_date)}</td>
                    <td><span className="text-xs">{MODE_LABELS[c.interview_mode]}</span></td>
                    <td><StatusBadge status={c.status} /></td>
                    <td>
                      <div className="flex items-center gap-2">
                        <button className="btn btn-ghost btn-sm" onClick={() => setLogsFor(c)}>
                          <i className="ti ti-history" /> Logs
                        </button>

                        {c.source === "public_link" && (
                          <button className="btn btn-ghost btn-sm" onClick={() => setApplicationFor(c)}>
                            <i className="ti ti-file-text" /> Application
                          </button>
                        )}

                        {/* Edit — update interview details; not applicable once converted to an employee */}
                        {canEditRec && c.status !== "converted" && (
                          <button className="btn btn-ghost btn-sm" onClick={() => openEdit(c)} suppressHydrationWarning
                            style={c.referral_by !== null && (!c.branch || !c.interview_date) ? { color: "var(--warn)" } : undefined}>
                            <i className="ti ti-pencil" />
                            {c.referral_by !== null && (!c.branch || !c.interview_date) ? " Set Details" : " Edit"}
                          </button>
                        )}

                        {/* Status dropdown — only for pre-selection pipeline */}
                        {canEditRec && c.status !== "converted" && c.status !== "selected" && c.status !== "offer_sent" && (
                          <StatusDropdown
                            candidate={c}
                            choices={statusChoices}
                            onChanged={onStatusChanged}
                            onMarkRequest={(cand, status) => setMarkData({ candidate: cand, targetStatus: status })}
                            onNotYetHeld={promptInterviewNotHeld}
                            onEditRequest={openEdit}
                            onError={msg => showToast(msg, "error")}
                          />
                        )}

                        {/* Interview Done: next round on the same candidate */}
                        {canEditRec && c.status === "interview_done" && (
                          <button className="btn btn-ghost btn-sm" onClick={() => openEdit(c, "next_round")} suppressHydrationWarning>
                            <i className="ti ti-calendar-plus" /> Next Interview
                          </button>
                        )}

                        {/* Rejected: reapplication on the same record (not once a portal login exists) */}
                        {canEditRec && c.status === "rejected" && !c.portal_user && !c.portal_credentials_sent && (
                          <button className="btn btn-ghost btn-sm" onClick={() => openEdit(c, "reopen")} suppressHydrationWarning>
                            <i className="ti ti-refresh" /> Reopen
                          </button>
                        )}

                        {/* Selected: send onboarding portal login */}
                        {canEditRec && c.status === "selected" && (
                          <button
                            className="btn btn-filled btn-sm"
                            style={{ fontSize: ".78rem" }}
                            onClick={() => handleSendPortalLogin(c.id)}
                            disabled={sendingPortal === c.id}
                            suppressHydrationWarning
                          >
                            {sendingPortal === c.id
                              ? <><i className="ti ti-loader-2 animate-spin" /> Sending…</>
                              : <><i className="ti ti-send" /> Send Login</>
                            }
                          </button>
                        )}

                        {/* Offer sent: portal credentials already sent — Resend issues new ones */}
                        {c.status === "offer_sent" && (
                          <span className="badge badge-success" style={{ fontSize: ".75rem" }}>
                            <i className="ti ti-mail-check" /> Login Sent
                          </span>
                        )}
                        {canEditRec && c.status === "offer_sent" && (
                          <button
                            className="btn btn-ghost btn-sm"
                            style={{ fontSize: ".78rem" }}
                            onClick={() => confirmResend(c)}
                            disabled={sendingPortal === c.id}
                            suppressHydrationWarning
                          >
                            {sendingPortal === c.id
                              ? <><i className="ti ti-loader-2 animate-spin" /> Sending…</>
                              : <><i className="ti ti-refresh" /> Resend Login</>
                            }
                          </button>
                        )}

                        {/* Converted to employee */}
                        {c.status === "converted" && (
                          <span className="badge badge-neutral" style={{ fontSize: ".75rem" }}>
                            <i className="ti ti-user-check" /> Employee
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>

        {/* Pagination */}
        {totalPages > 1 && (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "14px 20px", borderTop: "1px solid var(--outline-v)" }}>
            <span style={{ fontSize: 13, color: "var(--on-variant)" }}>
              Page {page} of {totalPages} · {totalCount} total
            </span>
            <div style={{ display: "flex", gap: 6 }}>
              <button
                className="btn btn-ghost btn-sm"
                onClick={() => handlePageChange(page - 1)}
                disabled={page <= 1 || loading}
                suppressHydrationWarning
              >
                <i className="ti ti-chevron-left" /> Prev
              </button>
              {(() => {
                const delta = 1;
                const left  = Math.max(2, page - delta);
                const right = Math.min(totalPages - 1, page + delta);
                const items: (number | "ellipsis")[] = [1];
                if (left > 2) items.push("ellipsis");
                for (let p = left; p <= right; p++) items.push(p);
                if (right < totalPages - 1) items.push("ellipsis");
                if (totalPages > 1) items.push(totalPages);
                return items.map((p, idx) =>
                  p === "ellipsis" ? (
                    <span key={`e${idx}`} style={{ padding: "0 6px", color: "var(--on-variant)" }}>…</span>
                  ) : (
                    <button
                      key={p}
                      className={`btn btn-sm ${p === page ? "btn-filled" : "btn-ghost"}`}
                      onClick={() => handlePageChange(p)}
                      disabled={loading}
                      suppressHydrationWarning
                      style={{ minWidth: 34 }}
                    >
                      {p}
                    </button>
                  )
                );
              })()}
              <button
                className="btn btn-ghost btn-sm"
                onClick={() => handlePageChange(page + 1)}
                disabled={page >= totalPages || loading}
                suppressHydrationWarning
              >
                Next <i className="ti ti-chevron-right" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Modals */}
      {showAdd && <AddCandidateModal onClose={() => setShowAdd(false)} onSaved={onCandidateAdded}
        onOpenExisting={openExistingCandidate} />}
      {showBulkImport && (
        <CandidateBulkImportModal
          onClose={() => setShowBulkImport(false)}
          onSuccess={() => fetchAll(search, statusFilter, branchFilter, 1)}
        />
      )}
      {markData && (
        <MarkCandidateModal
          candidate={markData.candidate}
          targetStatus={markData.targetStatus}
          onClose={() => setMarkData(null)}
          onConfirmed={onStatusChanged}
          onNotYetHeld={(schedule: InterviewSchedule) => {
            const target = markData.targetStatus;
            const cand = { ...markData.candidate, ...schedule };
            setMarkData(null);
            promptInterviewNotHeld(cand, target);
          }}
        />
      )}
      {applicationFor && <ApplicationModal candidate={applicationFor} onClose={() => setApplicationFor(null)} />}
      {logsFor && <LogsModal candidate={logsFor} canEdit={canEditRec} onClose={() => setLogsFor(null)} />}
      {editTarget && (
        <EditCandidateModal
          candidate={editTarget}
          branches={branches}
          purpose={editPurpose}
          onClose={() => setEditTarget(null)}
          onSaved={updated => {
            const hadDate = !!editTarget.interview_date && editPurpose === "edit";
            const nowHasDate = !!updated.interview_date;
            setCandidates(prev => prev.map(c => c.id === updated.id ? updated : c));
            setEditTarget(null);
            if (editPurpose === "reopen") {
              showToast("Application reopened. Schedule the new interview with Edit.", "success");
              fetchAll(search, statusFilter, branchFilter, page);
              return;
            }
            if (editPurpose === "next_round" || editPurpose === "schedule") fetchAll(search, statusFilter, branchFilter, page);
            // No invitation goes out for a schedule that has already passed.
            if (!hadDate && nowHasDate && !interviewSchedulePassed(updated.interview_date, updated.interview_time)) {
              showToast("Interview details saved. Invitation email sent to candidate.", "success");
            } else {
              showToast("Interview details updated.", "success");
            }
          }}
        />
      )}
    </>
  );
}
