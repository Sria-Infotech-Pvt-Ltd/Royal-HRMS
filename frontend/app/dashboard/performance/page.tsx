"use client";

// Performance Management — HR / admin area (module 'performance').

import { useState } from "react";
import { API } from "@/lib/api/endpoints";
import { useFetch } from "@/hooks/useFetch";
import { useAnyPermission } from "@/hooks/usePermission";
import { useHasModule } from "@/lib/modulesContext";
import clientApi from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import {
  GOAL_STATUS_LABEL, apiError, downloadCsv, type Feedback, type Goal, type GoalStats, type GoalStatus, type Page,
  type PerfSettings,
} from "@/lib/performance";
import {
  FeedbackList, GiveFeedbackModal, GoalDetailModal, GoalFormModal, GoalTable, Pager, Stat, StatGrid, Table, Td, rowStyle,
} from "./_components/PerfUI";

type Tab = "overview" | "goals" | "feedback" | "reports" | "settings";
interface Group { name: string; goals: number; average_progress: string }
interface Dashboard extends GoalStats { by_department: Group[]; by_branch: Group[]; feedback_count: number }

export default function PerformancePage() {
  const canGoals = useAnyPermission("performance.manage_goals", "settings.edit");
  const canFeedback = useAnyPermission("performance.manage_feedback", "settings.edit");
  const canReports = useAnyPermission("performance.view_reports", "settings.edit");
  const canSettings = useAnyPermission("performance.manage_cycles", "settings.edit");
  const appraisalsOn = useHasModule("appraisal");
  const [tab, setTab] = useState<Tab>("overview");
  const { data: dash, error, status, refetch } = useFetch<Dashboard>(API.performance.dashboard);
  const { data: cycles } = useFetch<{ id: string; name: string; status: string }[]>(
    appraisalsOn && canGoals ? `${API.appraisals.cycles}` : null);
  const openCycles = (cycles ?? []).filter(c => c.status === "draft" || c.status === "active");

  if (status === 403) {
    return <div className="card card-body"><div className="alert alert-error">{error}</div></div>;
  }

  const tabBtn = (id: Tab, icon: string, label: string) => (
    <button className={`tab${tab === id ? " active" : ""}`} onClick={() => setTab(id)}>
      <i className={`ti ${icon}`} style={{ marginRight: 5 }} />{label}
    </button>
  );

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="page-title">Performance</div>
          <div className="page-sub">Employee goals, progress and performance feedback.</div>
        </div>
      </div>

      <div className="tabs">
        {tabBtn("overview", "ti-layout-dashboard", "Overview")}
        {tabBtn("goals", "ti-target-arrow", "Goals")}
        {tabBtn("feedback", "ti-message-2", "Feedback")}
        {canReports && tabBtn("reports", "ti-report-analytics", "Reports")}
        {canSettings && tabBtn("settings", "ti-adjustments", "Settings")}
      </div>

      {tab === "overview" && dash && <Overview dash={dash} />}
      {tab === "goals" && <GoalsPanel canAssign={canGoals} cycles={openCycles} onChanged={refetch} />}
      {tab === "feedback" && <FeedbackPanel canGive={canFeedback} />}
      {tab === "reports" && canReports && <ReportsPanel />}
      {tab === "settings" && canSettings && <SettingsPanel />}
    </div>
  );
}

function Overview({ dash }: { dash: Dashboard }) {
  const s = dash.by_status;
  return (
    <>
      <StatGrid>
        <Stat label="Goals" value={dash.total} icon="ti-target-arrow" />
        <Stat label="Completed" value={`${s.completed} (${dash.completion_percent}%)`} icon="ti-circle-check" tone="var(--success, #16a34a)" />
        <Stat label="In progress" value={s.in_progress} icon="ti-progress" />
        <Stat label="Not started" value={s.not_started} icon="ti-clock" />
        <Stat label="Overdue" value={s.overdue} icon="ti-alarm" tone="#d97706" />
        <Stat label="Average progress" value={`${Number(dash.average_progress)}%`} icon="ti-chart-line" />
        <Stat label="Feedback shared" value={dash.feedback_count} icon="ti-message-2" />
      </StatGrid>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 12 }}>
        {([["By department", dash.by_department], ["By branch", dash.by_branch]] as const).map(([title, rows]) => (
          <div key={title} className="card card-body">
            <div style={{ fontWeight: 600, marginBottom: 8 }}>{title}</div>
            <Table head={["Name", "Goals", "Avg progress"]} empty={rows.length ? false : "No goals yet."}>
              {rows.map(r => <tr key={r.name} style={rowStyle}><Td>{r.name}</Td><Td>{r.goals}</Td><Td>{Number(r.average_progress)}%</Td></tr>)}
            </Table>
          </div>
        ))}
      </div>
    </>
  );
}

function GoalsPanel({ canAssign, cycles, onChanged }: { canAssign: boolean; cycles: { id: string; name: string }[]; onChanged: () => void }) {
  const [f, setF] = useState({ search: "", status: "" });
  const [page, setPage] = useState(1);
  const [assigning, setAssigning] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const q = new URLSearchParams({ page: String(page), ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)) });
  const { data, loading, error, refetch } = useFetch<Page<Goal>>(`${API.performance.goals}?${q}`);
  const changed = () => { refetch(); onChanged(); };

  return (
    <div className="card card-body">
      <div style={{ display: "flex", gap: 10, marginBottom: 12, flexWrap: "wrap", alignItems: "center" }}>
        <input className="field-input" style={{ maxWidth: 260 }} placeholder="Search employee" value={f.search}
               onChange={e => { setF({ ...f, search: e.target.value }); setPage(1); }} aria-label="Search employee" />
        <select className="field-input field-select" style={{ maxWidth: 180 }} value={f.status} aria-label="Status"
                onChange={e => { setF({ ...f, status: e.target.value }); setPage(1); }}>
          <option value="">All statuses</option>
          {(Object.keys(GOAL_STATUS_LABEL) as GoalStatus[]).map(s => <option key={s} value={s}>{GOAL_STATUS_LABEL[s]}</option>)}
        </select>
        <div style={{ flex: 1 }} />
        {canAssign && <button className="btn btn-filled" onClick={() => setAssigning(true)}><i className="ti ti-plus" /> Assign Goal</button>}
      </div>
      {loading && <div className="text-[13px] text-[var(--on-variant)]">Loading goals…</div>}
      {error && <div className="alert alert-error">{error}</div>}
      {data && <GoalTable goals={data.results} showEmployee onOpen={g => setOpen(g.id)} />}
      {data && <Pager page={data.page} count={data.count} size={data.page_size} onPage={setPage} />}
      {assigning && <GoalFormModal cycles={cycles} onClose={() => setAssigning(false)} onSaved={() => { setAssigning(false); changed(); }} />}
      {open && <GoalDetailModal goalId={open} cycles={cycles} onClose={() => setOpen(null)} onChanged={changed} />}
    </div>
  );
}

function FeedbackPanel({ canGive }: { canGive: boolean }) {
  const [page, setPage] = useState(1);
  const [giving, setGiving] = useState(false);
  const [search, setSearch] = useState("");
  const { data, refetch } = useFetch<Page<Feedback>>(
    `${API.performance.feedback}?scope=all&page=${page}${search ? `&search=${encodeURIComponent(search)}` : ""}`);
  return (
    <div className="card card-body">
      <div style={{ display: "flex", gap: 10, marginBottom: 12, flexWrap: "wrap" }}>
        <input className="field-input" style={{ maxWidth: 260 }} placeholder="Search employee" value={search}
               onChange={e => { setSearch(e.target.value); setPage(1); }} aria-label="Search employee" />
        <div style={{ flex: 1 }} />
        {canGive && <button className="btn btn-filled" onClick={() => setGiving(true)}><i className="ti ti-message-plus" /> Give Feedback</button>}
      </div>
      {data && <FeedbackList items={data.results} showRecipient />}
      {data && <Pager page={data.page} count={data.count} size={data.page_size} onPage={setPage} />}
      {giving && <GiveFeedbackModal onClose={() => setGiving(false)} onSaved={() => { setGiving(false); refetch(); }} />}
    </div>
  );
}

function ReportsPanel() {
  const { showToast } = useToast();
  const [f, setF] = useState({ status: "", department: "", branch: "", search: "" });
  const query = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const { data: rows, loading } = useFetch<Goal[]>(`${API.performance.reports}${query ? `?${query}` : ""}`);
  const [exporting, setExporting] = useState(false);

  async function exportCsv() {
    setExporting(true);
    try {
      await downloadCsv(clientApi.get, `${API.performance.reports}?${query}${query ? "&" : ""}export=csv`, "goals-report.csv");
    } catch (e) {
      showToast(apiError(e, "Export failed."), "error");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="card card-body">
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10, marginBottom: 12 }}>
        <input className="field-input" placeholder="Search employee" value={f.search} onChange={e => setF({ ...f, search: e.target.value })} aria-label="Search employee" />
        <select className="field-input field-select" value={f.status} onChange={e => setF({ ...f, status: e.target.value })} aria-label="Status">
          <option value="">All statuses</option>
          {(Object.keys(GOAL_STATUS_LABEL) as GoalStatus[]).map(s => <option key={s} value={s}>{GOAL_STATUS_LABEL[s]}</option>)}
        </select>
        <input className="field-input" placeholder="Department" value={f.department} onChange={e => setF({ ...f, department: e.target.value })} aria-label="Department" />
        <input className="field-input" placeholder="Branch" value={f.branch} onChange={e => setF({ ...f, branch: e.target.value })} aria-label="Branch" />
        <button className="btn btn-outline" onClick={exportCsv} disabled={exporting}><i className="ti ti-download" /> {exporting ? "Exporting…" : "Export"}</button>
      </div>
      {loading && <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>}
      {rows && <GoalTable goals={rows} showEmployee onOpen={() => {}} />}
    </div>
  );
}

function SettingsPanel() {
  const { showToast } = useToast();
  const { data, refetch } = useFetch<PerfSettings & { updated_by: { name: string } | null; updated_at: string | null }>(API.performance.settings);
  const [f, setF] = useState<PerfSettings | null>(null);
  const [saving, setSaving] = useState(false);
  const v = f ?? data;
  if (!v) return null;

  async function save() {
    setSaving(true);
    try {
      await clientApi.patch(API.performance.settings, v);
      showToast("Settings saved.", "success");
      setF(null);
      refetch();
    } catch (e) {
      showToast(apiError(e, "Could not save the settings."), "error");
    } finally {
      setSaving(false);
    }
  }

  const field = (k: keyof PerfSettings, label: string, help: string) => (
    <div className="field-group">
      <label className="field-label" htmlFor={`ps-${k}`}>{label}</label>
      <input id={`ps-${k}`} type="number" min={100} step="0.01" className="field-input" value={v[k]}
             onChange={e => setF({ ...v, [k]: e.target.value })} />
      <div className="text-[11px] text-[var(--on-variant)]" style={{ marginTop: 4 }}>{help}</div>
    </div>
  );

  return (
    <div className="card card-body" style={{ maxWidth: 760 }}>
      <div style={{ fontWeight: 600 }}>Goal achievement thresholds (company default)</div>
      <div className="text-[12px] text-[var(--on-variant)]" style={{ margin: "4px 0 12px" }}>
        Percentages of a goal&apos;s target. Goals outside an appraisal cycle use these; each appraisal cycle can override them.
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
        {field("review_threshold", "Review threshold %", "Above this, supporting comments or evidence are required.")}
        {field("upper_limit", "Upper achievement limit %", "Values above this are refused as likely mistakes.")}
        {field("scoring_cap", "Counted in appraisal up to %", "The most achievement that counts towards ratings.")}
      </div>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginTop: 14 }}>
        <span className="text-[11px] text-[var(--on-variant)]" style={{ flex: 1 }}>
          {data?.updated_at ? `Last changed ${new Date(data.updated_at).toLocaleString()}${data.updated_by ? ` by ${data.updated_by.name}` : ""}` : "Using the default values."}
        </span>
        <button className="btn btn-filled" disabled={saving || !f} onClick={save}>{saving ? "Saving…" : "Save"}</button>
      </div>
    </div>
  );
}
