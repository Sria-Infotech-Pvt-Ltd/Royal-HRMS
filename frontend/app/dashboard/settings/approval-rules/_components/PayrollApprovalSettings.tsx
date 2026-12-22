"use client";

import { useMemo, useState } from "react";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import clientApi from "@/lib/clientApi";
import Modal from "@/components/Modal";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";
import PersonPicker from "@/app/dashboard/payroll/_components/PersonPicker";

// Payroll Attendance approval rules (company default + per branch) and
// per-user payroll branch access. Both are administrator-only; the backend
// enforces it.

interface Named { id: string | number; name: string }
interface Person { id: string; name: string; employee_id: string }
interface PayrollRule {
  id: string;
  branch: { id: string; branch_name: string } | null;
  l1_type: "reporting_manager" | "role" | "employee";
  l1_condition: "all" | "any";
  l1_role: Named | null;
  l1_user: Person | null;
  l2_type: "branch_admin" | "role" | "employee";
  l2_role: Named | null;
  l2_user: Person | null;
  updated_by: string | null;
}
interface AccessRow {
  user: Person & { branch: string };
  scope: "own" | "selected" | "all";
  branches: { id: string; branch_name: string }[];
}
interface Option { id: string; label: string }

const L1_LABEL = { reporting_manager: "Reporting manager", role: "Role", employee: "Specific employee" };
const L2_LABEL = { branch_admin: "Branch Admin", role: "Role", employee: "Specific employee" };
const SCOPE_LABEL = { own: "Own branch only", selected: "Selected branches", all: "All branches" };

const errMsg = (e: unknown, fallback: string) =>
  (e as { response?: { data?: { message?: string } } })?.response?.data?.message || fallback;

function useOptions() {
  const { data: roles } = useFetch<{ results: { id: number; display_name: string }[] }>(
    `${API.roles.list}?is_active=true&page_size=100`);
  const { data: branches } = useFetch<{ results: { id: number; branch_name: string }[] }>(
    `${API.branches.list}?page_size=100`);
  return useMemo(() => ({
    roles: (roles?.results ?? []).map(r => ({ id: String(r.id), label: r.display_name })),
    branches: (branches?.results ?? []).map(b => ({ id: String(b.id), label: b.branch_name })),
  }), [roles, branches]);
}

function Select({ label, value, options, onChange, placeholder }: {
  label: string; value: string; options: Option[]; onChange: (v: string) => void; placeholder: string;
}) {
  return (
    <div className="field-group mb-16">
      <label className="field-label">{label}</label>
      <select className="field-input field-select" value={value} onChange={e => onChange(e.target.value)}>
        <option value="">{placeholder}</option>
        {options.map(o => <option key={o.id} value={o.id}>{o.label}</option>)}
      </select>
    </div>
  );
}

const describeL1 = (r: PayrollRule) =>
  r.l1_type === "role" ? `Role: ${r.l1_role?.name ?? "—"}`
    : r.l1_type === "employee" ? r.l1_user?.name ?? "—"
    : "Reporting manager";
const describeL2 = (r: PayrollRule) =>
  r.l2_type === "role" ? `Role: ${r.l2_role?.name ?? "—"}`
    : r.l2_type === "employee" ? r.l2_user?.name ?? "—"
    : "Branch Admin";

// ── Rules ────────────────────────────────────────────────────────────────────

interface RulesData {
  rules: (PayrollRule & { editable: boolean })[];
  /** False for a Branch Admin: only their own branch's rule is editable. */
  is_company_admin: boolean;
  editable_branches: { id: string; branch_name: string }[] | null;
  /** May set Payroll Branch Access: System Admin, or a Branch Admin holding settings.edit. */
  can_manage_access?: boolean;
  /** Every active branch, for the Payroll Branch Access picker. */
  access_branches?: { id: string; branch_name: string }[];
}

interface RuleForm {
  branch_id: string; l1_type: string; l1_condition: string; l1_role_id: string; l1_user_id: string;
  l2_type: string; l2_role_id: string; l2_user_id: string;
}

const personText = (p: { name: string; employee_id?: string } | null | undefined) =>
  p ? `${p.name}${p.employee_id ? ` (${p.employee_id})` : ""}` : "";

function RulesCard({ opts, data, loading, error, refetch }: {
  opts: ReturnType<typeof useOptions>; data: RulesData | null; loading: boolean; error: string | null;
  refetch: () => void;
}) {
  const [form, setForm] = useState<RuleForm | null>(null);
  const [editing, setEditing] = useState<PayrollRule | null>(null);    // the rule being edited (for labels)
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const { showToast } = useToast();
  const { confirm: confirmRemove, dialog: removeDialog, busy: removing } = useConfirmDialog();
  const rules = data?.rules ?? [];
  const companyAdmin = data?.is_company_admin ?? false;
  // Branch Admin: only their own branch (the company default is read-only for them).
  const branchOptions = companyAdmin
    ? opts.branches
    : (data?.editable_branches ?? []).map(b => ({ id: b.id, label: b.branch_name }));

  function open(r?: PayrollRule) {
    setErr("");
    setEditing(r ?? null);
    setForm({
      branch_id: r?.branch?.id ?? (companyAdmin ? "" : branchOptions[0]?.id ?? ""), l1_type: r?.l1_type ?? "reporting_manager",
      l1_condition: r?.l1_condition ?? "all", l1_role_id: r?.l1_role ? String(r.l1_role.id) : "",
      l1_user_id: r?.l1_user?.id ?? "", l2_type: r?.l2_type ?? "branch_admin",
      l2_role_id: r?.l2_role ? String(r.l2_role.id) : "", l2_user_id: r?.l2_user?.id ?? "",
    });
  }
  const set = (k: keyof RuleForm) => (v: string) => setForm(f => f ? { ...f, [k]: v } : f);

  async function save() {
    if (!form) return;
    setBusy(true); setErr("");
    try {
      await clientApi.put(API.payroll.approvalRules, { ...form, branch_id: form.branch_id || null });
      setForm(null); refetch();
    } catch (e) { setErr(errMsg(e, "Could not save the rule.")); }
    finally { setBusy(false); }
  }
  function remove(r: PayrollRule) {
    confirmRemove({
      title: "Remove approval rule",
      confirmLabel: "Remove Rule",
      danger: true,
      message: <>Remove the payroll approval rule for <strong>{r.branch?.branch_name ?? "the company default"}</strong>?</>,
      action: async () => {
        try {
          await clientApi.delete(API.payroll.approvalRule(r.id));
          refetch();
          showToast("Payroll approval rule removed.", "success");
        } catch (e) { showToast(errMsg(e, "Could not remove the rule."), "error"); }
      },
    });
  }

  return (
    <div className="settings-card" style={{ marginTop: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 12 }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 15 }}><i className="ti ti-cash" /> Payroll Attendance Approval</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            Who signs off attendance before payroll. A branch rule overrides the company default.
            Changes apply to payroll cycles created afterwards; with no rule, the existing manager sign-off continues.
          </div>
        </div>
        <button className="btn btn-filled btn-sm" onClick={() => open()}><i className="ti ti-plus" /> Add rule</button>
      </div>
      {loading ? <div style={{ fontSize: 13, color: "var(--on-variant)" }}>Loading…</div>
        : error ? <div className="alert alert-error">{error}</div>
        : !rules.length ? <div style={{ fontSize: 13, color: "var(--on-variant)" }}>No payroll approval rule — the existing workflow applies (every manager in the branch must approve; payroll administrators give L2).</div>
        : (
          <div style={{ overflowX: "auto" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
              <thead><tr style={{ borderBottom: "2px solid var(--outline-v)", textAlign: "left", color: "var(--on-variant)" }}>
                <th style={{ padding: "8px 12px" }}>Scope</th><th style={{ padding: "8px 12px" }}>L1 approver</th>
                <th style={{ padding: "8px 12px" }}>L1 condition</th><th style={{ padding: "8px 12px" }}>L2 approver</th><th />
              </tr></thead>
              <tbody>{rules.map(r => (
                <tr key={r.id} style={{ borderBottom: "1px solid var(--outline-v)" }}>
                  <td style={{ padding: "10px 12px", fontWeight: 500 }}>{r.branch?.branch_name ?? "Company default"}</td>
                  <td style={{ padding: "10px 12px" }}>{describeL1(r)}</td>
                  <td style={{ padding: "10px 12px" }}>{r.l1_type === "employee" ? "—" : r.l1_condition === "any" ? "Any one" : "All must approve"}</td>
                  <td style={{ padding: "10px 12px" }}>{describeL2(r)}</td>
                  <td style={{ padding: "10px 12px", textAlign: "right", whiteSpace: "nowrap" }}>
                    {r.editable ? (<>
                      <button className="btn btn-ghost btn-sm" onClick={() => open(r)}><i className="ti ti-edit" /> Edit</button>
                      <button className="btn btn-ghost btn-sm" onClick={() => remove(r)} disabled={removing}
                              aria-label={`Remove the approval rule for ${r.branch?.branch_name ?? "the company default"}`}><i className="ti ti-trash" /></button>
                    </>) : <span style={{ fontSize: 12, color: "var(--on-variant)" }}>System Admin only</span>}
                  </td>
                </tr>))}</tbody>
            </table>
          </div>
        )}

      {removeDialog}

      {form && (
        <Modal title="Payroll attendance approval rule" onClose={() => setForm(null)} maxWidth={480}
          footer={<>
            <button className="btn btn-ghost" onClick={() => setForm(null)}>Cancel</button>
            <button className="btn btn-primary" onClick={save} disabled={busy}>{busy ? "Saving…" : "Save rule"}</button>
          </>}>
          {err && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {err}</div>}
          {companyAdmin ? (
            <Select label="Applies to" value={form.branch_id} onChange={set("branch_id")}
              placeholder="Company default (all branches)" options={branchOptions} />
          ) : (
            /* Branch Admin: always their own branch — shown, not chosen. */
            <div className="field-group mb-16">
              <label className="field-label">Applies to</label>
              <input className="field-input" readOnly
                value={branchOptions.find(b => b.id === form.branch_id)?.label ?? branchOptions[0]?.label ?? "Your branch"} />
            </div>
          )}
          <Select label="L1 approver *" value={form.l1_type} onChange={set("l1_type")} placeholder="— Select —"
            options={Object.entries(L1_LABEL).map(([id, label]) => ({ id, label }))} />
          {form.l1_type === "role" && <Select label="L1 role *" value={form.l1_role_id} onChange={set("l1_role_id")} placeholder="— Select role —" options={opts.roles} />}
          {form.l1_type === "employee" && (
            <PersonPicker purpose="rules" label="L1 employee *" value={form.l1_user_id} onChange={id => set("l1_user_id")(id)}
              selectedLabel={form.l1_user_id && editing?.l1_user?.id === form.l1_user_id ? personText(editing.l1_user) : undefined} />
          )}
          {form.l1_type !== "employee" && (
            <Select label="L1 condition *" value={form.l1_condition} onChange={set("l1_condition")} placeholder="— Select —"
              options={[{ id: "all", label: "All approvers must approve" }, { id: "any", label: "Any one approver" }]} />
          )}
          <Select label="L2 approver *" value={form.l2_type} onChange={set("l2_type")} placeholder="— Select —"
            options={Object.entries(L2_LABEL).map(([id, label]) => ({ id, label }))} />
          {form.l2_type === "role" && <Select label="L2 role *" value={form.l2_role_id} onChange={set("l2_role_id")} placeholder="— Select role —" options={opts.roles} />}
          {form.l2_type === "employee" && (
            <PersonPicker purpose="rules" label="L2 employee *" value={form.l2_user_id} onChange={id => set("l2_user_id")(id)}
              selectedLabel={form.l2_user_id && editing?.l2_user?.id === form.l2_user_id ? personText(editing.l2_user) : undefined} />
          )}
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            The same person may be chosen for L1 and L2 (they then approve both stages).
            Approvers approve without needing payroll permissions; this grants no other access.
            L2 applies when Payroll Settings require L1 + L2. Employees without a reporting manager are reviewed at L2.
          </div>
        </Modal>
      )}
    </div>
  );
}

// ── Payroll branch access ────────────────────────────────────────────────────

function AccessCard({ branches }: { branches: Option[] }) {
  const { data, loading, error, refetch } = useFetch<AccessRow[]>(API.payroll.accessScopes);
  const [form, setForm] = useState<{ user_id: string; user_label?: string; scope: string; branch_ids: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const rows = data ?? [];

  async function save() {
    if (!form) return;
    setBusy(true); setErr("");
    try {
      if (form.scope === "own") {
        // Already own-branch only (no row to remove) counts as done.
        await clientApi.delete(API.payroll.accessScope(form.user_id))
          .catch(e => { if ((e as { response?: { status?: number } })?.response?.status !== 404) throw e; });
      } else await clientApi.put(API.payroll.accessScopes,
        { user_id: form.user_id, scope: form.scope, branch_ids: form.branch_ids });
      setForm(null); refetch();
    } catch (e) { setErr(errMsg(e, "Could not save payroll access.")); }
    finally { setBusy(false); }
  }

  return (
    <div className="settings-card" style={{ marginTop: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 12 }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 15 }}><i className="ti ti-building-bank" /> Payroll Branch Access</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            By default a payroll user works only on their own branch. Widen it for individual users here.
            Payroll permissions are still required; no approval rights or other module access are granted.
          </div>
        </div>
        <button className="btn btn-filled btn-sm" onClick={() => { setErr(""); setForm({ user_id: "", scope: "selected", branch_ids: [] }); }}>
          <i className="ti ti-plus" /> Grant access
        </button>
      </div>
      {loading ? <div style={{ fontSize: 13, color: "var(--on-variant)" }}>Loading…</div>
        : error ? <div className="alert alert-error">{error}</div>
        : !rows.length ? <div style={{ fontSize: 13, color: "var(--on-variant)" }}>Everyone has own-branch payroll access only.</div>
        : (
          <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
            <thead><tr style={{ borderBottom: "2px solid var(--outline-v)", textAlign: "left", color: "var(--on-variant)" }}>
              <th style={{ padding: "8px 12px" }}>User</th><th style={{ padding: "8px 12px" }}>Home branch</th>
              <th style={{ padding: "8px 12px" }}>Payroll access</th><th />
            </tr></thead>
            <tbody>{rows.map(r => (
              <tr key={r.user.id} style={{ borderBottom: "1px solid var(--outline-v)" }}>
                <td style={{ padding: "10px 12px", fontWeight: 500 }}>{r.user.name}</td>
                <td style={{ padding: "10px 12px" }}>{r.user.branch || "—"}</td>
                <td style={{ padding: "10px 12px" }}>
                  {SCOPE_LABEL[r.scope]}{r.scope === "selected" ? `: ${r.branches.map(b => b.branch_name).join(", ")}` : ""}
                </td>
                <td style={{ padding: "10px 12px", textAlign: "right" }}>
                  <button className="btn btn-ghost btn-sm" onClick={() => { setErr(""); setForm({ user_id: r.user.id, user_label: personText(r.user), scope: r.scope, branch_ids: r.branches.map(b => b.id) }); }}>
                    <i className="ti ti-edit" /> Edit
                  </button>
                </td>
              </tr>))}</tbody>
          </table>
        )}

      {form && (
        <Modal title="Payroll branch access" onClose={() => setForm(null)} maxWidth={460}
          footer={<>
            <button className="btn btn-ghost" onClick={() => setForm(null)}>Cancel</button>
            <button className="btn btn-primary" onClick={save} disabled={busy || !form.user_id}>{busy ? "Saving…" : "Save"}</button>
          </>}>
          {err && <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /> {err}</div>}
          <PersonPicker purpose="access" label="User *" value={form.user_id}
            selectedLabel={form.user_label}
            onChange={(id, label) => setForm(f => f ? { ...f, user_id: id, user_label: label } : f)} />
          <Select label="Access *" value={form.scope} onChange={v => setForm(f => f ? { ...f, scope: v } : f)} placeholder="— Select —"
            options={Object.entries(SCOPE_LABEL).map(([id, label]) => ({ id, label }))} />
          {form.scope === "selected" && (
            <div className="field-group mb-16">
              <label className="field-label">Additional branches * <span style={{ fontWeight: 400, color: "var(--on-variant)" }}>(their own branch is always included)</span></label>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 200, overflowY: "auto" }}>
                {branches.map(b => (
                  <label key={b.id} style={{ display: "flex", gap: 8, fontSize: 13, alignItems: "center" }}>
                    <input type="checkbox" checked={form.branch_ids.includes(b.id)}
                      onChange={e => setForm(f => f ? { ...f, branch_ids: e.target.checked ? [...f.branch_ids, b.id] : f.branch_ids.filter(x => x !== b.id) } : f)} />
                    {b.label}
                  </label>
                ))}
              </div>
            </div>
          )}
        </Modal>
      )}
    </div>
  );
}

export default function PayrollApprovalSettings() {
  const opts = useOptions();
  const { data, loading, error, refetch } = useFetch<RulesData>(API.payroll.approvalRules);
  return (<>
    <RulesCard opts={opts} data={data} loading={loading} error={error} refetch={refetch} />
    {/* Payroll branch access: System Admin only (the server decides via can_manage_access). */}
    {(data?.is_company_admin || data?.can_manage_access) && (
      <AccessCard branches={data?.access_branches?.length
        ? data.access_branches.map(b => ({ id: b.id, label: b.branch_name }))
        : opts.branches} />
    )}
  </>);
}
