"use client";

// Appraisal Cycles setup: rating scales, review templates and cycle forms (HR / admin).

import { useEffect, useState, type ReactNode } from "react";
import Modal from "@/components/Modal";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import { useToast } from "@/components/ToastProvider";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import { useFetch } from "@/hooks/useFetch";
import { useHasModule } from "@/lib/modulesContext";
import {
  CYCLE_TYPE_LABEL, FINAL_REVIEWER_LABEL, QUESTION_TYPE_LABEL, STAGE_LABEL, apiError, fmtDate, stageBadge, total,
  type AppraisalRow, type Band, type Cycle, type Question, type QuestionType, type Scale, type Section, type Template,
} from "@/lib/performance";
import { Table, Td, rowStyle } from "../../performance/_components/PerfUI";

function Field({ label, id, children }: { label: string; id: string; children: ReactNode }) {
  return <div className="field-group"><label className="field-label" htmlFor={id}>{label}</label>{children}</div>;
}

function useSave() {
  const { showToast } = useToast();
  const [saving, setSaving] = useState(false);
  /** `done` receives the saved record (the API's `data`), e.g. a newly created scale. */
  async function save(fn: () => Promise<unknown>, ok: string, done: (saved?: unknown) => void) {
    setSaving(true);
    try {
      const res = await fn();
      showToast(ok, "success");
      done((res as { data?: { data?: unknown } } | undefined)?.data?.data);
    } catch (e) {
      showToast(apiError(e, "Could not save."), "error");
    } finally {
      setSaving(false);
    }
  }
  return { saving, save };
}

// ── Rating scales ───────────────────────────────────────────────────────────

// Default ranges: 100% goal achievement = Meets Expectations (all editable).
const DEFAULT_BANDS: Band[] = [
  { label: "Unsatisfactory", min: "1", max: "1.49", achievement_from: "0" },
  { label: "Needs Improvement", min: "1.5", max: "2.49", achievement_from: "60" },
  { label: "Meets Expectations", min: "2.5", max: "3.49", achievement_from: "90" },
  { label: "Exceeds Expectations", min: "3.5", max: "4.49", achievement_from: "100.01" },
  { label: "Outstanding", min: "4.5", max: "5", achievement_from: "120" },
];

export function ScaleModal({ scale, onClose, onSaved }: {
  scale?: Scale; onClose: () => void; onSaved: (saved?: Scale) => void;
}) {
  const [f, setF] = useState({ name: scale?.name ?? "", min_value: scale?.min_value ?? "1", max_value: scale?.max_value ?? "5",
                               is_active: scale?.is_active ?? true });
  const [bands, setBands] = useState<Band[]>(scale?.bands ?? DEFAULT_BANDS);
  const { saving, save } = useSave();
  const setBand = (i: number, k: keyof Band, v: string) => setBands(bands.map((b, j) => j === i ? { ...b, [k]: v } : b));

  return (
    <Modal title={scale ? "Edit Rating Scale" : "New Rating Scale"} onClose={onClose} size="lg" closeDisabled={saving}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={saving} onClick={() => save(
               () => scale ? clientApi.patch(API.appraisals.scale(scale.id), { ...f, bands })
                           : clientApi.post(API.appraisals.scales, { ...f, bands }), "Rating scale saved.",
               saved => onSaved(saved as Scale | undefined))}>Save</button></>}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 12 }}>
        <Field label="Name *" id="sc-name"><input id="sc-name" className="field-input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Lowest rating" id="sc-min"><input id="sc-min" type="number" className="field-input" value={f.min_value} onChange={e => setF({ ...f, min_value: e.target.value })} /></Field>
        <Field label="Highest rating" id="sc-max"><input id="sc-max" type="number" className="field-input" value={f.max_value} onChange={e => setF({ ...f, max_value: e.target.value })} /></Field>
      </div>
      <div className="field-label" style={{ marginTop: 14 }}>Rating labels</div>
      <div className="text-[11px] text-[var(--on-variant)]">
        Score range of each label, and the goal achievement % from which a goal earns it (needed when goals count in a
        cycle; leave all empty otherwise).
      </div>
      <div className="text-[11px] text-[var(--on-variant)]" style={{ display: "grid", gridTemplateColumns: "2fr 1fr 1fr 1fr auto", gap: 8, marginTop: 6 }}>
        <span>Label</span><span>Score from</span><span>Score to</span><span>Goal achievement from %</span><span />
      </div>
      {bands.map((b, i) => (
        <div key={i} style={{ display: "grid", gridTemplateColumns: "2fr 1fr 1fr 1fr auto", gap: 8, marginTop: 6 }}>
          <input className="field-input" value={b.label} onChange={e => setBand(i, "label", e.target.value)} aria-label="Label" />
          <input className="field-input" type="number" step="0.01" value={b.min} onChange={e => setBand(i, "min", e.target.value)} aria-label="Score from" />
          <input className="field-input" type="number" step="0.01" value={b.max} onChange={e => setBand(i, "max", e.target.value)} aria-label="Score to" />
          <input className="field-input" type="number" step="0.01" value={b.achievement_from ?? ""} onChange={e => setBand(i, "achievement_from", e.target.value)} aria-label="Goal achievement from %" />
          <button className="btn btn-ghost btn-sm" onClick={() => setBands(bands.filter((_, j) => j !== i))} aria-label="Remove label"><i className="ti ti-trash" /></button>
        </div>
      ))}
      <button className="btn btn-ghost btn-sm" style={{ marginTop: 8 }} onClick={() => setBands([...bands, { label: "", min: "", max: "", achievement_from: "" }])}>
        <i className="ti ti-plus" /> Add label
      </button>
      <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 13, marginTop: 12 }}>
        <input type="checkbox" checked={f.is_active} onChange={e => setF({ ...f, is_active: e.target.checked })} /> Active
      </label>
    </Modal>
  );
}

// ── Templates ───────────────────────────────────────────────────────────────

const blankQuestion = (): Question => ({ key: "", text: "", type: "rating", weightage: "100", mandatory: true });
const blankSection = (): Section => ({ key: "", title: "", weightage: "100", questions: [blankQuestion()] });

export function TemplateModal({ templateId, scales, initialScale = "", onClose, onSaved }: {
  templateId?: string; scales: Scale[];
  /** Preselected rating scale for a new template (e.g. the scale just created). */
  initialScale?: string;
  onClose: () => void; onSaved: (saved?: Template) => void;
}) {
  const { data: existing } = useFetch<Template>(templateId ? API.appraisals.template(templateId) : null);
  const [f, setF] = useState({ name: "", description: "", rating_scale: initialScale, is_active: true });
  const [sections, setSections] = useState<Section[]>([blankSection()]);
  const { saving, save } = useSave();

  useEffect(() => {
    if (!existing) return;
    setF({ name: existing.name, description: existing.description, rating_scale: existing.rating_scale, is_active: existing.is_active });
    setSections(existing.sections ?? []);
  }, [existing]);

  const setSection = (i: number, patch: Partial<Section>) => setSections(sections.map((s, j) => j === i ? { ...s, ...patch } : s));
  const setQuestion = (si: number, qi: number, patch: Partial<Question>) =>
    setSection(si, { questions: sections[si].questions.map((q, j) => j === qi ? { ...q, ...patch } : q) });
  const sectionTotal = total(sections.map(s => s.weightage));

  return (
    <Modal title={templateId ? "Edit Review Template" : "New Review Template"} onClose={onClose} size="xl" closeDisabled={saving}
           footer={<>
             <span className="text-[12px]" style={{ marginRight: "auto", color: sectionTotal === 100 ? "var(--on-variant)" : "#d97706" }}>
               Section weightage: {sectionTotal}% (must be 100%)
             </span>
             <button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={saving} onClick={() => save(
               () => templateId ? clientApi.patch(API.appraisals.template(templateId), { ...f, sections })
                                : clientApi.post(API.appraisals.templates, { ...f, sections }), "Template saved.",
               saved => onSaved(saved as Template | undefined))}>Save</button></>}>
      {!!existing?.used_by_cycles && (
        <div className="alert alert-info mb-16">Used by {existing.used_by_cycles} launched cycle(s). Changes apply to future cycles only.</div>
      )}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12 }}>
        <Field label="Name *" id="tp-name"><input id="tp-name" className="field-input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Rating scale *" id="tp-scale">
          <select id="tp-scale" className="field-input field-select" value={f.rating_scale} onChange={e => setF({ ...f, rating_scale: e.target.value })}>
            <option value="">Select</option>
            {scales.filter(s => s.is_active || s.id === f.rating_scale).map(s => <option key={s.id} value={s.id}>{s.name} ({Number(s.min_value)}–{Number(s.max_value)})</option>)}
          </select>
        </Field>
      </div>
      <div className="field-group" style={{ marginTop: 10 }}>
        <label className="field-label" htmlFor="tp-desc">Description</label>
        <textarea id="tp-desc" className="field-input" rows={2} value={f.description} onChange={e => setF({ ...f, description: e.target.value })} />
      </div>

      {sections.map((s, si) => {
        const qTotal = total(s.questions.filter(q => q.type !== "text").map(q => q.weightage));
        return (
          <div key={si} className="card card-body" style={{ marginTop: 12, padding: 12 }}>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 120px auto", gap: 8, alignItems: "end" }}>
              <Field label={`Section ${si + 1} *`} id={`s-${si}`}><input id={`s-${si}`} className="field-input" value={s.title} onChange={e => setSection(si, { title: e.target.value })} /></Field>
              <Field label="Weightage %" id={`sw-${si}`}><input id={`sw-${si}`} type="number" className="field-input" value={s.weightage} onChange={e => setSection(si, { weightage: e.target.value })} /></Field>
              <button className="btn btn-ghost btn-sm" onClick={() => setSections(sections.filter((_, j) => j !== si))} aria-label="Remove section"><i className="ti ti-trash" /></button>
            </div>
            {s.questions.map((q, qi) => (
              <div key={qi} style={{ display: "grid", gridTemplateColumns: "minmax(160px, 3fr) minmax(110px, 1fr) 90px auto auto", gap: 8, marginTop: 8, alignItems: "center" }}>
                <input className="field-input" placeholder="Question" value={q.text} onChange={e => setQuestion(si, qi, { text: e.target.value })} aria-label="Question" />
                <select className="field-input field-select" value={q.type} onChange={e => setQuestion(si, qi, { type: e.target.value as QuestionType })} aria-label="Type">
                  {Object.entries(QUESTION_TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
                <input className="field-input" type="number" disabled={q.type === "text"} value={q.type === "text" ? "" : q.weightage}
                       placeholder="%" onChange={e => setQuestion(si, qi, { weightage: e.target.value })} aria-label="Question weightage" />
                <label className="text-[12px]" style={{ display: "flex", gap: 4, alignItems: "center" }}>
                  <input type="checkbox" checked={q.mandatory} onChange={e => setQuestion(si, qi, { mandatory: e.target.checked })} /> Required
                </label>
                <button className="btn btn-ghost btn-sm" onClick={() => setSection(si, { questions: s.questions.filter((_, j) => j !== qi) })} aria-label="Remove question"><i className="ti ti-x" /></button>
              </div>
            ))}
            <div style={{ display: "flex", justifyContent: "space-between", marginTop: 8, flexWrap: "wrap", gap: 8 }}>
              <button className="btn btn-ghost btn-sm" onClick={() => setSection(si, { questions: [...s.questions, blankQuestion()] })}><i className="ti ti-plus" /> Add question</button>
              <span className="text-[12px]" style={{ color: qTotal === 100 || !s.questions.some(q => q.type !== "text") ? "var(--on-variant)" : "#d97706" }}>
                Rated questions: {qTotal}% (must be 100%)
              </span>
            </div>
          </div>
        );
      })}
      <button className="btn btn-outline btn-sm" style={{ marginTop: 12 }} onClick={() => setSections([...sections, blankSection()])}><i className="ti ti-plus" /> Add section</button>
      <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 13, marginTop: 12 }}>
        <input type="checkbox" checked={f.is_active} onChange={e => setF({ ...f, is_active: e.target.checked })} /> Active
      </label>
    </Modal>
  );
}

// ── Guidance: prerequisites, load failures ──────────────────────────────────

/** A prerequisite / load-failure explanation with its next steps, so a button never does nothing. */
export function GuideModal({ title, children, actions, onClose }: {
  title: string; children: ReactNode; actions?: ReactNode; onClose: () => void;
}) {
  return (
    <Modal title={<span><i className="ti ti-info-circle" style={{ marginRight: 6 }} />{title}</span>} onClose={onClose}
           maxWidth="min(480px, 94vw)"
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>{actions}</>}>
      <div data-testid="setup-guide" style={{ fontSize: 14, lineHeight: 1.6, color: "var(--on-bg)" }}>{children}</div>
    </Modal>
  );
}

/** Text for a list that failed to load — kept apart from "no records yet". */
export function LoadError({ what, error, onRetry }: { what: string; error: string; onRetry: () => void }) {
  return (
    <div className="alert alert-error" role="alert" style={{ marginBottom: 8 }}>
      <i className="ti ti-alert-circle" /> Couldn&apos;t load {what}: {error}
      <button className="btn btn-ghost btn-sm" style={{ marginLeft: 8 }} onClick={onRetry}>Retry</button>
    </div>
  );
}

const activeOnly = <T extends { is_active: boolean }>(rows: T[] | null | undefined) => (rows ?? []).filter(r => r.is_active);
const withRecord = <T extends { id: string }>(rows: T[] | null | undefined, extra: T | null) =>
  extra && !(rows ?? []).some(r => r.id === extra.id) ? [...(rows ?? []), extra] : (rows ?? []);

/** New review template, including the prerequisite: with no active rating scale it explains that
 *  one is needed and offers to create it; the scale just created is then preselected. */
export function useNewTemplateFlow({ scales, loading, error, reload, onCreated }: {
  scales: Scale[] | null; loading: boolean; error: string | null; reload: () => void;
  /** After a template is saved (the list owner refreshes its list here). */
  onCreated: (t?: Template) => void;
}) {
  const [step, setStep] = useState<null | "guide" | "scale" | "template">(null);
  const [created, setCreated] = useState<Scale | null>(null);

  function start() {
    setCreated(null);
    setStep(!error && activeOnly(scales).length ? "template" : "guide");
  }

  const close = () => setStep(null);
  let elements: ReactNode = null;
  if (step === "guide") {
    elements = error ? (
      <GuideModal title="Rating scales unavailable" onClose={close}
                  actions={<button className="btn btn-filled" onClick={() => { reload(); close(); }}>Retry</button>}>
        A review template needs a rating scale, but the rating scales couldn&apos;t be loaded: {error}
      </GuideModal>
    ) : loading && !scales ? (
      <GuideModal title="Loading rating scales" onClose={close}>Rating scales are still loading — try again in a moment.</GuideModal>
    ) : (
      <GuideModal title="Create a rating scale first" onClose={close}
                  actions={<button className="btn btn-filled" onClick={() => setStep("scale")}>
                    <i className="ti ti-plus" /> Create Rating Scale</button>}>
        A review template rates employees on a rating scale, and there is no active rating scale yet
        {(scales ?? []).length ? " (the existing ones are inactive — activate one, or create a new one)" : ""}.
        Create one now; the new template will use it.
      </GuideModal>
    );
  } else if (step === "scale") {
    elements = <ScaleModal onClose={close} onSaved={saved => {
      reload();
      if (saved?.is_active) { setCreated(saved); setStep("template"); } else setStep("guide");
    }} />;
  } else if (step === "template") {
    elements = <TemplateModal scales={withRecord(scales, created)} initialScale={created?.id ?? ""} onClose={close}
                              onSaved={t => { close(); onCreated(t); }} />;
  }
  return { start, elements };
}

/** Delete a rating scale / review template after confirmation. One that is in use is refused by the
 *  backend (409); that reason is shown with "Deactivate instead". */
export function useSetupDelete(kind: "scale" | "template", onChanged: () => void) {
  const { showToast } = useToast();
  const { confirm, dialog } = useConfirmDialog();
  const [blocked, setBlocked] = useState<{ item: Scale | Template; message: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const label = kind === "scale" ? "Rating Scale" : "Review Template";
  const url = (id: string) => kind === "scale" ? API.appraisals.scale(id) : API.appraisals.template(id);

  function remove(item: Scale | Template) {
    confirm({
      title: `Delete ${label}`, confirmLabel: `Delete ${label}`, danger: true,
      message: <>Delete <b>{item.name}</b>? This can&apos;t be undone.</>,
      action: async () => {
        try {
          const r = await clientApi.delete(url(item.id));
          showToast((r as { data?: { message?: string } })?.data?.message ?? `${label} deleted.`, "success");
          onChanged();
        } catch (e) {
          const err = e as { status?: number; response?: { status?: number } };
          if ((err.status ?? err.response?.status) === 409) setBlocked({ item, message: apiError(e, "It is in use.") });
          else showToast(apiError(e, `Could not delete the ${label.toLowerCase()}.`), "error");
        }
      },
    });
  }

  async function deactivate() {
    if (!blocked) return;
    setBusy(true);
    try {
      await clientApi.patch(url(blocked.item.id), { is_active: false });
      showToast(`"${blocked.item.name}" deactivated.`, "success");
      setBlocked(null);
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Could not deactivate it."), "error");
    } finally {
      setBusy(false);
    }
  }

  const elements = <>
    {dialog}
    {blocked && (
      <GuideModal title={`Can't delete this ${label.toLowerCase()}`} onClose={() => setBlocked(null)}
                  actions={blocked.item.is_active
                    ? <button className="btn btn-filled" disabled={busy} onClick={deactivate}>
                        {busy ? "Deactivating…" : "Deactivate instead"}</button>
                    : undefined}>
        {blocked.message}
        {!blocked.item.is_active && <div style={{ marginTop: 8 }}>It is already inactive.</div>}
      </GuideModal>
    )}
  </>;
  return { remove, elements };
}

// ── Cycles ──────────────────────────────────────────────────────────────────

export function CycleModal({ cycle, templates, initialTemplate = "", onClose, onSaved }: {
  cycle?: Cycle; templates: Template[];
  /** Preselected review template for a new cycle (e.g. the template just created). */
  initialTemplate?: string;
  onClose: () => void; onSaved: () => void;
}) {
  const goalsOn = useHasModule("performance");
  const draft = !cycle || cycle.status === "draft";
  const [f, setF] = useState({
    name: cycle?.name ?? "", cycle_type: cycle?.cycle_type ?? "annual", period_start: cycle?.period_start ?? "",
    period_end: cycle?.period_end ?? "", template: cycle?.template ?? initialTemplate, self_review_enabled: cycle?.self_review_enabled ?? true,
    self_review_start: cycle?.self_review_start ?? "", self_review_deadline: cycle?.self_review_deadline ?? "",
    manager_review_deadline: cycle?.manager_review_deadline ?? "", final_review_deadline: cycle?.final_review_deadline ?? "",
    final_reviewer: cycle?.final_reviewer ?? "reporting_approver", requires_acknowledgement: cycle?.requires_acknowledgement ?? true,
    goal_achievement_cap: cycle?.goal_achievement_cap ?? "", review_threshold: cycle?.review_threshold ?? "",
    upper_limit: cycle?.upper_limit ?? "",
  });
  const [weights, setWeights] = useState<Record<string, string>>(
    { evaluation: "100", competencies: "0", goals: "0", ...(cycle?.score_weights ?? {}) });
  const [branches, setBranches] = useState<string[]>(cycle?.branches ?? []);
  const [departments, setDepartments] = useState<string[]>(cycle?.departments ?? []);
  const [branchOptions, setBranchOptions] = useState<string[]>([]);
  const [deptOptions, setDeptOptions] = useState<string[]>([]);
  const { saving, save } = useSave();

  useEffect(() => {
    if (!draft) return;
    clientApi.get(`${API.branches.list}?status=active&page_size=100`)
      .then(r => setBranchOptions((r.data?.data?.results ?? []).map((b: { branch_name: string }) => b.branch_name))).catch(() => {});
    clientApi.get(API.departments.list)
      .then(r => setDeptOptions([...new Set<string>((r.data?.data?.results ?? []).map((d: { name: string }) => d.name))])).catch(() => {});
  }, [draft]);

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const date = (k: keyof typeof f, label: string, enabled = true) => (
    <Field label={label} id={`cy-${k}`}>
      <input id={`cy-${k}`} type="date" className="field-input" value={String(f[k] ?? "")} disabled={!enabled} onChange={set(k)} />
    </Field>
  );
  const body = () => {
    const nul = (v: string) => v || null;
    const dates = { self_review_start: nul(f.self_review_start), self_review_deadline: nul(f.self_review_deadline),
                    manager_review_deadline: nul(f.manager_review_deadline), final_review_deadline: nul(f.final_review_deadline) };
    if (!draft) return { name: f.name, ...dates, self_review_start: undefined };
    return { ...f, ...dates, score_weights: weights, branches, departments,
             goal_achievement_cap: nul(f.goal_achievement_cap), review_threshold: nul(f.review_threshold),
             upper_limit: nul(f.upper_limit) };
  };
  const multi = (label: string, options: string[], value: string[], onChange: (v: string[]) => void) => (
    <div>
      <div className="field-label">{label} <span className="text-[11px] text-[var(--on-variant)]">(none = all)</span></div>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>
        {options.map(o => (
          <label key={o} className="text-[12px]" style={{ display: "flex", gap: 4, alignItems: "center", border: "1px solid var(--outline-v)", borderRadius: 6, padding: "2px 8px" }}>
            <input type="checkbox" checked={value.includes(o)} onChange={e => onChange(e.target.checked ? [...value, o] : value.filter(x => x !== o))} />{o}
          </label>
        ))}
      </div>
    </div>
  );

  return (
    <Modal title={cycle ? "Edit Appraisal Cycle" : "New Appraisal Cycle"} onClose={onClose} size="xl" closeDisabled={saving}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={saving} onClick={() => save(
               () => cycle ? clientApi.patch(API.appraisals.cycle(cycle.id), body()) : clientApi.post(API.appraisals.cycles, body()),
               "Cycle saved.", onSaved)}>Save</button></>}>
      {!draft && <div className="alert alert-info mb-16">This cycle has been launched. Only its name and deadlines can change, and deadlines can only be extended.</div>}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(190px, 1fr))", gap: 12 }}>
        <Field label="Cycle name *" id="cy-name"><input id="cy-name" className="field-input" value={f.name} onChange={set("name")} /></Field>
        <Field label="Cycle type" id="cy-type">
          <select id="cy-type" className="field-input field-select" value={f.cycle_type} disabled={!draft} onChange={set("cycle_type")}>
            {Object.entries(CYCLE_TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {date("period_start", "Review period start *", draft)}
        {date("period_end", "Review period end *", draft)}
        <Field label="Review template *" id="cy-tpl">
          <select id="cy-tpl" className="field-input field-select" value={f.template ?? ""} disabled={!draft} onChange={set("template")}>
            <option value="">Select</option>
            {templates.filter(t => t.is_active || t.id === f.template).map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </Field>
        <Field label="Final review by" id="cy-final">
          <select id="cy-final" className="field-input field-select" value={f.final_reviewer} disabled={!draft} onChange={set("final_reviewer")}>
            {Object.entries(FINAL_REVIEWER_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {date("self_review_start", "Self-review opens", draft && f.self_review_enabled)}
        {date("self_review_deadline", "Self-review deadline", f.self_review_enabled)}
        {date("manager_review_deadline", "Manager review deadline")}
        {date("final_review_deadline", "Final review deadline", f.final_reviewer !== "none")}
      </div>
      <div style={{ display: "flex", gap: 16, flexWrap: "wrap", marginTop: 12, fontSize: 13 }}>
        <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" disabled={!draft} checked={f.self_review_enabled} onChange={e => setF({ ...f, self_review_enabled: e.target.checked })} /> Self-review stage
        </label>
        <label style={{ display: "flex", gap: 6, alignItems: "center" }}>
          <input type="checkbox" disabled={!draft} checked={f.requires_acknowledgement} onChange={e => setF({ ...f, requires_acknowledgement: e.target.checked })} /> Employee acknowledgement
        </label>
      </div>
      {draft && (
        <>
          <div className="field-label" style={{ marginTop: 14 }}>Final rating made of (must total 100%)</div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }}>
            {(["evaluation", "competencies", ...(goalsOn ? ["goals"] : [])] as const).map(k => (
              <Field key={k} label={k === "evaluation" ? "KPI / rating questions %" : k === "competencies" ? "Competencies %" : "Goal achievement %"} id={`w-${k}`}>
                <input id={`w-${k}`} type="number" min={0} max={100} className="field-input" value={weights[k] ?? "0"}
                       onChange={e => setWeights({ ...weights, [k]: e.target.value })} />
              </Field>
            ))}
          </div>
          {goalsOn && (
            <>
              <div className="field-label" style={{ marginTop: 14 }}>Goal achievement thresholds <span className="text-[11px] text-[var(--on-variant)]">(empty = company default)</span></div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 10 }}>
                {([["review_threshold", "Evidence needed above %", "review_threshold"],
                   ["upper_limit", "Refuse values above %", "upper_limit"],
                   ["goal_achievement_cap", "Counted in rating up to %", "scoring_cap"]] as const).map(([k, label, eff]) => (
                  <Field key={k} label={label} id={`cy-${k}`}>
                    <input id={`cy-${k}`} type="number" min={100} step="0.01" className="field-input" value={f[k] ?? ""}
                           placeholder={cycle?.effective_thresholds ? `Default ${Number(cycle.effective_thresholds[eff])}` : "Company default"}
                           onChange={set(k)} />
                  </Field>
                ))}
              </div>
            </>
          )}
          <div className="text-[12px]" style={{ marginTop: 4, color: total(Object.values(weights)) === 100 ? "var(--on-variant)" : "#d97706" }}>
            Total: {total(Object.values(weights))}%
          </div>
          <div style={{ display: "grid", gap: 12, marginTop: 12 }}>
            {multi("Branches", branchOptions, branches, setBranches)}
            {multi("Departments", deptOptions, departments, setDepartments)}
          </div>
        </>
      )}
    </Modal>
  );
}

export function AppraisalTable({ rows, onOpen, showCycle = true }: { rows: AppraisalRow[]; onOpen: (r: AppraisalRow) => void; showCycle?: boolean }) {
  return (
    <Table head={[...(showCycle ? ["Cycle"] : []), "Employee", "Manager", "Stage", "Rating"]} empty={rows.length ? false : "Nothing here."}>
      {rows.map(r => (
        <tr key={r.id} style={{ ...rowStyle, cursor: "pointer" }} onClick={() => onOpen(r)}>
          {showCycle && <Td><div style={{ fontWeight: 600 }}>{r.cycle_name}</div>
            <div className="text-[11px] text-[var(--on-variant)]">{fmtDate(r.period_start)} – {fmtDate(r.period_end)}</div></Td>}
          <Td><div style={{ fontWeight: 600 }}>{r.employee.name}</div>
            <div className="text-[11px] text-[var(--on-variant)]">{[r.employee.employee_id, r.employee.department, r.employee.branch].filter(Boolean).join(" · ")}</div></Td>
          <Td>{r.manager?.name ?? <span className="text-[var(--on-variant)]">Not assigned</span>}</Td>
          <Td><span className={`badge ${stageBadge(r.stage)}`}>{STAGE_LABEL[r.stage]}</span>
            {r.returned && <span className="badge badge-error" style={{ marginLeft: 4 }}>Returned</span>}</Td>
          <Td>{r.final_score ? `${Number(r.final_score)} · ${r.final_label}` : "—"}</Td>
        </tr>
      ))}
    </Table>
  );
}
