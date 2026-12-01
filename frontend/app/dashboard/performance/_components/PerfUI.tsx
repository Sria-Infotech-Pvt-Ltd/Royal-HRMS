"use client";

// Shared pieces for the Performance (HR) and My Performance pages.

import { useEffect, useState, type ReactNode } from "react";
import Modal from "@/components/Modal";
import { useToast } from "@/components/ToastProvider";
import { API } from "@/lib/api/endpoints";
import clientApi from "@/lib/clientApi";
import {
  FEEDBACK_LABEL, GOAL_STATUS_LABEL, MEASURE_LABEL, VERIFY_LABEL, apiError, fmtDate, goalBadge, previewAchievement,
  type Feedback, type Goal, type Measure, type Person,
} from "@/lib/performance";

const cell = { padding: 10 } as const;

export function Stat({ label, value, icon, tone }: { label: string; value: ReactNode; icon: string; tone?: string }) {
  return (
    <div className="card card-body" style={{ padding: 14, display: "flex", gap: 12, alignItems: "center" }}>
      <i className={`ti ${icon}`} style={{ fontSize: 22, color: tone ?? "var(--primary)" }} />
      <div>
        <div style={{ fontSize: 20, fontWeight: 700, color: "var(--on-bg)" }}>{value}</div>
        <div className="text-[12px] text-[var(--on-variant)]">{label}</div>
      </div>
    </div>
  );
}

export function StatGrid({ children }: { children: ReactNode }) {
  return <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 12, marginBottom: 16 }}>{children}</div>;
}

export function Table({ head, children, empty }: { head: string[]; children: ReactNode; empty?: string | false }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 13 }}>
        <thead>
          <tr style={{ borderBottom: "2px solid var(--outline-v)", textAlign: "left", color: "var(--on-variant)" }}>
            {head.map(h => <th key={h} style={cell}>{h}</th>)}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
      {empty && <div className="text-[13px] text-[var(--on-variant)] py-6 text-center">{empty}</div>}
    </div>
  );
}

export const rowStyle = { borderBottom: "1px solid var(--outline-v)" } as const;
export const Td = ({ children, style }: { children?: ReactNode; style?: object }) => <td style={{ ...cell, ...style }}>{children}</td>;

export function Pager({ page, count, size, onPage }: { page: number; count: number; size: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(count / size));
  if (pages <= 1) return null;
  return (
    <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", alignItems: "center", marginTop: 10, fontSize: 13 }}>
      <button className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages}</span>
      <button className="btn btn-ghost btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </div>
  );
}

export function ProgressBar({ value }: { value: string | number }) {
  const v = Math.max(0, Math.min(100, Number(value) || 0));
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", minWidth: 110 }}>
      <div style={{ flex: 1, height: 6, borderRadius: 3, background: "var(--outline-v)" }}>
        <div style={{ width: `${v}%`, height: 6, borderRadius: 3, background: "var(--primary)" }} />
      </div>
      <span className="text-[12px]">{Math.round(v)}%</span>
    </div>
  );
}

export function GoalTable({ goals, showEmployee, onOpen }: { goals: Goal[]; showEmployee?: boolean; onOpen: (g: Goal) => void }) {
  return (
    <Table head={[...(showEmployee ? ["Employee"] : []), "Goal", "Due", "Weightage", "Progress", "Achievement", "Verification", "Status"]}
           empty={goals.length ? false : "No goals yet."}>
      {goals.map(g => (
        <tr key={g.id} style={{ ...rowStyle, cursor: "pointer" }} onClick={() => onOpen(g)}>
          {showEmployee && <Td><div style={{ fontWeight: 600 }}>{g.employee.name}</div>
            <div className="text-[11px] text-[var(--on-variant)]">{[g.employee.employee_id, g.employee.department].filter(Boolean).join(" · ")}</div></Td>}
          <Td><div style={{ fontWeight: 600 }}>{g.title}</div>
            <div className="text-[11px] text-[var(--on-variant)]">{[g.category, g.cycle_name].filter(Boolean).join(" · ")}</div></Td>
          <Td>{fmtDate(g.due_date)}</Td>
          <Td>{Number(g.weightage)}%</Td>
          <Td><ProgressBar value={g.progress} /></Td>
          <Td>{Number(g.achievement)}%{g.counted_achievement !== null && g.counted_achievement !== undefined && Number(g.counted_achievement) !== Number(g.achievement)
            ? <div className="text-[11px] text-[var(--on-variant)]">counted {Number(g.counted_achievement)}%</div> : null}</Td>
          <Td><span className={`badge ${g.verification_status === "verified" ? "badge-success" : "badge-warn"}`}>{VERIFY_LABEL[g.verification_status] ?? "—"}</span></Td>
          <Td><span className={`badge ${goalBadge(g.status)}`}>{GOAL_STATUS_LABEL[g.status]}</span></Td>
        </tr>
      ))}
    </Table>
  );
}

function Field({ label, id, children }: { label: string; id: string; children: ReactNode }) {
  return <div className="field-group"><label className="field-label" htmlFor={id}>{label}</label>{children}</div>;
}

interface CycleOption { id: string; name: string }

/** Create (single or bulk) or edit a goal — managers and HR. */
export function GoalFormModal({ goal, cycles, onClose, onSaved }: {
  goal?: Goal; cycles?: CycleOption[]; onClose: () => void; onSaved: () => void;
}) {
  const { showToast } = useToast();
  const [f, setF] = useState({
    title: goal?.title ?? "", description: goal?.description ?? "", category: goal?.category ?? "",
    start_date: goal?.start_date ?? new Date().toISOString().slice(0, 10), due_date: goal?.due_date ?? "",
    measurement_type: (goal?.measurement_type ?? "numeric") as Measure, target_value: goal?.target_value ?? "",
    weightage: goal?.weightage ?? "0", cycle: goal?.cycle ?? "", reason: "",
  });
  const [people, setPeople] = useState<Person[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (goal) return;
    clientApi.get(API.performance.employees).then(r => setPeople(r.data?.data ?? [])).catch(() => {});
  }, [goal]);

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  const shown = people.filter(p => !search || `${p.name} ${p.employee_id} ${p.department}`.toLowerCase().includes(search.toLowerCase()));

  async function save() {
    setSaving(true);
    try {
      const body = { ...f, cycle: f.cycle || null, target_value: f.target_value || null };
      if (goal) await clientApi.patch(API.performance.goal(goal.id), body);
      else await clientApi.post(API.performance.goals, { ...body, employee_ids: picked });
      showToast(goal ? "Goal updated." : "Goal assigned.", "success");
      onSaved();
    } catch (e) {
      showToast(apiError(e, "Could not save the goal."), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title={goal ? "Edit Goal" : "Assign Goal"} onClose={onClose} size="lg" closeDisabled={saving}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" onClick={save} disabled={saving || (!goal && !picked.length)}>
               {saving ? "Saving…" : goal ? "Save" : `Assign${picked.length ? ` to ${picked.length}` : ""}`}</button></>}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
        <Field label="Title *" id="g-title"><input id="g-title" className="field-input" value={f.title} maxLength={200} onChange={set("title")} /></Field>
        <Field label="Category" id="g-cat"><input id="g-cat" className="field-input" value={f.category} maxLength={100} onChange={set("category")} /></Field>
        <Field label="Start date *" id="g-start"><input id="g-start" type="date" className="field-input" value={f.start_date} onChange={set("start_date")} /></Field>
        <Field label="Due date *" id="g-due"><input id="g-due" type="date" className="field-input" value={f.due_date} onChange={set("due_date")} /></Field>
        <Field label="Measurement" id="g-measure">
          <select id="g-measure" className="field-input field-select" value={f.measurement_type} onChange={set("measurement_type")}>
            {Object.entries(MEASURE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        {(f.measurement_type === "numeric" || f.measurement_type === "percentage") && (
          <Field label="Target *" id="g-target"><input id="g-target" type="number" min={0} className="field-input" value={f.target_value} onChange={set("target_value")} /></Field>
        )}
        <Field label="Weightage %" id="g-weight"><input id="g-weight" type="number" min={0} max={100} className="field-input" value={f.weightage} onChange={set("weightage")} /></Field>
        {cycles && cycles.length > 0 && (
          <Field label="Appraisal cycle" id="g-cycle">
            <select id="g-cycle" className="field-input field-select" value={f.cycle ?? ""} onChange={set("cycle")}>
              <option value="">Not linked</option>
              {cycles.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </Field>
        )}
      </div>
      {goal?.locked && (
        <div className="field-group" style={{ marginTop: 12 }}>
          <label className="field-label" htmlFor="g-reason">Reason for changing a locked goal *</label>
          <input id="g-reason" className="field-input" value={f.reason} onChange={set("reason")} />
        </div>
      )}
      <div className="field-group" style={{ marginTop: 12 }}>
        <label className="field-label" htmlFor="g-desc">Description</label>
        <textarea id="g-desc" className="field-input" rows={3} value={f.description} onChange={set("description")} />
      </div>
      {!goal && (
        <div style={{ marginTop: 12 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <div className="field-label" style={{ marginBottom: 0 }}>Employees * <span className="text-[12px] text-[var(--on-variant)]">({picked.length} selected)</span></div>
            <div style={{ flex: 1 }} />
            {(() => {
              // "Select all" applies to the employees currently shown (after search).
              const allShown = shown.length > 0 && shown.every(p => picked.includes(p.id));
              return (
                <button type="button" className="btn btn-ghost btn-sm" disabled={!shown.length}
                        onClick={() => setPicked(allShown
                          ? picked.filter(id => !shown.some(p => p.id === id))
                          : [...new Set([...picked, ...shown.map(p => p.id)])])}>
                  <i className={`ti ${allShown ? "ti-square-off" : "ti-checks"}`} />
                  {allShown ? " Unselect all" : search ? ` Select all ${shown.length} shown` : " Select all"}
                </button>
              );
            })()}
            {picked.length > 0 && (
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setPicked([])}>Clear</button>
            )}
          </div>
          <input className="field-input" placeholder="Search employees" value={search} onChange={e => setSearch(e.target.value)} style={{ margin: "6px 0" }} aria-label="Search employees" />
          <div style={{ maxHeight: 200, overflowY: "auto", border: "1px solid var(--outline-v)", borderRadius: 8, padding: 6 }}>
            {shown.map(p => (
              <label key={p.id} style={{ display: "flex", gap: 8, padding: 4, fontSize: 13, alignItems: "center" }}>
                <input type="checkbox" checked={picked.includes(p.id)}
                       onChange={e => setPicked(e.target.checked ? [...picked, p.id] : picked.filter(x => x !== p.id))} />
                {p.name} <span className="text-[11px] text-[var(--on-variant)]">{[p.employee_id, p.department, p.branch].filter(Boolean).join(" · ")}</span>
              </label>
            ))}
            {!shown.length && <div className="text-[12px] text-[var(--on-variant)] p-2">No employees you can assign goals to.</div>}
          </div>
        </div>
      )}
    </Modal>
  );
}

/** Goal detail: values and verification, progress update (employee, manager, HR), manager
 *  verification, feedback, edit / cancel. The backend validates and calculates everything. */
export function GoalDetailModal({ goalId, onClose, onChanged, cycles }: {
  goalId: string; onClose: () => void; onChanged: () => void; cycles?: CycleOption[];
}) {
  const { showToast } = useToast();
  const [goal, setGoal] = useState<Goal | null>(null);
  const [value, setValue] = useState("");
  const [comment, setComment] = useState("");
  const [verifyValue, setVerifyValue] = useState("");
  const [verifyNote, setVerifyNote] = useState("");
  const [feedback, setFeedback] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);

  const amount = (g: Goal) => g.measurement_type === "numeric" || g.measurement_type === "percentage";
  const load = () => clientApi.get(API.performance.goal(goalId)).then(r => {
    const g: Goal = r.data.data;
    setGoal(g);
    setValue(amount(g) ? (g.actual_value ?? "") : String(Number(g.progress)));
    setVerifyValue(g.verified_value ?? g.reported_value ?? "");
    setFeedback(g.manager_feedback);
  }).catch(e => showToast(apiError(e, "Could not load the goal."), "error"));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [goalId]);

  async function run(fn: () => Promise<unknown>, ok: string) {
    setBusy(true);
    try {
      await fn();
      showToast(ok, "success");
      await load();
      onChanged();
      return true;
    } catch (e) {
      showToast(apiError(e, "Something went wrong."), "error");
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (editing && goal) {
    return <GoalFormModal goal={goal} cycles={cycles} onClose={() => setEditing(false)}
                          onSaved={() => { setEditing(false); load(); onChanged(); }} />;
  }

  const pct = (v: string | number | null | undefined) => (v === null || v === undefined || v === "" ? "—" : `${Number(v)}%`);
  const num = (v: string | null | undefined) => (v === null || v === undefined ? "—" : String(Number(v)));
  const t = goal?.thresholds;
  const preview = goal ? previewAchievement(goal.measurement_type, goal.target_value, value) : null;
  const overReview = !!(preview?.achievement !== null && preview?.achievement !== undefined && t && preview.achievement > Number(t.review_threshold));
  const overUpper = !!(preview?.achievement !== null && preview?.achievement !== undefined && t && preview.achievement > Number(t.upper_limit));
  const ownGoal = goal && !goal.can_manage;
  const correctingLocked = goal?.locked && goal.can_manage;

  return (
    <Modal title={goal?.title ?? "Goal"} onClose={onClose} size="lg" closeDisabled={busy}>
      {!goal ? <div className="text-[13px]">Loading…</div> : (
        <div style={{ display: "grid", gap: 14 }}>
          <div className="text-[13px]" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 8 }}>
            <div><b>Employee:</b> {goal.employee.name}</div>
            <div><b>Status:</b> <span className={`badge ${goalBadge(goal.status)}`}>{GOAL_STATUS_LABEL[goal.status]}</span></div>
            <div><b>Period:</b> {fmtDate(goal.start_date)} – {fmtDate(goal.due_date)}</div>
            <div><b>Measure:</b> {MEASURE_LABEL[goal.measurement_type]}</div>
            <div><b>Weightage:</b> {Number(goal.weightage)}%</div>
          </div>

          <div className="card card-body" style={{ padding: 12 }}>
            <div className="text-[13px]" style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 8 }}>
              {amount(goal) && <div><b>Target:</b> {num(goal.target_value)}</div>}
              <div><b>Reported:</b> {amount(goal) ? num(goal.reported_value) : pct(goal.reported_value)}</div>
              <div><b>Verified:</b> {goal.verification_status === "verified" ? (amount(goal) ? num(goal.verified_value) : pct(goal.verified_value)) : "—"}</div>
              <div><b>Progress:</b> {pct(goal.progress)}</div>
              <div><b>Achievement:</b> {pct(goal.reported_achievement)}</div>
              <div><b>Counted in appraisal:</b> {pct(goal.counted_achievement)}</div>
              <div><b>Verification:</b> <span className={`badge ${goal.verification_status === "verified" ? "badge-success" : "badge-warn"}`}>{VERIFY_LABEL[goal.verification_status]}</span></div>
            </div>
            {goal.verification_status === "verified" && (
              <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 6 }}>
                Verified by {goal.verified_by?.name ?? "—"} on {fmtDate(goal.verified_at)}
                {goal.verification_note && <> · Reason: {goal.verification_note}</>}
              </div>
            )}
            {t && (
              <div className="text-[11px] text-[var(--on-variant)]" style={{ marginTop: 6 }}>
                Evidence needed above {Number(t.review_threshold)}% · values above {Number(t.upper_limit)}% are refused ·
                at most {Number(t.scoring_cap)}% counts in appraisal ratings
              </div>
            )}
          </div>

          {goal.description && <p className="text-[13px]" style={{ whiteSpace: "pre-wrap" }}>{goal.description}</p>}
          {goal.evidence && <div className="text-[13px]"><b>Employee comments / evidence:</b> {goal.evidence}</div>}
          {goal.frozen && <div className="alert alert-info">The appraisal for this goal is finalized; its values are frozen.</div>}
          {goal.locked && ownGoal && !goal.frozen && (
            <div className="alert alert-info">Your self-appraisal is submitted, so this goal is locked. Ask your manager if a correction is needed.</div>
          )}

          {goal.can_update_progress && (
            <div className="card card-body" style={{ padding: 12 }}>
              <div style={{ fontWeight: 600, marginBottom: 8 }}>{correctingLocked ? "Correct reported value" : "Update progress"}</div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10, alignItems: "end" }}>
                {amount(goal) ? (
                  <Field label={`Actual achieved${goal.measurement_type === "percentage" ? " (0–100)" : ""}`} id="gp-a">
                    <input id="gp-a" type="number" min={0} step="0.01" className="field-input" value={value} onChange={e => setValue(e.target.value)} />
                  </Field>
                ) : goal.measurement_type === "yes_no" ? (
                  <Field label="Achieved?" id="gp-y">
                    <select id="gp-y" className="field-input field-select" value={value} onChange={e => setValue(e.target.value)}>
                      <option value="0">Not achieved</option><option value="100">Achieved</option>
                    </select>
                  </Field>
                ) : (
                  <Field label="Progress % (0–100)" id="gp-p">
                    <input id="gp-p" type="number" min={0} max={100} step="0.01" className="field-input" value={value} onChange={e => setValue(e.target.value)} />
                  </Field>
                )}
                {amount(goal) && preview && (
                  <div className="text-[12px]" style={{ paddingBottom: 8 }}>
                    Progress <b>{pct(preview.progress)}</b> · Achievement <b>{pct(preview.achievement)}</b>
                  </div>
                )}
              </div>
              {overUpper && <div className="alert alert-error" style={{ marginTop: 8 }}>This is above the {Number(t!.upper_limit)}% limit and will be refused. Please check the value.</div>}
              {!overUpper && overReview && <div className="alert alert-info" style={{ marginTop: 8 }}>Above {Number(t!.review_threshold)}% of target: add supporting comments or evidence.</div>}
              <textarea className="field-input" rows={2} value={comment} onChange={e => setComment(e.target.value)} style={{ marginTop: 8 }}
                        placeholder={correctingLocked ? "Reason for the correction (required)" : overReview ? "Supporting comments or evidence (required)" : "Comments or evidence"}
                        aria-label="Progress comments" />
              <div style={{ textAlign: "right", marginTop: 8 }}>
                <button className="btn btn-filled btn-sm" disabled={busy || value === "" || overUpper}
                        onClick={() => run(() => clientApi.post(API.performance.goalProgress(goal.id),
                          amount(goal) ? { actual_value: value, comment } : { progress: value, comment }), "Progress updated.")
                          .then(ok => { if (ok) setComment(""); })}>Save</button>
              </div>
            </div>
          )}

          {goal.can_verify && (
            <div className="card card-body" style={{ padding: 12 }}>
              <div style={{ fontWeight: 600, marginBottom: 4 }}>Verify achievement</div>
              <div className="text-[12px] text-[var(--on-variant)]" style={{ marginBottom: 8 }}>
                Only verified values count in appraisal ratings. Confirm the reported value, or enter the correct value with a reason.
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10 }}>
                <Field label={amount(goal) ? "Verified actual" : "Verified progress %"} id="gv-v">
                  <input id="gv-v" type="number" min={0} step="0.01" className="field-input" value={verifyValue} onChange={e => setVerifyValue(e.target.value)} />
                </Field>
              </div>
              <textarea className="field-input" rows={2} value={verifyNote} onChange={e => setVerifyNote(e.target.value)} style={{ marginTop: 8 }}
                        placeholder="Reason (required if you change the reported value)" aria-label="Verification reason" />
              <div style={{ textAlign: "right", marginTop: 8 }}>
                <button className="btn btn-success btn-sm" disabled={busy || verifyValue === ""}
                        onClick={() => run(() => clientApi.post(API.performance.goalVerify(goal.id), { verified_value: verifyValue, note: verifyNote }),
                          "Goal verified.").then(ok => { if (ok) setVerifyNote(""); })}>
                  <i className="ti ti-circle-check" /> Verify
                </button>
              </div>
            </div>
          )}

          {goal.can_manage ? (
            <div className="card card-body" style={{ padding: 12 }}>
              <div style={{ fontWeight: 600, marginBottom: 8 }}>Manager feedback</div>
              <textarea className="field-input" rows={2} value={feedback} onChange={e => setFeedback(e.target.value)} aria-label="Manager feedback" />
              <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 8, flexWrap: "wrap" }}>
                {goal.status !== "cancelled" && !goal.frozen && <>
                  <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => setEditing(true)}>Edit goal</button>
                  <button className="btn btn-ghost btn-sm" disabled={busy} onClick={() => {
                    if (confirm("Cancel this goal? Its history is kept.")) run(() => clientApi.delete(API.performance.goal(goal.id)), "Goal cancelled.");
                  }}>Cancel goal</button>
                </>}
                <button className="btn btn-filled btn-sm" disabled={busy || !feedback.trim()}
                        onClick={() => run(() => clientApi.post(API.performance.goalFeedback(goal.id), { feedback }), "Feedback saved.")}>Save feedback</button>
              </div>
            </div>
          ) : goal.manager_feedback ? <div className="text-[13px]"><b>Manager feedback:</b> {goal.manager_feedback}</div> : null}

          {!!goal.updates?.length && (
            <div>
              <div style={{ fontWeight: 600, marginBottom: 6 }}>Progress history</div>
              {goal.updates.map((u, i) => (
                <div key={i} className="text-[12px]" style={{ padding: "6px 0", borderBottom: "1px solid var(--outline-v)" }}>
                  {fmtDate(u.at)} · {u.by?.name ?? "—"} · {Number(u.progress)}%{u.actual_value ? ` · actual ${Number(u.actual_value)}` : ""}
                  {u.comment && <div className="text-[var(--on-variant)]">{u.comment}</div>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

export function FeedbackList({ items, showRecipient }: { items: Feedback[]; showRecipient?: boolean }) {
  if (!items.length) return <div className="text-[13px] text-[var(--on-variant)] py-6 text-center">No feedback yet.</div>;
  return (
    <div style={{ display: "grid", gap: 10 }}>
      {items.map(f => (
        <div key={f.id} className="card card-body" style={{ padding: 12 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
            <div className="text-[13px]" style={{ fontWeight: 600 }}>
              {showRecipient ? `To ${f.recipient.name}` : `From ${f.given_by?.name ?? "—"}`}
              {showRecipient && f.given_by && <span className="text-[var(--on-variant)]" style={{ fontWeight: 400 }}> · by {f.given_by.name}</span>}
            </div>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              <span className="badge badge-info">{FEEDBACK_LABEL[f.feedback_type]}</span>
              {!f.visible_to_employee && <span className="badge badge-neutral">Private</span>}
              <span className="text-[11px] text-[var(--on-variant)]">{fmtDate(f.created_at)}</span>
            </div>
          </div>
          <p className="text-[13px]" style={{ whiteSpace: "pre-wrap", marginTop: 6 }}>{f.text}</p>
        </div>
      ))}
    </div>
  );
}

export function GiveFeedbackModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const { showToast } = useToast();
  const [people, setPeople] = useState<Person[]>([]);
  const [f, setF] = useState({ recipient: "", feedback_type: "general", text: "", visible_to_employee: true });
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    clientApi.get(`${API.performance.employees}?purpose=feedback`).then(r => setPeople(r.data?.data ?? [])).catch(() => {});
  }, []);

  async function save() {
    setSaving(true);
    try {
      await clientApi.post(API.performance.feedback, f);
      showToast("Feedback shared.", "success");
      onSaved();
    } catch (e) {
      showToast(apiError(e, "Could not save the feedback."), "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="Give Feedback" onClose={onClose} maxWidth={520} closeDisabled={saving}
           footer={<><button className="btn btn-ghost" onClick={onClose}>Cancel</button>
             <button className="btn btn-filled" disabled={saving || !f.recipient || !f.text.trim()} onClick={save}>{saving ? "Saving…" : "Share"}</button></>}>
      <div style={{ display: "grid", gap: 12 }}>
        <Field label="Employee *" id="fb-emp">
          <select id="fb-emp" className="field-input field-select" value={f.recipient} onChange={e => setF({ ...f, recipient: e.target.value })}>
            <option value="">Select</option>
            {people.map(p => <option key={p.id} value={p.id}>{p.name}{p.employee_id ? ` (${p.employee_id})` : ""}</option>)}
          </select>
        </Field>
        <Field label="Type" id="fb-type">
          <select id="fb-type" className="field-input field-select" value={f.feedback_type} onChange={e => setF({ ...f, feedback_type: e.target.value })}>
            {Object.entries(FEEDBACK_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Field>
        <Field label="Feedback *" id="fb-text"><textarea id="fb-text" className="field-input" rows={4} value={f.text} onChange={e => setF({ ...f, text: e.target.value })} /></Field>
        <label style={{ display: "flex", gap: 6, alignItems: "center", fontSize: 13 }}>
          <input type="checkbox" checked={f.visible_to_employee} onChange={e => setF({ ...f, visible_to_employee: e.target.checked })} />
          Visible to the employee
        </label>
      </div>
    </Modal>
  );
}
