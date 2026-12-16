"use client";

import { useEffect, useState } from "react";
import Modal from "@/components/Modal";
import {
  Candidate, CandidateInterviewRound, CandidateLog, INTERVIEW_RESULT_LABELS, InterviewResult, LogType,
  RECRUITMENT_API, fmtDate, fmtDateTime, initials,
} from "./_data";

const LOG_ICON: Record<LogType, string> = {
  success: "ti-check",
  error:   "ti-x",
  info:    "ti-info-circle",
  warn:    "ti-alert-triangle",
};

function Avatar({ name, size = 32 }: { name: string; size?: number }) {
  return (
    <div className="user-avatar" style={{ width: size, height: size, fontSize: size * 0.38, flexShrink: 0 }}>
      {initials(name)}
    </div>
  );
}

const RESULT_BADGE: Record<InterviewResult, string> = {
  "": "badge-neutral", pending: "badge-info", passed: "badge-success",
  failed: "badge-error", on_hold: "badge-warn", no_show: "badge-error",
};
const RESULT_OPTIONS: InterviewResult[] = ["pending", "passed", "failed", "on_hold", "no_show"];

/** One round of Interview History; HR with recruitment.edit can record its outcome. */
function RoundCard({ candidateId, round, canEdit, onSaved }: {
  candidateId: number;
  round:       CandidateInterviewRound;
  canEdit:     boolean;
  onSaved:     (r: CandidateInterviewRound) => void;
}) {
  const [editing,  setEditing]  = useState(false);
  const [result,   setResult]   = useState<InterviewResult>(round.result);
  const [feedback, setFeedback] = useState(round.feedback);
  const [remarks,  setRemarks]  = useState(round.remarks);
  const [saving,   setSaving]   = useState(false);
  const [err,      setErr]      = useState("");

  async function save() {
    setSaving(true);
    setErr("");
    try {
      const res = await RECRUITMENT_API.updateRound(candidateId, round.id, {
        ...(result ? { result } : {}), feedback: feedback.trim(), remarks: remarks.trim(),
      });
      onSaved(res.data.data);
      setEditing(false);
    } catch (e: unknown) {
      setErr((e as { response?: { data?: { message?: string } } })?.response?.data?.message ?? "Could not save.");
    } finally {
      setSaving(false);
    }
  }

  const when = round.interview_date
    ? `${fmtDate(round.interview_date)}${round.interview_time ? `, ${round.interview_time.slice(0, 5)}` : ""}`
    : "Not scheduled";
  return (
    <div className="settings-card mb-8" data-testid={`round-${round.round_no}`}>
      <div className="flex items-center gap-2" style={{ justifyContent: "space-between" }}>
        <div style={{ fontWeight: 600 }}>
          Round {round.round_no}{!round.is_closed && <span className="text-xs" style={{ color: "var(--on-variant)" }}> · current</span>}
        </div>
        <span className={`badge ${RESULT_BADGE[round.result] ?? "badge-neutral"}`}>{round.result_display}</span>
      </div>
      <div style={{ fontSize: 12, color: "var(--on-variant)", marginTop: 4 }}>
        {when}{round.interview_mode_display ? ` · ${round.interview_mode_display}` : ""}
        {round.interviewer_name ? ` · ${round.interviewer_name}` : ""}
        {round.position_applied ? ` · ${round.position_applied}` : ""}
      </div>
      {!editing && round.feedback && <div style={{ fontSize: 13, marginTop: 6 }}><b>Feedback:</b> {round.feedback}</div>}
      {!editing && round.remarks && <div style={{ fontSize: 13, marginTop: 2 }}><b>Remarks:</b> {round.remarks}</div>}
      {editing ? (
        <div style={{ marginTop: 8 }}>
          {err && <div className="alert alert-error mb-8"><i className="ti ti-alert-circle" /><div>{err}</div></div>}
          <select className="field-input field-select mb-8" value={result} aria-label="Result"
            onChange={e => setResult(e.target.value as InterviewResult)}>
            {round.result === "" && <option value="">{INTERVIEW_RESULT_LABELS[""]}</option>}
            {RESULT_OPTIONS.map(r => <option key={r} value={r}>{INTERVIEW_RESULT_LABELS[r]}</option>)}
          </select>
          <textarea className="field-input mb-8" rows={2} maxLength={2000} placeholder="Feedback" aria-label="Feedback"
            value={feedback} onChange={e => setFeedback(e.target.value)} />
          <textarea className="field-input mb-8" rows={2} maxLength={2000} placeholder="Remarks" aria-label="Remarks"
            value={remarks} onChange={e => setRemarks(e.target.value)} />
          <div className="flex gap-2">
            <button className="btn btn-ghost btn-sm" onClick={() => setEditing(false)} disabled={saving}>Cancel</button>
            <button className="btn btn-filled btn-sm" onClick={save} disabled={saving}>
              {saving ? <><i className="ti ti-loader-2 spin" /> Saving…</> : "Save Outcome"}
            </button>
          </div>
        </div>
      ) : canEdit && (
        <button className="btn btn-ghost btn-sm" style={{ marginTop: 6 }} onClick={() => setEditing(true)}>
          <i className="ti ti-pencil" /> Record Outcome
        </button>
      )}
    </div>
  );
}

interface Props {
  candidate: Candidate;
  onClose:   () => void;
  /** recruitment.edit holders may record round outcomes (not once converted). */
  canEdit?:  boolean;
}

export function LogsModal({ candidate, onClose, canEdit = false }: Props) {
  const [logs,    setLogs]    = useState<CandidateLog[]>(candidate.logs || []);
  const [rounds,  setRounds]  = useState<CandidateInterviewRound[]>(candidate.interviews || []);
  const [loading, setLoading] = useState(!candidate.logs);

  useEffect(() => {
    if (candidate.logs) return;
    RECRUITMENT_API.detail(candidate.id)
      .then(r => {
        setLogs(r.data.data.logs || []);
        setRounds(r.data.data.interviews || []);
      })
      .finally(() => setLoading(false));
  }, [candidate]);

  const editable = canEdit && candidate.status !== "converted";

  return (
    <Modal
      title={<>Interview History &amp; Activity — {candidate.name}</>}
      onClose={onClose}
      maxWidth={560}
      footer={<button className="btn btn-ghost" onClick={onClose}>Close</button>}
    >
      <div className="flex-row mb-16 pb-4 border-b border-[var(--outline-v)]">
        <Avatar name={candidate.name} size={40} />
        <div>
          <div style={{ fontSize: 15, fontWeight: 600 }}>{candidate.name}</div>
          <div style={{ fontSize: 12, color: "var(--on-variant)" }}>
            {candidate.position_applied} • {candidate.email}
          </div>
        </div>
      </div>
      {!loading && (
        <div className="mb-16">
          <div className="settings-card-title mb-8"><i className="ti ti-calendar-event" /> Interview History</div>
          {rounds.length === 0 ? (
            <p className="text-sm text-[var(--on-variant)]">No interview recorded yet.</p>
          ) : (
            [...rounds].reverse().map(r => (
              <RoundCard key={`${r.id}-${r.updated_at}`} candidateId={candidate.id} round={r} canEdit={editable}
                onSaved={u => setRounds(prev => prev.map(x => x.id === u.id ? u : x))} />
            ))
          )}
          <div className="settings-card-title mt-16 mb-8"><i className="ti ti-history" /> Activity</div>
        </div>
      )}
      {loading ? (
        <div className="text-center py-6"><i className="ti ti-loader-2 spin text-2xl" /></div>
      ) : logs.length === 0 ? (
        <p className="text-center text-[var(--on-variant)]">No activity yet.</p>
      ) : (
        <div className="timeline">
          {logs.map(l => (
            <div key={l.id} className="tl-item">
              <div className={`tl-dot tl-${l.log_type}`}><i className={`ti ${LOG_ICON[l.log_type]}`} /></div>
              <div className="tl-body">
                <div className="tl-title">{l.title}</div>
                {l.description && <div className="tl-desc">{l.description}</div>}
                <div className="tl-time">{fmtDateTime(l.created_at)}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
