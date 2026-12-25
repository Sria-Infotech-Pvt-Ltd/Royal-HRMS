"use client";

// Projects & Timesheets — HR / admin area (module 'projects'): projects with Project IDs,
// employee assignment, every timesheet in scope, approvals and company settings.

import { useEffect, useState } from "react";
import Modal from "@/components/Modal";
import ToggleSwitch from "@/components/ToggleSwitch";
import { useToast } from "@/components/ToastProvider";
import { useAnyPermission } from "@/hooks/usePermission";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import {
  PROJECT_STATUS_LABEL, SUFFIX_OPTIONS, apiError, canEditProjectSettings, canEditProjects, codePrefix, fmtDate, manualCodeError, projectBadge, todayIso,
  type Assignable, type Member, type Page, type Project, type ProjectSettings, type ProjectStatus,
} from "@/lib/projects";
import { Field, Pager, Table, Td, TimesheetList, rowStyle } from "./_components/ProjectUI";

type Tab = "projects" | "timesheets" | "approvals" | "settings";

export default function ProjectsPage() {
  // Create / edit / Active switch / delete: company-wide roles only (Branch Admins get a 403 from the server).
  const user = useCurrentUser();
  const canManage = canEditProjects(user);
  const canSettings = canEditProjectSettings(user);
  const canTimesheets = useAnyPermission("projects.view", "timesheets.approve", "settings.edit");
  const canApprove = useAnyPermission("timesheets.approve", "settings.edit");
  const [tab, setTab] = useState<Tab>("projects");

  const tabBtn = (id: Tab, icon: string, label: string) => (
    <button key={id} className={`tab${tab === id ? " active" : ""}`} onClick={() => setTab(id)}>
      <i className={`ti ${icon}`} style={{ marginRight: 5 }} />{label}
    </button>
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">Projects</div>
          <div className="page-sub">Projects, employee assignments and project-wise timesheets.</div>
        </div>
      </div>
      <div className="tabs">
        {tabBtn("projects", "ti-briefcase", "Projects")}
        {canTimesheets && tabBtn("timesheets", "ti-clock-hour-4", "Timesheets")}
        {canApprove && tabBtn("approvals", "ti-checklist", "Approvals")}
        {canSettings && tabBtn("settings", "ti-adjustments", "Settings")}
      </div>
      {tab === "projects" && <ProjectsPanel canManage={canManage} />}
      {tab === "timesheets" && canTimesheets && <TimesheetList view="all" showEmployee />}
      {tab === "approvals" && canApprove && <TimesheetList view="approvals" showEmployee />}
      {tab === "settings" && canSettings && <SettingsPanel />}
    </div>
  );
}

// ── Projects ─────────────────────────────────────────────────────────────────

function ProjectsPanel({ canManage }: { canManage: boolean }) {
  const { showToast } = useToast();
  const [f, setF] = useState({ search: "", status: "" });
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(10);
  const [tick, setTick] = useState(0);
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [data, setData] = useState<Page<Project> | null>(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    const params = { page, page_size: size, ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) };
    clientApi.get(API.projects.list, { params }).then(r => {
      const d: Page<Project> | null = r.data?.data ?? null;
      // A page past the end (e.g. after a delete or a smaller filter) falls back to the last page.
      if (d && !d.results.length && d.count && page > 1) { setPage(Math.ceil(d.count / size)); return; }
      setData(d); setErr("");
    }).catch(e => setErr(apiError(e, "Could not load projects.")));
  }, [page, size, f, tick]);

  // Quick Active ⇄ Inactive switch. Inactive projects take no new timesheet hours; history is kept.
  async function setActive(p: Project, active: boolean) {
    try {
      await clientApi.patch(API.projects.detail(p.id), { status: active ? "active" : "on_hold" });
      showToast(`${p.project_code} is now ${active ? "active" : "inactive"}.`, "success");
      setTick(x => x + 1);
    } catch (e) {
      showToast(apiError(e, "Could not change the project status."), "error");
    }
  }

  return (
    <div className="card card-body">
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
        <input className="field-input" style={{ maxWidth: 240 }} placeholder="Search ID or name" value={f.search}
               onChange={e => { setPage(1); setF({ ...f, search: e.target.value }); }} aria-label="Search projects" />
        <select className="field-input field-select" style={{ maxWidth: 160 }} value={f.status} aria-label="Status"
                onChange={e => { setPage(1); setF({ ...f, status: e.target.value }); }}>
          <option value="">All statuses</option>
          {Object.entries(PROJECT_STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <div style={{ flex: 1 }} />
        {canManage && <button className="btn btn-filled btn-sm" onClick={() => setCreating(true)}><i className="ti ti-plus" /> New Project</button>}
      </div>
      {err && <div className="alert alert-error">{err}</div>}
      <Table head={["Project ID", "Name", "Status", "Start", "End", "Members", ...(canManage ? ["Active"] : [])]}
             empty={data && !data.results.length ? "No projects yet." : false}>
        {(data?.results ?? []).map(p => (
          <tr key={p.id} style={{ ...rowStyle, cursor: "pointer" }} onClick={() => setOpen(p.id)}>
            <Td><b>{p.project_code}</b></Td>
            <Td>{p.name}</Td>
            <Td><span className={`badge ${projectBadge(p.status)}`}>{PROJECT_STATUS_LABEL[p.status]}</span></Td>
            <Td>{fmtDate(p.start_date)}</Td>
            <Td>{fmtDate(p.end_date)}</Td>
            <Td>{p.members ?? 0}
              {(p.members ?? 0) > (p.active_members ?? 0) && (
                <span className="text-[11px] text-[var(--on-variant)]"> ({(p.members ?? 0) - (p.active_members ?? 0)} starting later)</span>
              )}</Td>
            {canManage && (
              <Td>
                {(p.status === "active" || p.status === "on_hold") ? (
                  <span onClick={e => e.stopPropagation()}>
                    <ToggleSwitch checked={p.status === "active"} onChange={v => setActive(p, v)} />
                  </span>
                ) : <span className="text-[11px] text-[var(--on-variant)]">—</span>}
              </Td>
            )}
          </tr>
        ))}
      </Table>
      {data && <Pager page={data.page} count={data.count} size={data.page_size} onPage={setPage}
                      onSize={s => { setPage(1); setSize(s); }} />}
      {creating && <CreateProjectModal onClose={() => setCreating(false)}
                                       onSaved={p => { setCreating(false); setTick(x => x + 1); setOpen(p.id); }} />}
      {open && <ProjectModal id={open} canManage={canManage} onClose={() => setOpen(null)} onChanged={() => setTick(x => x + 1)} />}
    </div>
  );
}

function CreateProjectModal({ onClose, onSaved }: { onClose: () => void; onSaved: (p: Project) => void }) {
  const { showToast } = useToast();
  const [f, setF] = useState({ name: "", description: "", start_date: "", end_date: "", code_mode: "auto", project_code: "" });
  const [suggested, setSuggested] = useState("");
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  // Live preview of the next automatic ID; the number is only taken when the project is saved.
  useEffect(() => {
    const name = f.name.trim();
    if (f.code_mode !== "auto" || !name) { setSuggested(""); return; }
    const t = setTimeout(() => {
      clientApi.get(API.projects.suggestCode, { params: { name } })
        .then(r => setSuggested(r.data?.data?.suggested_code ?? "")).catch(() => setSuggested(""));
    }, 350);
    return () => clearTimeout(t);
  }, [f.name, f.code_mode]);

  const codeErr = f.code_mode === "manual" && f.project_code ? manualCodeError(f.project_code) : null;
  const dateErr = f.start_date && f.end_date && f.end_date < f.start_date ? "The end date must be on or after the start date." : null;
  const ready = f.name.trim() && !dateErr && (f.code_mode === "auto" || (f.project_code.trim() && !codeErr));

  async function save() {
    setSaving(true);
    try {
      const body = { ...f, name: f.name.trim(), start_date: f.start_date || null, end_date: f.end_date || null,
                     project_code: f.code_mode === "manual" ? f.project_code.trim().toUpperCase() : undefined };
      const r = await clientApi.post(API.projects.list, body);
      showToast(`Project ${r.data?.data?.project_code} created.`, "success");
      onSaved(r.data.data);
    } catch (e) {
      showToast(apiError(e, "Could not create the project."), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="New Project" onClose={onClose} size="lg" closeDisabled={saving}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" onClick={save} disabled={saving || !ready}>{saving ? "Creating…" : "Create"}</button></>}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
        <Field label="Project name *" id="p-name"><input id="p-name" className="field-input" maxLength={150} value={f.name} onChange={set("name")} /></Field>
        <Field label="Start date" id="p-start"><input id="p-start" type="date" className="field-input" value={f.start_date} onChange={set("start_date")} /></Field>
        <Field label="End date" id="p-end"><input id="p-end" type="date" className="field-input" value={f.end_date} onChange={set("end_date")} /></Field>
      </div>
      {dateErr && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 4 }}>{dateErr}</div>}
      <div className="field-label" style={{ marginTop: 14 }}>Project ID *</div>
      <div style={{ display: "flex", gap: 16, fontSize: 13, margin: "4px 0 8px" }}>
        {(["auto", "manual"] as const).map(m => (
          <label key={m} style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input type="radio" name="code_mode" checked={f.code_mode === m} onChange={() => setF({ ...f, code_mode: m })} />
            {m === "auto" ? "Auto Suggest" : "Manual Entry"}
          </label>
        ))}
      </div>
      {f.code_mode === "auto" ? (
        <div className="text-[13px]">
          {suggested ? <>Suggested: <b style={{ fontSize: 15 }}>{suggested}</b>
            <span className="text-[11px] text-[var(--on-variant)]"> — a preview; the final number is confirmed when you create the project.</span></>
            : <span className="text-[var(--on-variant)]">Enter the project name to see the suggested ID{f.name.trim() ? ` (${codePrefix(f.name)}…)` : ""}.</span>}
        </div>
      ) : (
        <Field label="" id="p-code" help="2–30 letters, digits or hyphens, e.g. CAREER001. Must be unique.">
          <input id="p-code" className="field-input" style={{ maxWidth: 260, textTransform: "uppercase" }} maxLength={30}
                 value={f.project_code} onChange={set("project_code")} aria-label="Project ID" />
          {codeErr && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 4 }}>{codeErr}</div>}
        </Field>
      )}
      <div className="field-group" style={{ marginTop: 12 }}>
        <label className="field-label" htmlFor="p-desc">Description</label>
        <textarea id="p-desc" className="field-input" rows={3} maxLength={5000} value={f.description} onChange={set("description")} />
      </div>
    </Modal>
  );
}

function ProjectModal({ id, canManage, onClose, onChanged }: {
  id: string; canManage: boolean; onClose: () => void; onChanged: () => void;
}) {
  const { showToast } = useToast();
  const canAssign = useAnyPermission("projects.assign", "projects.manage", "settings.edit");
  const { data: p, refetch } = useFetch<Project>(API.projects.detail(id));
  const [edit, setEdit] = useState<Partial<Project> | null>(null);
  const [saving, setSaving] = useState(false);
  const [assigning, setAssigning] = useState(false);
  const [membersTick, setMembersTick] = useState(0);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleteErr, setDeleteErr] = useState<string | null>(null);

  async function save() {
    if (!edit) return;
    setSaving(true);
    try {
      await clientApi.patch(API.projects.detail(id), edit);
      showToast("Project saved.", "success");
      setEdit(null);
      refetch();
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Could not save the project."), "error");
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!p) return;
    setSaving(true);
    setDeleteErr(null);
    try {
      const res = await clientApi.delete(API.projects.detail(id));
      showToast(res.data?.message || "Project deleted.", "success");
      setConfirmDelete(false);
      onChanged();
      onClose();
    } catch (e) {
      // Shown in the dialog with the server's reason (e.g. hours recorded) — never as a success.
      setDeleteErr(apiError(e, "The project could not be deleted. Please try again."));
      refetch();
    } finally {
      setSaving(false);
    }
  }

  const assignmentsTotal = p?.assignments_total ?? p?.members ?? 0;

  const v = { ...p, ...edit } as Project;
  const deleteBtn = canManage && p ? (p.has_recorded_hours
    ? <span className="text-[12px]" style={{ marginRight: "auto", opacity: 0.75 }}>
        Hours were recorded on this project, so it can only be archived, not deleted.
      </span>
    : <button className="btn btn-ghost" style={{ marginRight: "auto", color: "var(--danger, #c62828)" }}
              onClick={() => { setDeleteErr(null); setConfirmDelete(true); }} disabled={saving}>
        <i className="ti ti-trash" /> Delete project</button>)
    : null;
  return (
    <Modal title={p ? `${p.project_code} — ${p.name}` : "Project"} onClose={onClose} size="xl" closeDisabled={saving}
           footer={edit ? <><button className="btn btn-ghost" onClick={() => setEdit(null)}>Discard changes</button>
             <button className="btn btn-filled" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save"}</button></>
             : <>{deleteBtn}<button className="btn btn-ghost" onClick={onClose}>Close</button></>}>
      {!p ? <div className="text-[13px]">Loading…</div> : (
        <>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
            <Field label="Project ID" id="pd-code" help="Fixed once the project is created.">
              <input id="pd-code" className="field-input" value={p.project_code} disabled />
            </Field>
            <Field label="Name" id="pd-name">
              <input id="pd-name" className="field-input" maxLength={150} value={v.name} disabled={!canManage}
                     onChange={e => setEdit({ ...edit, name: e.target.value })} />
            </Field>
            <Field label="Status" id="pd-status">
              <select id="pd-status" className="field-input field-select" value={v.status} disabled={!canManage}
                      onChange={e => setEdit({ ...edit, status: e.target.value as ProjectStatus })}>
                {Object.entries(PROJECT_STATUS_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </Field>
            <Field label="Start date" id="pd-start">
              <input id="pd-start" type="date" className="field-input" value={v.start_date ?? ""} disabled={!canManage}
                     onChange={e => setEdit({ ...edit, start_date: e.target.value || null })} />
            </Field>
            <Field label="End date" id="pd-end">
              <input id="pd-end" type="date" className="field-input" value={v.end_date ?? ""} disabled={!canManage}
                     onChange={e => setEdit({ ...edit, end_date: e.target.value || null })} />
            </Field>
            <div className="field-group">
              <div className="field-label">Approved hours</div>
              <div style={{ fontWeight: 600, paddingTop: 8 }}>{p.approved_hours ?? "0.00"} h</div>
            </div>
          </div>
          <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, marginTop: 8 }}>
            <input type="checkbox" checked={v.allow_entries_when_inactive} disabled={!canManage}
                   onChange={e => setEdit({ ...edit, allow_entries_when_inactive: e.target.checked })} />
            Accept timesheet hours even when the project is not active
          </label>
          <div className="field-group" style={{ marginTop: 10 }}>
            <label className="field-label" htmlFor="pd-desc">Description</label>
            <textarea id="pd-desc" className="field-input" rows={2} maxLength={5000} value={v.description} disabled={!canManage}
                      onChange={e => setEdit({ ...edit, description: e.target.value })} />
          </div>

          <div style={{ display: "flex", alignItems: "center", marginTop: 16, marginBottom: 6 }}>
            <div style={{ fontWeight: 600, flex: 1 }}>Assigned employees</div>
            {canAssign && p.status === "active" && (
              <button className="btn btn-filled btn-sm" onClick={() => setAssigning(true)}><i className="ti ti-user-plus" /> Assign</button>
            )}
            {canAssign && p.status !== "active" && (
              <span className="text-[12px] text-[var(--on-variant)]">
                Employees can be assigned only when the project is Active. Existing assignments are kept.
              </span>
            )}
          </div>
          <MembersTable projectId={id} canAssign={canAssign} projectActive={p.status === "active"} refreshKey={membersTick}
                        onChanged={() => { refetch(); onChanged(); }} />
          {assigning && <AssignModal project={p} onClose={() => setAssigning(false)}
                                     onSaved={() => { setAssigning(false); setMembersTick(x => x + 1); refetch(); onChanged(); }} />}
        </>
      )}
      {confirmDelete && p && (
        <Modal
          title={<span style={{ color: "var(--error)" }}><i className="ti ti-trash" /> Delete Project</span>}
          onClose={() => setConfirmDelete(false)} closeDisabled={saving} maxWidth="min(460px, 94vw)" zIndex={1010}
          footer={<>
            <button className="btn btn-ghost" onClick={() => setConfirmDelete(false)} disabled={saving}>Cancel</button>
            <button className="btn btn-filled" style={{ background: "var(--error)" }} onClick={remove} disabled={saving || !!deleteErr}>
              {saving ? <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> Deleting…</>
                      : <><i className="ti ti-trash" /> Delete</>}
            </button>
          </>}>
          {deleteErr && (
            <div className="alert alert-error mb-16"><i className="ti ti-alert-circle" /><div>{deleteErr}</div></div>
          )}
          <p style={{ fontSize: 14, marginBottom: 8 }}>
            Delete project <b>{p.project_code} — {p.name}</b>?
          </p>
          <p style={{ fontSize: 13, color: "var(--on-variant)" }}>
            {assignmentsTotal
              ? <>Its <b>{assignmentsTotal} employee assignment{assignmentsTotal === 1 ? "" : "s"}</b> will also be removed. </>
              : null}
            This cannot be undone. Projects with recorded timesheet hours cannot be deleted — archive them instead.
          </p>
        </Modal>
      )}
    </Modal>
  );
}

function MembersTable({ projectId, canAssign, projectActive, refreshKey, onChanged }: {
  projectId: string; canAssign: boolean; projectActive: boolean; refreshKey: number; onChanged: () => void;
}) {
  const { showToast } = useToast();
  const [state, setState] = useState("current");
  const [page, setPage] = useState(1);
  const [tick, setTick] = useState(0);
  const [data, setData] = useState<Page<Member> | null>(null);
  const [ending, setEnding] = useState<{ m: Member; date: string } | null>(null);
  const [deleting, setDeleting] = useState<Member | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);

  useEffect(() => {
    clientApi.get(API.projects.members(projectId), { params: { state: state || undefined, page, page_size: 20 } })
      .then(r => setData(r.data?.data ?? null)).catch(() => setData(null));
  }, [projectId, state, page, tick, refreshKey]);

  async function setEnd(m: Member, date: string | null) {
    try {
      await clientApi.patch(API.projects.member(m.id), { end_date: date });
      showToast(date ? "Assignment ended." : "Assignment reopened.", "success");
      setEnding(null);
      setTick(x => x + 1);
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Could not change the assignment."), "error");
    }
  }

  async function remove(m: Member) {
    setDeleteBusy(true);
    try {
      await clientApi.delete(API.projects.member(m.id));
      showToast("Assignment deleted.", "success");
      setDeleting(null);
      setTick(x => x + 1);
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Could not delete the assignment."), "error");
    } finally {
      setDeleteBusy(false);
    }
  }

  return (
    <>
      <select className="field-input field-select" style={{ maxWidth: 180, marginBottom: 8 }} value={state} aria-label="Assignment state"
              onChange={e => { setPage(1); setState(e.target.value); }}>
        <option value="current">Current &amp; upcoming</option>
        <option value="active">Active now</option>
        <option value="ended">Ended</option>
        <option value="">All</option>
      </select>
      <Table head={["Employee", "From", "To", "State", ...(canAssign ? [""] : [])]}
             empty={data && !data.results.length ? "No assignments." : false}>
        {(data?.results ?? []).map(m => (
          <tr key={m.id} style={rowStyle}>
            <Td><b>{m.employee.name}</b> <span className="text-[11px] text-[var(--on-variant)]">{[m.employee.employee_id, m.employee.branch].filter(Boolean).join(" · ")}</span></Td>
            <Td>{fmtDate(m.start_date)}</Td>
            <Td>{m.end_date ? fmtDate(m.end_date) : "Open"}</Td>
            <Td><span className={`badge ${m.is_active ? "badge-success" : "badge-neutral"}`}>{m.is_active ? "Active" : m.upcoming ? "Upcoming" : "Ended"}</span></Td>
            {canAssign && (
              <Td style={{ whiteSpace: "nowrap" }}>
                {ending?.m.id === m.id ? (
                  <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
                    <input type="date" className="field-input" style={{ width: 150 }} value={ending.date} min={m.start_date}
                           onChange={e => setEnding({ m, date: e.target.value })} aria-label="End date" />
                    <button className="btn btn-filled btn-sm" disabled={!ending.date} onClick={() => setEnd(m, ending.date)}>End</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => setEnding(null)}>Cancel</button>
                  </span>
                ) : (
                  <>
                    {!m.end_date && <button className="btn btn-ghost btn-sm" onClick={() => setEnding({ m, date: todayIso() })}>End</button>}
                    {m.end_date && projectActive && <button className="btn btn-ghost btn-sm" onClick={() => setEnd(m, null)}>Reopen</button>}
                    <button className="btn btn-ghost btn-sm" onClick={() => setDeleting(m)} aria-label="Delete assignment"><i className="ti ti-trash" /></button>
                  </>
                )}
              </Td>
            )}
          </tr>
        ))}
      </Table>
      {data && <Pager page={data.page} count={data.count} size={data.page_size} onPage={setPage} />}
      {deleting && (
        <Modal
          title={<span style={{ color: "var(--error)" }}><i className="ti ti-trash" /> Delete Assignment</span>}
          onClose={() => setDeleting(null)} closeDisabled={deleteBusy} maxWidth="min(460px, 94vw)" zIndex={1010}
          footer={<>
            <button className="btn btn-ghost" onClick={() => setDeleting(null)} disabled={deleteBusy}>Cancel</button>
            <button className="btn btn-filled" style={{ background: "var(--error)" }} onClick={() => remove(deleting)} disabled={deleteBusy}>
              {deleteBusy ? <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> Deleting…</>
                          : <><i className="ti ti-trash" /> Delete</>}
            </button>
          </>}>
          <p style={{ fontSize: 14, marginBottom: 8 }}>
            Delete the assignment of <b>{deleting.employee.name}</b>?
          </p>
          <p style={{ fontSize: 13, color: "var(--on-variant)" }}>
            This is possible only when no hours were logged on it. To keep the history, use End instead.
          </p>
        </Modal>
      )}
    </>
  );
}

function AssignModal({ project, onClose, onSaved }: { project: Project; onClose: () => void; onSaved: () => void }) {
  const { showToast } = useToast();
  const [people, setPeople] = useState<Assignable[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [dates, setDates] = useState({ start_date: project.start_date && project.start_date > todayIso() ? project.start_date : todayIso(),
                                       end_date: "" });
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    clientApi.get(API.projects.employees, { params: { project: project.id } })
      .then(r => setPeople(r.data?.data ?? [])).catch(() => {});
  }, [project.id]);

  const shown = people.filter(p => !search || `${p.name} ${p.employee_id} ${p.department} ${p.branch}`.toLowerCase().includes(search.toLowerCase()));
  // Employees already assigned (now or from a later date) can't be picked again; Select all skips them.
  const pickable = shown.filter(p => !p.assignment);
  const allShown = pickable.length > 0 && pickable.every(p => picked.includes(p.id));
  const dateErr = dates.end_date && dates.end_date < dates.start_date ? "The end date must be on or after the start date." : null;

  async function save() {
    setSaving(true);
    try {
      const r = await clientApi.post(API.projects.members(project.id), {
        employee_ids: picked, start_date: dates.start_date, end_date: dates.end_date || null });
      showToast(r.data?.message ?? "Employees assigned.", "success");
      onSaved();
    } catch (e) {
      showToast(apiError(e, "Could not assign the employees."), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title={`Assign employees — ${project.project_code}`} onClose={onClose} size="lg" closeDisabled={saving}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" onClick={save} disabled={saving || !picked.length || !dates.start_date || !!dateErr}>
               {saving ? "Assigning…" : `Assign${picked.length ? ` ${picked.length}` : ""}`}</button></>}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
        <Field label="From *" id="a-start"><input id="a-start" type="date" className="field-input" value={dates.start_date}
                                                  min={project.start_date ?? undefined} max={project.end_date ?? undefined}
                                                  onChange={e => setDates({ ...dates, start_date: e.target.value })} /></Field>
        <Field label={project.end_date ? "To *" : "To (empty = open-ended)"} id="a-end">
          <input id="a-end" type="date" className="field-input" value={dates.end_date} min={dates.start_date}
                 max={project.end_date ?? undefined} onChange={e => setDates({ ...dates, end_date: e.target.value })} />
        </Field>
      </div>
      {dateErr && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 4 }}>{dateErr}</div>}
      <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
        <div className="field-label" style={{ marginBottom: 0 }}>Employees * <span className="text-[12px] text-[var(--on-variant)]">({picked.length} selected)</span></div>
        <div style={{ flex: 1 }} />
        <button type="button" className="btn btn-ghost btn-sm" disabled={!pickable.length}
                onClick={() => setPicked(allShown ? picked.filter(id => !pickable.some(p => p.id === id))
                                                  : [...new Set([...picked, ...pickable.map(p => p.id)])])}>
          <i className={`ti ${allShown ? "ti-square-off" : "ti-checks"}`} />
          {allShown ? " Unselect all" : search ? ` Select all ${pickable.length} shown` : " Select all"}
        </button>
        {picked.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPicked([])}>Clear</button>}
      </div>
      <input className="field-input" placeholder="Search employees" value={search} onChange={e => setSearch(e.target.value)}
             style={{ margin: "6px 0" }} aria-label="Search employees" />
      <div style={{ maxHeight: 240, overflowY: "auto", border: "1px solid var(--outline-v)", borderRadius: 8, padding: 6 }}>
        {shown.map(p => (
          <label key={p.id} style={{ display: "flex", gap: 8, padding: 4, fontSize: 13, alignItems: "center",
                                     opacity: p.assignment ? 0.6 : 1 }}>
            <input type="checkbox" checked={!p.assignment && picked.includes(p.id)} disabled={!!p.assignment}
                   onChange={e => setPicked(e.target.checked ? [...picked, p.id] : picked.filter(x => x !== p.id))} />
            {p.name} <span className="text-[11px] text-[var(--on-variant)]">{[p.employee_id, p.department, p.branch].filter(Boolean).join(" · ")}</span>
            {p.assignment && (
              <span className="badge badge-info" style={{ fontSize: 10 }}>
                Already assigned from {fmtDate(p.assignment.start_date)}{p.assignment.end_date ? ` to ${fmtDate(p.assignment.end_date)}` : ""}
              </span>
            )}
          </label>
        ))}
        {!shown.length && <div className="text-[12px] text-[var(--on-variant)] p-2">No employees you can assign.</div>}
      </div>
    </Modal>
  );
}

// ── Settings ─────────────────────────────────────────────────────────────────

function SettingsPanel() {
  const { showToast } = useToast();
  const { data, refetch } = useFetch<ProjectSettings>(API.projects.settings);
  type Form = Pick<ProjectSettings, "suffix_digits" | "require_full_hours_to_submit"> &
    { discrepancy_tolerance_minutes: string; backdate_limit_days: string };
  const [f, setF] = useState<Form | null>(null);
  const [saving, setSaving] = useState(false);
  if (!data) return null;
  const v: Form = f ?? {
    suffix_digits: data.suffix_digits, require_full_hours_to_submit: data.require_full_hours_to_submit,
    discrepancy_tolerance_minutes: String(data.discrepancy_tolerance_minutes ?? 0),
    backdate_limit_days: data.backdate_limit_days === null ? "" : String(data.backdate_limit_days),
  };
  const tolErr = /^\d+$/.test(v.discrepancy_tolerance_minutes) && Number(v.discrepancy_tolerance_minutes) <= 240
    ? null : "Whole minutes from 0 to 240.";
  const backErr = v.backdate_limit_days === "" || (/^\d+$/.test(v.backdate_limit_days)
    && Number(v.backdate_limit_days) >= 1 && Number(v.backdate_limit_days) <= 365) ? null : "Whole days from 1 to 365, or empty.";

  async function save() {
    setSaving(true);
    try {
      await clientApi.patch(API.projects.settings, {
        ...v, discrepancy_tolerance_minutes: Number(v.discrepancy_tolerance_minutes),
        backdate_limit_days: v.backdate_limit_days === "" ? null : Number(v.backdate_limit_days),
      });
      showToast("Project settings saved.", "success");
      setF(null);
      refetch();
    } catch (e) {
      showToast(apiError(e, "Could not save the settings."), "error");
    } finally {
      setSaving(false);
    }
  }

  const example = (digits: number) => `RH${String(data.next_sequence).padStart(digits, "0")}`;
  return (
    <div className="card card-body" style={{ maxWidth: 720 }}>
      <div style={{ fontWeight: 600 }}>Project ID format</div>
      <div className="text-[12px] text-[var(--on-variant)]" style={{ margin: "4px 0 10px" }}>
        IDs are the initials of the project name followed by the company&apos;s next project number. A change applies
        only to projects created afterwards; the numbering never restarts and existing IDs never change.
      </div>
      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", fontSize: 13 }}>
        {SUFFIX_OPTIONS.map(o => (
          <label key={o.value} style={{ display: "flex", gap: 6, alignItems: "center" }}>
            <input type="radio" name="suffix" checked={v.suffix_digits === o.value}
                   onChange={() => setF({ ...v, suffix_digits: o.value })} />
            {o.label} <span className="text-[11px] text-[var(--on-variant)]">(e.g. {example(o.value)})</span>
          </label>
        ))}
      </div>
      <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 6 }}>Next project number: {data.next_sequence}</div>

      <div style={{ fontWeight: 600, marginTop: 18 }}>Timesheet submission</div>
      <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, marginTop: 6 }}>
        <input type="checkbox" checked={v.require_full_hours_to_submit}
               onChange={e => setF({ ...v, require_full_hours_to_submit: e.target.checked })} />
        Require the full expected shift hours before a timesheet can be submitted
      </label>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 12, marginTop: 12 }}>
        <Field label="Attendance discrepancy tolerance (minutes)" id="ps-tol"
               help="Logged hours may exceed recorded attendance by up to this much without a justification. The difference is still shown to approvers.">
          <input id="ps-tol" type="number" min={0} max={240} step={1} className="field-input" value={v.discrepancy_tolerance_minutes}
                 onChange={e => setF({ ...v, discrepancy_tolerance_minutes: e.target.value })} />
          {tolErr && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 4 }}>{tolErr}</div>}
        </Field>
        <Field label="Backdating limit (days)" id="ps-back"
               help="How many days back employees can fill timesheets. Empty = no limit. Returned timesheets can always be corrected.">
          <input id="ps-back" type="number" min={1} max={365} step={1} className="field-input" placeholder="No limit"
                 value={v.backdate_limit_days} onChange={e => setF({ ...v, backdate_limit_days: e.target.value })} />
          {backErr && <div className="text-[12px]" style={{ color: "var(--error)", marginTop: 4 }}>{backErr}</div>}
        </Field>
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 16 }}>
        <span className="text-[11px] text-[var(--on-variant)]" style={{ flex: 1 }}>
          {data.updated_at ? `Last changed ${fmtDate(data.updated_at)}${data.updated_by ? ` by ${data.updated_by.name}` : ""}` : "Using the default settings."}
        </span>
        <button className="btn btn-filled" disabled={saving || !f || !!tolErr || !!backErr} onClick={save}>{saving ? "Saving…" : "Save"}</button>
      </div>
    </div>
  );
}
