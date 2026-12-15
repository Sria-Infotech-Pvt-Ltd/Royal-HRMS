"use client";

// Appraisal Cycles — HR / admin area (module 'appraisal').

import { useState } from "react";
import { useRouter } from "next/navigation";
import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { useAnyPermission } from "@/hooks/usePermission";
import clientApi from "@/lib/clientApi";
import {
  CYCLE_STATUS_LABEL, CYCLE_TYPE_LABEL, STAGE_LABEL, apiError, downloadCsv, fmtDate,
  type AppraisalRow, type Cycle, type Page, type Person, type Scale, type Stage, type Template,
} from "@/lib/performance";
import { Pager, Stat, StatGrid, Table, Td, rowStyle } from "../performance/_components/PerfUI";
import {
  AppraisalTable, CycleModal, GuideModal, LoadError, ScaleModal, TemplateModal, useNewTemplateFlow, useSetupDelete,
} from "./_components/AppraisalSetup";

type Tab = "overview" | "cycles" | "templates" | "appraisals" | "reports";
interface Group { name: string; count: number; average: string | null }
interface Dashboard {
  active_cycles: number; stages: Record<Stage | "total", number>; average_rating: string | null;
  rating_distribution: { label: string; count: number }[]; by_department: Group[]; by_branch: Group[];
}

export default function AppraisalsPage() {
  const canCycles = useAnyPermission("performance.manage_cycles", "settings.edit");
  const canTemplates = useAnyPermission("performance.manage_templates", "settings.edit");
  const canReports = useAnyPermission("performance.view_reports", "settings.edit");
  const [tab, setTab] = useState<Tab>("overview");
  const { data: cycles, refetch: refetchCycles, status, error } = useFetch<Cycle[]>(API.appraisals.cycles);

  if (status === 403) return <div className="card card-body"><div className="alert alert-error">{error}</div></div>;

  const tabBtn = (id: Tab, icon: string, label: string) => (
    <button className={`tab${tab === id ? " active" : ""}`} onClick={() => setTab(id)}>
      <i className={`ti ${icon}`} style={{ marginRight: 5 }} />{label}
    </button>
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">Appraisals</div>
          <div className="page-sub">Appraisal cycles, review templates, employee appraisals and ratings.</div>
        </div>
      </div>
      <div className="tabs">
        {tabBtn("overview", "ti-layout-dashboard", "Overview")}
        {tabBtn("cycles", "ti-calendar-stats", "Appraisal Cycles")}
        {tabBtn("templates", "ti-template", "Review Templates")}
        {tabBtn("appraisals", "ti-users", "Employee Appraisals")}
        {canReports && tabBtn("reports", "ti-report-analytics", "Reports")}
      </div>
      {tab === "overview" && <Overview cycles={cycles ?? []} />}
      {error && tab === "cycles" && <LoadError what="appraisal cycles" error={error} onRetry={refetchCycles} />}
      {tab === "cycles" && <CyclesPanel cycles={cycles ?? []} canManage={canCycles} canTemplates={canTemplates}
                                        onChanged={refetchCycles} />}
      {tab === "templates" && <TemplatesPanel canManage={canTemplates} />}
      {tab === "appraisals" && <AppraisalsPanel cycles={cycles ?? []} />}
      {tab === "reports" && canReports && <ReportsPanel cycles={cycles ?? []} />}
    </div>
  );
}

function CycleFilter({ cycles, value, onChange }: { cycles: Cycle[]; value: string; onChange: (v: string) => void }) {
  return (
    <select className="field-input field-select" style={{ maxWidth: 220 }} value={value} onChange={e => onChange(e.target.value)} aria-label="Cycle">
      <option value="">All cycles</option>
      {cycles.filter(c => c.status !== "draft").map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
    </select>
  );
}

function Overview({ cycles }: { cycles: Cycle[] }) {
  const [cycle, setCycle] = useState("");
  const { data: d } = useFetch<Dashboard>(`${API.appraisals.dashboard}${cycle ? `?cycle=${cycle}` : ""}`);
  if (!d) return null;
  const s = d.stages;
  return (
    <>
      <div style={{ marginBottom: 12 }}><CycleFilter cycles={cycles} value={cycle} onChange={setCycle} /></div>
      <StatGrid>
        <Stat label="Active cycles" value={d.active_cycles} icon="ti-calendar-stats" />
        <Stat label="Employees in appraisal" value={s.total - s.cancelled} icon="ti-users" />
        <Stat label="Pending self-reviews" value={s.self_review} icon="ti-user-edit" tone="#d97706" />
        <Stat label="Pending manager reviews" value={s.manager_review} icon="ti-user-check" tone="#d97706" />
        <Stat label="Pending final reviews" value={s.final_review} icon="ti-gavel" tone="#d97706" />
        <Stat label="Completed" value={s.finalized + s.acknowledged} icon="ti-circle-check" tone="var(--success, #16a34a)" />
        <Stat label="Average rating" value={d.average_rating ? Number(d.average_rating) : "—"} icon="ti-star" />
      </StatGrid>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12 }}>
        <div className="card card-body">
          <div style={{ fontWeight: 600, marginBottom: 8 }}>Rating distribution</div>
          <Table head={["Rating", "Employees"]} empty={d.rating_distribution.length ? false : "No finalized appraisals yet."}>
            {d.rating_distribution.map(r => <tr key={r.label} style={rowStyle}><Td>{r.label}</Td><Td>{r.count}</Td></tr>)}
          </Table>
        </div>
        {([["By department", d.by_department], ["By branch", d.by_branch]] as const).map(([title, rows]) => (
          <div key={title} className="card card-body">
            <div style={{ fontWeight: 600, marginBottom: 8 }}>{title}</div>
            <Table head={["Name", "Finalized", "Average"]} empty={rows.length ? false : "No finalized appraisals yet."}>
              {rows.map(r => <tr key={r.name} style={rowStyle}><Td>{r.name}</Td><Td>{r.count}</Td><Td>{r.average ? Number(r.average) : "—"}</Td></tr>)}
            </Table>
          </div>
        ))}
      </div>
    </>
  );
}

function CyclesPanel({ cycles, canManage, canTemplates, onChanged }: {
  cycles: Cycle[]; canManage: boolean; canTemplates: boolean; onChanged: () => void;
}) {
  const { showToast } = useToast();
  const tpl = useFetch<Template[]>(canManage ? API.appraisals.templates : null);
  const templates = tpl.data;
  const sc = useFetch<Scale[]>(canManage && canTemplates ? API.appraisals.scales : null);
  const [editing, setEditing] = useState<Cycle | "new" | null>(null);
  const [guide, setGuide] = useState(false);
  const [createdTpl, setCreatedTpl] = useState<Template | null>(null);
  const flow = useNewTemplateFlow({
    scales: sc.data, loading: sc.loading, error: sc.error, reload: sc.refetch,
    onCreated: t => { tpl.refetch(); setCreatedTpl(t ?? null); setEditing("new"); },
  });

  // A draft cycle may be saved without a template; launching needs an active one — say so up front.
  function newCycle() {
    setCreatedTpl(null);
    if (tpl.error || (templates && !templates.some(t => t.is_active))) setGuide(true);
    else setEditing("new");
  }
  const draftAnyway = () => { setGuide(false); setEditing("new"); };
  const [preview, setPreview] = useState<Cycle | null>(null);
  const [cancelling, setCancelling] = useState<Cycle | null>(null);
  const [busy, setBusy] = useState(false);

  async function action(c: Cycle, a: "launch" | "close" | "cancel", body = {}) {
    setBusy(true);
    try {
      const r = await clientApi.post(API.appraisals.cycleAction(c.id, a), body);
      showToast(r.data?.message ?? "Done.", "success");
      onChanged();
      setPreview(null);
      setCancelling(null);
    } catch (e) {
      showToast(apiError(e, "Could not complete the action."), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card card-body">
      {canManage && (
        <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
          <button className="btn btn-filled" onClick={newCycle}><i className="ti ti-plus" /> New Cycle</button>
        </div>
      )}
      <Table head={["Cycle", "Period", "Template", "Progress", "Status", ""]} empty={cycles.length ? false : "No appraisal cycles yet."}>
        {cycles.map(c => {
          const n = c.counts;
          const done = n ? n.finalized + n.acknowledged : 0;
          return (
            <tr key={c.id} style={rowStyle}>
              <Td><div style={{ fontWeight: 600 }}>{c.name}</div>
                <div className="text-[11px] text-[var(--on-variant)]">{CYCLE_TYPE_LABEL[c.cycle_type]}{c.branches.length ? ` · ${c.branches.join(", ")}` : ""}</div></Td>
              <Td>{fmtDate(c.period_start)} – {fmtDate(c.period_end)}</Td>
              <Td>{c.template_name || "—"}</Td>
              <Td>{n && n.total ? `${done} / ${n.total - n.cancelled} completed` : "—"}</Td>
              <Td><span className={`badge ${c.status === "active" ? "badge-success" : c.status === "draft" ? "badge-warn" : "badge-neutral"}`}>{CYCLE_STATUS_LABEL[c.status]}</span></Td>
              <Td style={{ whiteSpace: "nowrap", textAlign: "right" }}>
                {canManage && (c.status === "draft" || c.status === "active") && (
                  <button className="btn btn-ghost btn-sm" onClick={() => setEditing(c)}>Edit</button>)}
                {canManage && c.status === "draft" && <button className="btn btn-outline btn-sm" onClick={() => setPreview(c)}>Launch</button>}
                {canManage && c.status === "active" && (
                  <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => { if (confirm(`Close "${c.name}"?`)) action(c, "close"); }}>Close</button>)}
                {canManage && (c.status === "draft" || c.status === "active") && (
                  <button className="btn btn-ghost btn-sm" onClick={() => setCancelling(c)}>Cancel</button>)}
              </Td>
            </tr>
          );
        })}
      </Table>
      {editing && <CycleModal cycle={editing === "new" ? undefined : editing}
                              templates={createdTpl && !(templates ?? []).some(t => t.id === createdTpl.id)
                                ? [...(templates ?? []), createdTpl] : templates ?? []}
                              initialTemplate={editing === "new" ? createdTpl?.id ?? "" : ""}
                              onClose={() => setEditing(null)} onSaved={() => { setEditing(null); onChanged(); }} />}
      {guide && (tpl.error ? (
        <GuideModal title="Review templates unavailable" onClose={() => setGuide(false)}
                    actions={<>
                      <button className="btn btn-outline" onClick={draftAnyway}>Save a draft anyway</button>
                      <button className="btn btn-filled" onClick={() => { tpl.refetch(); setGuide(false); }}>Retry</button>
                    </>}>
          The review templates couldn&apos;t be loaded: {tpl.error}
        </GuideModal>
      ) : (
        <GuideModal title="No active review template" onClose={() => setGuide(false)}
                    actions={<>
                      <button className="btn btn-outline" onClick={draftAnyway}>Save a draft without a template</button>
                      {canTemplates && <button className="btn btn-filled" onClick={() => { setGuide(false); flow.start(); }}>
                        <i className="ti ti-plus" /> Create Review Template</button>}
                    </>}>
          A cycle can only be launched with an active review template. You can save it as a draft now and choose
          the template later{canTemplates
            ? ", or create the template first."
            : ". Ask someone who manages review templates to create one."}
        </GuideModal>
      ))}
      {flow.elements}
      {preview && <LaunchModal cycle={preview} busy={busy} onClose={() => setPreview(null)} onLaunch={() => action(preview, "launch")} />}
      {cancelling && <CancelModal cycle={cancelling} busy={busy} onClose={() => setCancelling(null)} onCancel={reason => action(cancelling, "cancel", { reason })} />}
    </div>
  );
}

function LaunchModal({ cycle, busy, onClose, onLaunch }: { cycle: Cycle; busy: boolean; onClose: () => void; onLaunch: () => void }) {
  const { data, loading, error } = useFetch<{ count: number; employees: (Person & { manager: Person | null; reporting_approver: Person | null })[] }>(
    API.appraisals.preview(cycle.id));
  const noManager = (data?.employees ?? []).filter(e => !e.manager).length;
  return (
    <Modal title={`Launch "${cycle.name}"`} onClose={onClose} size="lg" closeDisabled={busy}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={busy || !data?.count} onClick={onLaunch}>{busy ? "Launching…" : `Launch for ${data?.count ?? 0}`}</button></>}>
      {loading && <div className="text-[13px]">Loading eligible employees…</div>}
      {error && <div className="alert alert-error">{error}</div>}
      {data && (
        <>
          <p className="text-[13px] mb-16">
            {data.count} employee(s) will receive this appraisal. The template is frozen at launch; later template changes won&apos;t affect it.
            {noManager > 0 && <> <b>{noManager}</b> employee(s) have no reporting manager — HR will need to review them or assign a reviewer.</>}
          </p>
          <Table head={["Employee", "Manager", "Final reviewer"]}>
            {data.employees.map(e => (
              <tr key={e.id} style={rowStyle}>
                <Td>{e.name} <span className="text-[11px] text-[var(--on-variant)]">{e.employee_id}</span></Td>
                <Td>{e.manager?.name ?? <span className="badge badge-warn">None</span>}</Td>
                <Td>{cycle.final_reviewer === "none" ? "—" : cycle.final_reviewer === "hr" ? "HR" : e.reporting_approver?.name ?? "HR"}</Td>
              </tr>
            ))}
          </Table>
        </>
      )}
    </Modal>
  );
}

function CancelModal({ cycle, busy, onClose, onCancel }: { cycle: Cycle; busy: boolean; onClose: () => void; onCancel: (r: string) => void }) {
  const [reason, setReason] = useState("");
  return (
    <Modal title={`Cancel "${cycle.name}"`} onClose={onClose} maxWidth={480} closeDisabled={busy}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Back</button>
             <button className="btn btn-danger" disabled={busy || !reason.trim()} onClick={() => onCancel(reason)}>Cancel cycle</button></>}>
      <p className="text-[13px] mb-16">Appraisals that are not finalized will be marked cancelled. Records and history are kept.</p>
      <textarea className="field-input" rows={3} placeholder="Reason (required)" value={reason} onChange={e => setReason(e.target.value)} aria-label="Reason" />
    </Modal>
  );
}

function TemplatesPanel({ canManage }: { canManage: boolean }) {
  const { showToast } = useToast();
  const sc = useFetch<Scale[]>(API.appraisals.scales);
  const tp = useFetch<Template[]>(API.appraisals.templates);
  const { data: scales, refetch: refetchScales } = sc;
  const { data: templates, refetch } = tp;
  const [scaleEdit, setScaleEdit] = useState<Scale | null>(null);
  const [newScale, setNewScale] = useState(false);
  const [tplEdit, setTplEdit] = useState<string | null>(null);
  // New Template: opens the form, or explains the missing rating scale and offers to create it.
  const flow = useNewTemplateFlow({ scales, loading: sc.loading, error: sc.error, reload: refetchScales,
                                    onCreated: () => refetch() });
  const delScale = useSetupDelete("scale", refetchScales);
  // A template's scale can change after a template is deleted (it may become deletable): refresh both.
  const delTemplate = useSetupDelete("template", () => { refetch(); refetchScales(); });
  // Empty-list text only when the list really loaded; a failure is shown separately (LoadError).
  const emptyText = (f: typeof sc | typeof tp, text: string) =>
    f.error ? false : f.loading && !f.data ? "Loading…" : f.data?.length ? false : text;

  async function duplicate(t: Template) {
    try {
      await clientApi.post(API.appraisals.duplicate(t.id));
      showToast("Template copied (inactive).", "success");
      refetch();
    } catch (e) {
      showToast(apiError(e, "Could not copy the template."), "error");
    }
  }

  return (
    <div style={{ display: "grid", gap: 12 }}>
      <div className="card card-body">
        <div style={{ display: "flex", alignItems: "center", marginBottom: 8 }}>
          <div style={{ fontWeight: 600 }}>Review templates</div>
          <div style={{ flex: 1 }} />
          {canManage && <button className="btn btn-filled btn-sm" onClick={flow.start}><i className="ti ti-plus" /> New Template</button>}
        </div>
        {tp.error && <LoadError what="review templates" error={tp.error} onRetry={refetch} />}
        <Table head={["Template", "Rating scale", "Sections", "Status", ""]} empty={emptyText(tp, "No templates yet.")}>
          {(templates ?? []).map(t => (
            <tr key={t.id} style={rowStyle}>
              <Td><b>{t.name}</b><div className="text-[11px] text-[var(--on-variant)]">{t.description}</div></Td>
              <Td>{t.rating_scale_name}</Td><Td>{t.section_count}</Td>
              <Td><span className={`badge ${t.is_active ? "badge-success" : "badge-neutral"}`}>{t.is_active ? "Active" : "Inactive"}</span></Td>
              <Td style={{ textAlign: "right", whiteSpace: "nowrap" }}>
                {canManage && <><button className="btn btn-ghost btn-sm" onClick={() => setTplEdit(t.id)}>Edit</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => duplicate(t)}>Copy</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => delTemplate.remove(t)}
                          aria-label={`Delete ${t.name}`}><i className="ti ti-trash" /> Delete</button></>}
              </Td>
            </tr>
          ))}
        </Table>
      </div>
      <div className="card card-body">
        <div style={{ display: "flex", alignItems: "center", marginBottom: 8 }}>
          <div style={{ fontWeight: 600 }}>Rating scales</div>
          <div style={{ flex: 1 }} />
          {canManage && <button className="btn btn-outline btn-sm" onClick={() => setNewScale(true)}><i className="ti ti-plus" /> New Scale</button>}
        </div>
        {sc.error && <LoadError what="rating scales" error={sc.error} onRetry={refetchScales} />}
        <Table head={["Scale", "Range", "Labels", "Status", ""]} empty={emptyText(sc, "No rating scales yet.")}>
          {(scales ?? []).map(s => (
            <tr key={s.id} style={rowStyle}>
              <Td><b>{s.name}</b></Td><Td>{Number(s.min_value)} – {Number(s.max_value)}</Td>
              <Td>{s.bands.map(b => b.label).join(", ")}</Td>
              <Td><span className={`badge ${s.is_active ? "badge-success" : "badge-neutral"}`}>{s.is_active ? "Active" : "Inactive"}</span></Td>
              <Td style={{ textAlign: "right", whiteSpace: "nowrap" }}>{canManage && <>
                <button className="btn btn-ghost btn-sm" onClick={() => setScaleEdit(s)}>Edit</button>
                <button className="btn btn-ghost btn-sm" onClick={() => delScale.remove(s)}
                        aria-label={`Delete ${s.name}`}><i className="ti ti-trash" /> Delete</button></>}</Td>
            </tr>
          ))}
        </Table>
      </div>
      {(scaleEdit || newScale) && <ScaleModal scale={scaleEdit ?? undefined}
                                              onClose={() => { setScaleEdit(null); setNewScale(false); }}
                                              onSaved={() => { setScaleEdit(null); setNewScale(false); refetchScales(); refetch(); }} />}
      {tplEdit && <TemplateModal templateId={tplEdit} scales={scales ?? []}
                                 onClose={() => setTplEdit(null)} onSaved={() => { setTplEdit(null); refetch(); }} />}
      {flow.elements}
      {delScale.elements}
      {delTemplate.elements}
    </div>
  );
}

function AppraisalsPanel({ cycles }: { cycles: Cycle[] }) {
  const router = useRouter();
  const [f, setF] = useState({ cycle: "", stage: "", search: "" });
  const [page, setPage] = useState(1);
  const q = new URLSearchParams({ page: String(page), ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) });
  const { data, loading, error } = useFetch<Page<AppraisalRow>>(`${API.appraisals.records}?${q}`);
  const upd = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPage(1); };
  return (
    <div className="card card-body">
      <div style={{ display: "flex", gap: 10, marginBottom: 12, flexWrap: "wrap" }}>
        <CycleFilter cycles={cycles} value={f.cycle} onChange={v => upd("cycle", v)} />
        <select className="field-input field-select" style={{ maxWidth: 200 }} value={f.stage} onChange={e => upd("stage", e.target.value)} aria-label="Stage">
          <option value="">All stages</option>
          {(Object.keys(STAGE_LABEL) as Stage[]).map(s => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}
        </select>
        <input className="field-input" style={{ maxWidth: 240 }} placeholder="Search employee" value={f.search} onChange={e => upd("search", e.target.value)} aria-label="Search employee" />
      </div>
      {loading && <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>}
      {error && <div className="alert alert-error">{error}</div>}
      {data && <AppraisalTable rows={data.results} onOpen={r => router.push(`/dashboard/my-appraisals/${r.id}`)} />}
      {data && <Pager page={data.page} count={data.count} size={data.page_size} onPage={setPage} />}
    </div>
  );
}

function ReportsPanel({ cycles }: { cycles: Cycle[] }) {
  const { showToast } = useToast();
  const [f, setF] = useState({ cycle: "", stage: "", department: "", branch: "" });
  const query = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const { data: rows, loading } = useFetch<AppraisalRow[]>(`${API.appraisals.reports}${query ? `?${query}` : ""}`);
  const [exporting, setExporting] = useState(false);
  const router = useRouter();

  async function exportCsv() {
    setExporting(true);
    try {
      await downloadCsv(clientApi.get, `${API.appraisals.reports}?${query}${query ? "&" : ""}export=csv`, "appraisal-report.csv");
    } catch (e) {
      showToast(apiError(e, "Export failed."), "error");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="card card-body">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10, marginBottom: 12 }}>
        <CycleFilter cycles={cycles} value={f.cycle} onChange={v => setF({ ...f, cycle: v })} />
        <select className="field-input field-select" value={f.stage} onChange={e => setF({ ...f, stage: e.target.value })} aria-label="Stage">
          <option value="">All stages</option>
          {(Object.keys(STAGE_LABEL) as Stage[]).map(s => <option key={s} value={s}>{STAGE_LABEL[s]}</option>)}
        </select>
        <input className="field-input" placeholder="Department" value={f.department} onChange={e => setF({ ...f, department: e.target.value })} aria-label="Department" />
        <input className="field-input" placeholder="Branch" value={f.branch} onChange={e => setF({ ...f, branch: e.target.value })} aria-label="Branch" />
        <button className="btn btn-outline" onClick={exportCsv} disabled={exporting}><i className="ti ti-download" /> {exporting ? "Exporting…" : "Export"}</button>
      </div>
      {loading && <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>}
      {rows && <AppraisalTable rows={rows} onOpen={r => router.push(`/dashboard/my-appraisals/${r.id}`)} />}
    </div>
  );
}
