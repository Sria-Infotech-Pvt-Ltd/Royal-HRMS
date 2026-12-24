"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import type {
  GlobalApprovalRule, ApprovalWorkflowType, ApprovalRuleOptions, ApprovalRuleApprover,
} from "@/types/approvalMatrix";
import Modal from "@/components/Modal";
import EscalationSettingsCard from "./_components/EscalationSettingsCard";
import PayrollApprovalSettings from "./_components/PayrollApprovalSettings";
import { usePermission } from "@/hooks/usePermission";
import { approverQuery, canReset, rulesUrl, ruleSaveBody, sourceLabel } from "./approvalRuleScope";

interface RoleOption {
  id:           number;
  name:         string;
  display_name: string;
  is_active:    boolean;
}

interface RolesPage {
  results: RoleOption[];
  count:   number;
}

const WORKFLOW_ICONS: Record<string, string> = {
  leave:                 "ti-beach",
  expense:               "ti-wallet",
  attendance_correction: "ti-clock-edit",
  timesheet:             "ti-calendar-time",
};

interface EditState {
  workflow_type:    ApprovalWorkflowType;
  workflow_label:   string;
  l1_approver_role: number | null;
  l2_approver_role: number | null;
  l1_approver_user: string | null;
  l2_approver_user: string | null;
}

/** Employees holding the selected role (for a branch: that branch's and those with no branch). */
function ApproverSelect({ level, roleId, branch, value, onChange }: {
  level: 1 | 2; roleId: number | null; branch: number | null;
  value: string | null; onChange: (v: string | null) => void;
}) {
  const query = approverQuery(roleId, branch);
  const { data, loading } = useFetch<ApprovalRuleApprover[]>(
    query ? `${API.settings.approvalRuleApprovers}?${query}` : null,
  );
  const people = data ?? [];
  if (!roleId) return null;
  const missing = value && !loading && !people.some(p => p.id === value);
  return (
    <div className="field-group mb-16">
      <label className="field-label">
        L{level} Approver Employee{" "}
        <span style={{ color: "var(--on-variant)", fontWeight: 400 }}>(optional)</span>
      </label>
      <select
        className="field-input field-select"
        value={value ?? ""}
        onChange={e => onChange(e.target.value || null)}
        disabled={loading}
      >
        <option value="">{loading ? "Loading employees…" : "Any employee with this role (role-based)"}</option>
        {missing && <option value={value!}>Previously selected (no longer eligible)</option>}
        {people.map(p => (
          <option key={p.id} value={p.id}>
            {p.name}{p.employee_id ? ` · ${p.employee_id}` : ""}{p.branch ? "" : " · all branches"}
          </option>
        ))}
      </select>
      {!loading && people.length === 0 && (
        <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>
          No active employee holds this role here — the role-based routing applies.
        </div>
      )}
    </div>
  );
}

function ApproverCell({ label, person, empty }: { label: string; person?: string; empty: string }) {
  if (!label) return <span style={{ opacity: 0.5, color: "var(--on-variant)" }}>{empty}</span>;
  return (
    <div>
      <div>{label}</div>
      {person && <div style={{ fontSize: 12, color: "var(--on-variant)" }}><i className="ti ti-user" /> {person}</div>}
    </div>
  );
}

export default function ApprovalRulesPage() {
  const router = useRouter();
  const isAdmin = usePermission("settings.edit");

  const { data: options } = useFetch<ApprovalRuleOptions>(API.settings.approvalRuleOptions);
  const [branch, setBranch] = useState<number | null>(null);
  // A Branch Admin opens on their own branch (the company default is read-only for them).
  useEffect(() => {
    if (options && !options.manages_default && options.branches.length > 0) setBranch(options.branches[0].id);
  }, [options]);

  const { data, loading, error, refetch } = useFetch<GlobalApprovalRule[]>(rulesUrl(API.settings.approvalRules, branch));
  const { data: rolesPage, loading: loadingRoles } = useFetch<RolesPage>(`${API.roles.list}?is_active=true&page_size=100`);

  const [editing,  setEditing]  = useState<EditState | null>(null);
  const [saving,   setSaving]   = useState(false);
  const [apiError, setApiError] = useState("");
  const [notice,   setNotice]   = useState("");

  const rules = data ?? [];
  const roles: RoleOption[] = rolesPage?.results ?? [];
  const branchName = options?.branches.find(b => b.id === branch)?.name;

  function openEdit(rule: GlobalApprovalRule) {
    setEditing({
      workflow_type:    rule.workflow_type,
      workflow_label:   rule.workflow_label,
      l1_approver_role: rule.l1_approver_role,
      l2_approver_role: rule.l2_approver_role,
      // A branch starting from the company default starts with its roles, not its people.
      l1_approver_user: rule.inherited ? null : rule.l1_approver_user ?? null,
      l2_approver_user: rule.inherited ? null : rule.l2_approver_user ?? null,
    });
    setApiError("");
  }

  async function handleSave() {
    if (!editing) return;
    setSaving(true);
    setApiError("");
    try {
      await clientApi.patch(API.settings.approvalRules, ruleSaveBody(editing, branch));
      refetch();
      setEditing(null);
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
      setApiError(msg || "Failed to save rule.");
    } finally {
      setSaving(false);
    }
  }

  async function handleReset(rule: GlobalApprovalRule) {
    const question = branch === null
      ? `Remove the company ${rule.workflow_label} rule? The reporting manager approves again where no branch rule is set.`
      : `Use the company default for ${rule.workflow_label} in ${branchName ?? "this branch"}?`;
    if (!window.confirm(question)) return;
    try {
      await clientApi.delete(`${API.settings.approvalRules}?workflow_type=${rule.workflow_type}${branch === null ? "" : `&branch=${branch}`}`);
      setNotice(branch === null ? `${rule.workflow_label}: the reporting manager approves again.`
                                : `${rule.workflow_label}: the company default applies again.`);
      refetch();
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
      setNotice(msg || "Failed to reset the rule.");
    }
  }

  const setRole = (level: 1 | 2, value: number | null) =>
    // A new role clears the employee chosen for the old one.
    setEditing(prev => prev ? { ...prev, [`l${level}_approver_role`]: value, [`l${level}_approver_user`]: null } : prev);
  const setUser = (level: 1 | 2, value: string | null) =>
    setEditing(prev => prev ? { ...prev, [`l${level}_approver_user`]: value } : prev);

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">Approval Rules</div>
          <div className="page-sub">
            Configure which role — and optionally which employee — approves each workflow, for the whole company or per
            branch. Per-employee overrides on the employee profile still take priority.
          </div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.push("/dashboard/settings")}>
            <i className="ti ti-arrow-left" /> Back
          </button>
        </div>
      </div>

      {options && (
        <div className="field-group mb-16" style={{ maxWidth: 360 }}>
          <label className="field-label">Branch</label>
          <select
            className="field-input field-select"
            value={branch ?? ""}
            onChange={e => { setBranch(e.target.value ? Number(e.target.value) : null); setNotice(""); }}
          >
            <option value="">
              Company default (all branches){options.manages_default ? "" : " — view only"}
            </option>
            {options.branches.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>
            {branch === null
              ? "Applies to every branch that has no rule of its own."
              : `Rules saved here apply only to employees of ${branchName ?? "this branch"}; other workflows use the company default.`}
          </div>
        </div>
      )}

      {notice && <div className="alert alert-info mb-16"><i className="ti ti-info-circle" /> {notice}</div>}

      {loading && (
        <div className="flex items-center gap-2 py-12 text-[13px] text-[var(--on-variant)]">
          <i className="ti ti-loader-2 animate-spin text-[20px]" style={{ color: "var(--primary)" }} />
          Loading rules…
        </div>
      )}

      {error && (
        <div className="alert alert-error">
          <i className="ti ti-alert-circle" /> {error}
        </div>
      )}

      {!loading && !error && (
        <div className="settings-card">
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: "2px solid var(--outline-v)" }}>
                  <th style={{ textAlign: "left", padding: "10px 14px", color: "var(--on-variant)", fontWeight: 600, width: "25%" }}>Workflow</th>
                  <th style={{ textAlign: "left", padding: "10px 14px", color: "var(--on-variant)", fontWeight: 600 }}>L1 Approver</th>
                  <th style={{ textAlign: "left", padding: "10px 14px", color: "var(--on-variant)", fontWeight: 600 }}>L2 Approver</th>
                  {branch !== null && <th style={{ textAlign: "left", padding: "10px 14px", color: "var(--on-variant)", fontWeight: 600 }}>Source</th>}
                  <th style={{ width: 160 }} />
                </tr>
              </thead>
              <tbody>
                {rules.map(rule => (
                  <tr key={rule.workflow_type} style={{ borderBottom: "1px solid var(--outline-v)" }}>
                    <td style={{ padding: "14px" }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        <div style={{
                          width: 32, height: 32, borderRadius: 8,
                          background: "var(--primary-c, rgba(30,78,140,0.10))",
                          display: "flex", alignItems: "center", justifyContent: "center",
                          flexShrink: 0,
                        }}>
                          <i className={`ti ${WORKFLOW_ICONS[rule.workflow_type] ?? "ti-check"}`} style={{ color: "var(--primary)", fontSize: 15 }} />
                        </div>
                        <div>
                          <span style={{ fontWeight: 500, color: "var(--on-bg)" }}>{rule.workflow_label}</span>
                          {rule.workflow_type === "expense" && (
                            <div style={{ fontSize: 11, color: "var(--on-variant)" }}>
                              Expense approvals currently use the Expenses approve permission.
                            </div>
                          )}
                        </div>
                      </div>
                    </td>
                    {rule.configured === false ? (
                      <td colSpan={2} style={{ padding: "14px", color: "var(--on-variant)" }}>
                        Not configured — the employee&apos;s reporting manager approves (single level).
                      </td>
                    ) : (
                      <>
                        <td style={{ padding: "14px", color: "var(--on-bg)" }}>
                          <ApproverCell label={rule.l1_approver_label} person={rule.l1_approver_user_name} empty="Not set" />
                        </td>
                        <td style={{ padding: "14px", color: rule.l2_approver_role ? "var(--on-bg)" : "var(--on-variant)" }}>
                          <ApproverCell label={rule.l2_approver_label} person={rule.l2_approver_user_name} empty="Single level" />
                        </td>
                      </>
                    )}
                    {branch !== null && (
                      <td style={{ padding: "14px" }}>
                        <span className={`badge ${rule.inherited ? "badge-neutral" : "badge-info"}`}>{sourceLabel(rule)}</span>
                      </td>
                    )}
                    <td style={{ padding: "14px", textAlign: "right", whiteSpace: "nowrap" }}>
                      {rule.can_edit !== false && (
                        <>
                          {canReset(rule, branch) && (
                            <button className="btn btn-ghost" style={{ padding: "4px 10px", fontSize: 12, marginRight: 6 }}
                                    onClick={() => handleReset(rule)}>
                              <i className="ti ti-arrow-back-up" /> {branch === null ? "Use reporting manager" : "Use default"}
                            </button>
                          )}
                          <button
                            className="btn btn-ghost"
                            style={{ padding: "4px 12px", fontSize: 12 }}
                            onClick={() => openEdit(rule)}
                          >
                            <i className="ti ti-edit" /> {branch !== null && rule.inherited ? "Set for branch" : "Edit"}
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Administrators only (settings.edit) — the APIs refuse everyone else. */}
      {isAdmin && <PayrollApprovalSettings />}

      <EscalationSettingsCard />

      {editing && (
        <Modal
          title={`Edit Rule — ${editing.workflow_label}${branchName ? ` (${branchName})` : " (company default)"}`}
          onClose={() => setEditing(null)}
          maxWidth={480}
          footer={
            <>
              <button className="btn btn-ghost" onClick={() => setEditing(null)}>Cancel</button>
              <button
                className="btn btn-primary"
                onClick={handleSave}
                disabled={saving || !editing.l1_approver_role}
              >
                {saving ? <><i className="ti ti-loader-2 spin" /> Saving…</> : "Save Rule"}
              </button>
            </>
          }
        >
          {apiError && (
            <div className="alert alert-error mb-16">
              <i className="ti ti-alert-circle" /> {apiError}
            </div>
          )}

          <div className="field-group mb-16">
            <label className="field-label">L1 Approver Role *</label>
            <select
              className="field-input field-select"
              value={editing.l1_approver_role ?? ""}
              onChange={e => setRole(1, e.target.value ? Number(e.target.value) : null)}
              disabled={loadingRoles}
            >
              <option value="">{loadingRoles ? "Loading roles…" : "— Select role —"}</option>
              {roles.map(r => (
                <option key={r.id} value={r.id}>{r.display_name}</option>
              ))}
            </select>
          </div>
          <ApproverSelect level={1} roleId={editing.l1_approver_role} branch={branch}
                          value={editing.l1_approver_user} onChange={v => setUser(1, v)} />

          <div className="field-group mb-16">
            <label className="field-label">
              L2 Approver Role{" "}
              <span style={{ color: "var(--on-variant)", fontWeight: 400 }}>(leave blank for single-level)</span>
            </label>
            <select
              className="field-input field-select"
              value={editing.l2_approver_role ?? ""}
              onChange={e => setRole(2, e.target.value ? Number(e.target.value) : null)}
              disabled={loadingRoles}
            >
              <option value="">— Single level (no L2) —</option>
              {roles.map(r => (
                <option key={r.id} value={r.id}>{r.display_name}</option>
              ))}
            </select>
          </div>
          <ApproverSelect level={2} roleId={editing.l2_approver_role} branch={branch}
                          value={editing.l2_approver_user} onChange={v => setUser(2, v)} />

          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            With no employee selected, the role decides as before: a team-manager role goes to the employee&apos;s
            reporting manager, any other role to the employee&apos;s assigned HR. A selected employee who becomes
            inactive or separated falls back to the same role-based routing. Requests already submitted keep their
            approvers.
          </div>
        </Modal>
      )}
    </div>
  );
}
