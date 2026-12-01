"use client";

// One appraisal: self-review, manager review, final review, finalized view, acknowledgement,
// reopen / reassign (HR) and history. The backend decides who may do what (data.can / my_role)
// and calculates every score.

import { use, useEffect, useState } from "react";
import Link from "next/link";
import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import {
  EVENT_LABEL, QUESTION_TYPE_LABEL, STAGE_LABEL, apiError, fmtDate, stageBadge,
  type Answer, type AppraisalDetail, type Person,
} from "@/lib/performance";
import { Table, Td, rowStyle } from "../../performance/_components/PerfUI";

type Draft = Record<string, { rating: string; comment: string }>;
const ROLE_LABEL = { self: "Self", manager: "Manager", final: "Final reviewer" } as const;

export default function AppraisalPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { showToast } = useToast();
  const [a, setA] = useState<AppraisalDetail | null>(null);
  const [err, setErr] = useState("");
  const [draft, setDraft] = useState<Draft>({});
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<null | "return" | "reopen" | "acknowledge" | "reassign">(null);

  function hydrate(d: AppraisalDetail) {
    setA(d);
    const mine: Draft = {};
    if (d.my_role) {
      for (const x of d.answers.filter(x => x.role === d.my_role)) mine[x.question_key] = { rating: x.rating ?? "", comment: x.comment };
    }
    setDraft(mine);
  }

  useEffect(() => {
    clientApi.get(API.appraisals.record(id)).then(r => hydrate(r.data.data))
      .catch(e => setErr(apiError(e, "Could not load the appraisal.")));
  }, [id]);

  async function act(action: "save" | "submit" | "return" | "acknowledge" | "reopen" | "reassign", body: object = {}) {
    if (action === "submit" && !confirm("Submit this review? You won't be able to change it afterwards.")) return;
    setBusy(true);
    try {
      const payload = action === "save" || action === "submit"
        ? { answers: Object.entries(draft).map(([question_key, v]) => ({ question_key, rating: v.rating === "" ? null : v.rating, comment: v.comment })) }
        : body;
      const r = await clientApi.post(API.appraisals.recordAction(id, action), payload);
      showToast(r.data?.message ?? "Saved.", "success");
      hydrate(r.data.data);
      setDialog(null);
    } catch (e) {
      showToast(apiError(e, "Could not complete the action."), "error");
    } finally {
      setBusy(false);
    }
  }

  if (err) return <div className="card card-body"><div className="alert alert-error">{err}</div></div>;
  if (!a) return <div className="text-[13px] text-[var(--on-variant)]">Loading…</div>;

  const scale = a.template.scale;
  const editable = !!a.my_role && a.can.save;
  const others = (key: string) => a.answers.filter(x => x.question_key === key && x.role !== a.my_role);
  const setQ = (key: string, patch: Partial<{ rating: string; comment: string }>) =>
    setDraft({ ...draft, [key]: { ...(draft[key] ?? { rating: "", comment: "" }), ...patch } });

  return (
    <div>
      <div className="page-header">
        <div>
          <div className="text-[12px]"><Link href="/dashboard/my-appraisals" className="text-[var(--primary)]">← My Appraisals</Link></div>
          <div className="page-title">{a.cycle_name}</div>
          <div className="page-sub">
            {a.employee.name}{a.employee.employee_id ? ` (${a.employee.employee_id})` : ""} · {fmtDate(a.period_start)} – {fmtDate(a.period_end)}
          </div>
        </div>
        <div className="page-actions" style={{ flexWrap: "wrap" }}>
          <span className={`badge ${stageBadge(a.stage)}`}>{STAGE_LABEL[a.stage]}</span>
          {a.can.reassign && <button className="btn btn-ghost" onClick={() => setDialog("reassign")}>Change reviewers</button>}
          {a.can.reopen && <button className="btn btn-outline" onClick={() => setDialog("reopen")}>Reopen</button>}
          {a.can.acknowledge && <button className="btn btn-filled" onClick={() => setDialog("acknowledge")}>Acknowledge</button>}
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12, marginBottom: 12 }}>
        <Info label="Manager" value={a.manager?.name ?? "HR (no reporting manager)"} />
        <Info label="Final reviewer" value={a.final_reviewer?.name ?? "HR"} />
        <Info label="Your role" value={a.my_role ? `${ROLE_LABEL[a.my_role]} — action needed` : "View only"} />
        {a.scores && <Info label="Final rating" value={a.scores.final_score ? `${Number(a.scores.final_score)} · ${a.scores.final_label}` : "Not rated yet"} />}
      </div>

      {a.return_comment && a.my_role && (
        <div className="alert alert-error mb-16"><b>Returned for correction:</b> {a.return_comment}</div>
      )}

      {a.scores && (
        <div className="card card-body mb-16">
          <div style={{ fontWeight: 600, marginBottom: 8 }}>Scores <span className="text-[12px] text-[var(--on-variant)]">(calculated by the system on a {Number(scale.min)}–{Number(scale.max)} scale)</span></div>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10 }} className="text-[13px]">
            <div>KPI / rating questions: <b>{a.scores.evaluation_score ?? "—"}</b> ({a.score_weights.evaluation ?? 0}%)</div>
            <div>Competencies: <b>{a.scores.competency_score ?? "—"}</b> ({a.score_weights.competencies ?? 0}%)</div>
            {Number(a.score_weights.goals ?? 0) > 0 && <div>Goals: <b>{a.scores.goal_score ?? "—"}</b> ({a.score_weights.goals}%) · achievement {a.scores.goal_achievement ?? "—"}%</div>}
            <div>Final: <b>{a.scores.final_score ?? "—"}</b> {a.scores.final_label}</div>
          </div>
        </div>
      )}

      {a.template.sections.map(s => (
        <div key={s.key} className="card card-body mb-16">
          <div style={{ fontWeight: 600, marginBottom: 8 }}>{s.title} <span className="text-[12px] text-[var(--on-variant)]">· {Number(s.weightage)}%</span></div>
          {s.questions.map(q => (
            <div key={q.key} style={{ padding: "10px 0", borderTop: "1px solid var(--outline-v)" }}>
              <div className="text-[13px]" style={{ fontWeight: 600 }}>
                {q.text}{q.mandatory && editable ? " *" : ""}
                <span className="text-[11px] text-[var(--on-variant)]" style={{ fontWeight: 400 }}> · {QUESTION_TYPE_LABEL[q.type]}{q.type !== "text" ? ` · ${Number(q.weightage)}%` : ""}</span>
              </div>
              {others(q.key).map(o => <OtherAnswer key={o.role} answer={o} />)}
              {editable && (
                <div style={{ display: "grid", gridTemplateColumns: q.type === "text" ? "1fr" : "140px 1fr", gap: 8, marginTop: 6 }}>
                  {q.type !== "text" && (
                    <input type="number" className="field-input" min={Number(scale.min)} max={Number(scale.max)} step="0.5"
                           placeholder={`Rating ${Number(scale.min)}–${Number(scale.max)}`} value={draft[q.key]?.rating ?? ""}
                           onChange={e => setQ(q.key, { rating: e.target.value })} aria-label={`Rating for ${q.text}`} />
                  )}
                  <textarea className="field-input" rows={2} placeholder="Comments" value={draft[q.key]?.comment ?? ""}
                            onChange={e => setQ(q.key, { comment: e.target.value })} aria-label={`Comments for ${q.text}`} />
                </div>
              )}
              {!editable && a.answers.filter(x => x.question_key === q.key && x.role === a.my_role).map(o => <OtherAnswer key={o.role} answer={o} />)}
            </div>
          ))}
        </div>
      ))}

      {a.goals.length > 0 && (
        <div className="card card-body mb-16">
          <div style={{ fontWeight: 600, marginBottom: 4 }}>Goals in this cycle</div>
          <div className="text-[12px] text-[var(--on-variant)]" style={{ marginBottom: 8 }}>
            {a.goals_frozen ? "Values frozen when the appraisal was finalized." : "Only verified values count towards the rating."}
            {!!a.goals_unverified && <> <span className="badge badge-warn">{a.goals_unverified} awaiting verification</span></>}
          </div>
          <Table head={["Goal", "Target", "Reported", "Verified", "Achievement", "Counted", "Weightage"]}>
            {a.goals.map(g => (
              <tr key={g.id} style={rowStyle}>
                <Td><b>{g.title}</b>{g.verification_note && <div className="text-[11px] text-[var(--on-variant)]">Reason: {g.verification_note}</div>}</Td>
                <Td>{g.target_value ? Number(g.target_value) : "—"}</Td>
                <Td>{g.reported_value ? Number(g.reported_value) : "—"}</Td>
                <Td>{g.verified_value ? Number(g.verified_value) : <span className="badge badge-warn">Pending</span>}</Td>
                <Td>{g.verified_achievement ? `${Number(g.verified_achievement)}%` : `${Number(g.reported_achievement)}% (reported)`}</Td>
                <Td>{g.counted_achievement ? `${Number(g.counted_achievement)}%` : "—"}</Td>
                <Td>{Number(g.weightage)}%</Td>
              </tr>
            ))}
          </Table>
        </div>
      )}

      {editable && (
        <div className="card card-body mb-16" style={{ display: "flex", gap: 8, justifyContent: "flex-end", flexWrap: "wrap" }}>
          {a.can.return && <button className="btn btn-ghost" disabled={busy} onClick={() => setDialog("return")}>Return for correction</button>}
          <button className="btn btn-outline" disabled={busy} onClick={() => act("save")}>Save draft</button>
          <button className="btn btn-filled" disabled={busy || !a.can.submit} onClick={() => act("submit")}>
            {a.my_role === "final" ? "Finalize" : "Submit"}
          </button>
        </div>
      )}

      {a.acknowledgement_comment && <div className="card card-body mb-16 text-[13px]"><b>Employee acknowledgement:</b> {a.acknowledgement_comment}</div>}

      <div className="card card-body">
        <div style={{ fontWeight: 600, marginBottom: 8 }}>History</div>
        {a.events.map((e, i) => (
          <div key={i} className="text-[12px]" style={{ padding: "6px 0", borderBottom: "1px solid var(--outline-v)" }}>
            <b>{EVENT_LABEL[e.action] ?? e.action}</b> · {fmtDate(e.at)}{e.by ? ` · ${e.by.name}` : ""}
            {e.comment && <div className="text-[var(--on-variant)]">{e.comment}</div>}
          </div>
        ))}
      </div>

      {dialog === "return" && <ReasonModal title="Return for correction" label="What needs to change? (required)" busy={busy}
                                           onClose={() => setDialog(null)} onSubmit={t => act("return", { comment: t })} />}
      {dialog === "reopen" && <ReasonModal title="Reopen finalized appraisal" busy={busy}
                                           label="Reason (required). The current ratings are kept in the history." onClose={() => setDialog(null)}
                                           onSubmit={t => act("reopen", { reason: t })} />}
      {dialog === "acknowledge" && <ReasonModal title="Acknowledge appraisal" label="Comments (optional)" optional busy={busy}
                                                onClose={() => setDialog(null)} onSubmit={t => act("acknowledge", { comment: t })} />}
      {dialog === "reassign" && <ReassignModal a={a} busy={busy} onClose={() => setDialog(null)} onSubmit={b => act("reassign", b)} />}
    </div>
  );
}

function Info({ label, value }: { label: string; value: string }) {
  return (
    <div className="card card-body" style={{ padding: 12 }}>
      <div className="text-[11px] text-[var(--on-variant)]">{label}</div>
      <div className="text-[13px]" style={{ fontWeight: 600 }}>{value}</div>
    </div>
  );
}

function OtherAnswer({ answer }: { answer: Answer }) {
  return (
    <div className="text-[12px]" style={{ marginTop: 4, display: "flex", gap: 8, alignItems: "baseline", flexWrap: "wrap" }}>
      <span className="badge badge-neutral">{ROLE_LABEL[answer.role]}</span>
      {answer.rating !== null && <b>Rating {Number(answer.rating)}</b>}
      {answer.comment && <span className="text-[var(--on-variant)]">{answer.comment}</span>}
    </div>
  );
}

function ReasonModal({ title, label, optional, busy, onClose, onSubmit }: {
  title: string; label: string; optional?: boolean; busy: boolean; onClose: () => void; onSubmit: (t: string) => void;
}) {
  const [text, setText] = useState("");
  return (
    <Modal title={title} onClose={onClose} maxWidth={480} closeDisabled={busy}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={busy || (!optional && !text.trim())} onClick={() => onSubmit(text)}>Confirm</button></>}>
      <label className="field-label" htmlFor="reason-text">{label}</label>
      <textarea id="reason-text" className="field-input" rows={4} value={text} onChange={e => setText(e.target.value)} />
    </Modal>
  );
}

function ReassignModal({ a, busy, onClose, onSubmit }: { a: AppraisalDetail; busy: boolean; onClose: () => void; onSubmit: (b: object) => void }) {
  const [people, setPeople] = useState<Person[]>([]);
  const [manager, setManager] = useState(a.manager?.id ?? "");
  const [finalReviewer, setFinalReviewer] = useState(a.final_reviewer?.id ?? "");
  useEffect(() => {
    clientApi.get(`${API.appraisals.preview(a.cycle)}`)
      .then(r => setPeople((r.data?.data?.employees ?? []).filter((p: Person) => p.id !== a.employee.id))).catch(() => {});
  }, [a.cycle, a.employee.id]);
  const options = [...people, ...[a.manager, a.final_reviewer].filter((p): p is Person => !!p && !people.some(x => x.id === p.id))];
  return (
    <Modal title="Change reviewers" onClose={onClose} maxWidth={480} closeDisabled={busy}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={busy} onClick={() => onSubmit({ manager: manager || null, final_reviewer: finalReviewer || null })}>Save</button></>}>
      <div style={{ display: "grid", gap: 12 }}>
        <div className="field-group">
          <label className="field-label" htmlFor="ra-m">Manager review by</label>
          <select id="ra-m" className="field-input field-select" value={manager} onChange={e => setManager(e.target.value)}>
            <option value="">HR (no manager)</option>
            {options.map(p => <option key={p.id} value={p.id}>{p.name}{p.employee_id ? ` (${p.employee_id})` : ""}</option>)}
          </select>
        </div>
        <div className="field-group">
          <label className="field-label" htmlFor="ra-f">Final review by</label>
          <select id="ra-f" className="field-input field-select" value={finalReviewer} onChange={e => setFinalReviewer(e.target.value)}>
            <option value="">HR</option>
            {options.map(p => <option key={p.id} value={p.id}>{p.name}{p.employee_id ? ` (${p.employee_id})` : ""}</option>)}
          </select>
        </div>
      </div>
    </Modal>
  );
}
