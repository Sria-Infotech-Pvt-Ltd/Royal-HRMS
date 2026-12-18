"use client";

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { getEffectiveBranch, isUnrestrictedUser } from "@/lib/auth";
import { NAME_RE, POSITION_RE, sanitizeName, sanitizePosition } from "@/lib/candidateValidation";
import {
  Branch, Candidate, INTERVIEW_RESULT_LABELS, InterviewMode, InterviewResult, interviewSchedulePassed, istNow,
  MODE_LABELS, RECRUITMENT_API,
} from "./_data";
import Modal from "@/components/Modal";

interface Props {
  candidate: Candidate;
  branches:  Branch[];
  onClose:   () => void;
  onSaved:   (updated: Candidate) => void;
  /** edit: candidate + current round · schedule: first interview (date required; saving moves the
   *  candidate to Interview Scheduled) · next_round: Schedule Next Interview · reopen: Reopen / Reapply */
  purpose?:  "edit" | "schedule" | "next_round" | "reopen";
}

interface PickerEmployee { uuid: string; id: string; full_name: string }

const MODE_OPTIONS: InterviewMode[] = ["in_person", "video_call", "phone"];
const RESULT_OPTIONS: InterviewResult[] = ["passed", "failed", "on_hold", "no_show", "pending"];
const errMessage = (err: unknown, fallback: string) =>
  (err as { response?: { data?: { message?: string } } })?.response?.data?.message ?? fallback;

export function EditCandidateModal({ candidate, branches, onClose, onSaved, purpose = "edit" }: Props) {
  const user            = useCurrentUser();
  const unrestricted    = isUnrestrictedUser(user);
  const effectiveBranch = getEffectiveBranch(user);
  const myBranch        = branches.find(b => b.branch_name === effectiveBranch);
  const todayStr        = istNow().date;
  // An existing schedule may be corrected to when the interview actually happened (backend:
  // CandidateUpdateSerializer.validate_interview_date); a new one cannot start in the past.
  const correcting      = purpose === "edit" && !!candidate.interview_date;
  // The next round starts empty; the current round's details stay in Interview History.
  const fresh           = purpose === "next_round";

  const [name,           setName]           = useState<string>(candidate.name);
  const [positionApplied,setPositionApplied]= useState<string>(candidate.position_applied);
  const [branch,         setBranch]         = useState<string>(candidate.branch ? String(candidate.branch) : "");

  // Branch-restricted users can't reassign a candidate to another branch — lock
  // the field to their own branch, filling it in if it wasn't already set.
  useEffect(() => {
    if (!unrestricted && !candidate.branch && myBranch) {
      setBranch(String(myBranch.id));
    }
  }, [unrestricted, candidate.branch, myBranch]);
  const [interviewDate,  setInterviewDate]  = useState<string>(
    !fresh && candidate.interview_date ? candidate.interview_date.slice(0, 16) : ""
  );
  const [interviewTime,  setInterviewTime]  = useState<string>(fresh ? "" : candidate.interview_time ?? "");
  const scheduleChanged = interviewDate.slice(0, 10) !== (candidate.interview_date ?? "").slice(0, 10)
    || interviewTime !== (candidate.interview_time ?? "");
  const schedulePassed  = interviewSchedulePassed(interviewDate.slice(0, 10) || null, interviewTime || null);
  const [interviewMode,  setInterviewMode]  = useState<InterviewMode>(candidate.interview_mode ?? "in_person");
  const [meetingLink,    setMeetingLink]    = useState<string>(fresh ? "" : candidate.meeting_link ?? "");
  const [interviewer,    setInterviewer]    = useState<string>(fresh ? "" : candidate.interviewer ?? "");
  const [prevResult,     setPrevResult]     = useState<InterviewResult | "">("");
  const [feedback,       setFeedback]       = useState("");
  const [remarks,        setRemarks]        = useState("");
  const [employees,      setEmployees]      = useState<PickerEmployee[]>([]);
  const [saving,         setSaving]         = useState(false);
  const [error,          setError]          = useState("");

  // Employees for the Interviewer picker — the candidate serializer's
  // `interviewer` field is a straight FK, so it needs the real user uuid,
  // not the human-readable employee_id code `_employee_dict` puts under `id`.
  useEffect(() => {
    clientApi
      .get<{ data: { results: PickerEmployee[] } }>(API.employees.list, { params: { page_size: 200 } })
      .then(r => setEmployees(r.data?.data?.results ?? []))
      .catch(() => {/* non-blocking — user can still save without an interviewer */});
  }, []);

  async function submit(call: () => Promise<{ data: { data: Candidate } }>, fallback: string) {
    setSaving(true);
    setError("");
    try {
      onSaved((await call()).data.data);
    } catch (err: unknown) {
      setError(errMessage(err, fallback));
    } finally {
      setSaving(false);
    }
  }

  // Reopen / Reapply: same candidate record; earlier rounds and the rejection stay in history.
  function handleReopen() {
    const pos = positionApplied.trim();
    if (!pos || !POSITION_RE.test(pos)) {
      setError("Enter the position applied — letters, spaces and & / . - only.");
      return;
    }
    if (unrestricted && !branch) {
      setError("Please select a branch.");
      return;
    }
    return submit(() => RECRUITMENT_API.reopen(candidate.id, {
      position_applied: pos,
      branch:           branch ? Number(branch) : null,
      remarks:          remarks.trim(),
    }), "Failed to reopen the application.");
  }

  // Schedule Next Interview: closes the current round with its outcome and starts the next one.
  function handleNextRound() {
    const date = interviewDate.slice(0, 10);
    if (!date) {
      setError("Select the interview date.");
      return;
    }
    if (date < todayStr) {
      setError("Interview date cannot be in the past.");
      return;
    }
    return submit(() => RECRUITMENT_API.scheduleNext(candidate.id, {
      interview_date: date,
      interview_time: interviewTime || null,
      interview_mode: interviewMode,
      meeting_link:   interviewMode === "video_call" ? meetingLink.trim() : "",
      interviewer:    interviewer || null,
      ...(prevResult ? { previous_result: prevResult } : {}),
      ...(feedback.trim() ? { previous_feedback: feedback.trim() } : {}),
      ...(remarks.trim() ? { previous_remarks: remarks.trim() } : {}),
    }), "Failed to schedule the next interview.");
  }

  async function handleSave() {
    if (purpose === "reopen") return handleReopen();
    if (purpose === "next_round") return handleNextRound();
    const trimmedName = name.trim();
    const trimmedPosition = positionApplied.trim();
    if (!trimmedName || !trimmedPosition) {
      setError("Name and position are required.");
      return;
    }
    if (!NAME_RE.test(trimmedName)) {
      setError("Full name can only contain letters, spaces, apostrophes, hyphens, and periods — no numbers or special characters.");
      return;
    }
    if (!POSITION_RE.test(trimmedPosition)) {
      setError("Position applied can only contain letters, spaces, and & / . - — no numbers or other special characters.");
      return;
    }
    // Only unrestricted users actually pick a branch here — everyone else's
    // field is locked/read-only and the backend resolves their branch itself
    // (CandidateDetailView.put), so this required-check would otherwise block
    // a legitimate submission whenever the best-effort name-match above
    // hasn't resolved `branch` yet (branches list still loading, etc.).
    if (unrestricted && !branch) {
      setError("Please select a branch.");
      return;
    }
    const formattedDate     = interviewDate ? interviewDate.slice(0, 10) : "";
    if (purpose === "schedule" && !formattedDate) {
      setError("Select the interview date.");
      return;
    }
    if (!correcting && formattedDate && formattedDate < todayStr) {
      setError("Interview date cannot be in the past.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      // Interview-scheduled notification (with calendar invite) is sent
      // automatically by the backend whenever interview_date/interview_time/
      // meeting_link changes (see _fire_interview_date_emails_if_needed) —
      // no separate client-triggered send needed here. There used to be one,
      // which meant the candidate got the same email twice.
      const res = await RECRUITMENT_API.update(candidate.id, {
        name:             name.trim(),
        position_applied: positionApplied.trim(),
        branch:           branch ? Number(branch) : null,
        interview_date:   formattedDate || null,
        interview_time:   interviewTime || null,
        interview_mode:   interviewMode,
        meeting_link:     interviewMode === "video_call" ? meetingLink.trim() : "",
        interviewer:      interviewer || null,
      });

      onSaved(res.data?.data ?? {
        ...candidate,
        name:             name.trim(),
        position_applied: positionApplied.trim(),
        branch:           branch ? Number(branch) : null,
        interview_date:   formattedDate || null,
        interview_time:   interviewTime || null,
        interview_mode:   interviewMode,
        meeting_link:     interviewMode === "video_call" ? meetingLink.trim() : "",
        interviewer:      interviewer || null,
      });
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { message?: string } } })
        ?.response?.data?.message ?? "Failed to save changes.";
      setError(msg);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={
        <div>
          <div className="modal-title">
            {purpose === "next_round" ? "Schedule Next Interview"
              : purpose === "schedule" ? "Schedule Interview"
              : purpose === "reopen" ? "Reopen / Reapply" : "Edit Interview Details"}
          </div>
          <p style={{ fontSize: 12, color: "var(--on-variant)", margin: "2px 0 0" }}>{candidate.email}</p>
        </div>
      }
      onClose={onClose}
      maxWidth={520}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} suppressHydrationWarning>
            Cancel
          </button>
          <button className="btn btn-filled" onClick={handleSave} suppressHydrationWarning
            disabled={saving || (purpose === "next_round" ? !interviewDate
              : purpose === "reopen" ? !positionApplied.trim() || (unrestricted && !branch)
              : !branch || !name.trim() || !positionApplied.trim() || (purpose === "schedule" && !interviewDate))}>
            {saving ? <><i className="ti ti-loader-2 spin" /> Saving…</>
              : purpose === "next_round" || purpose === "schedule" ? <><i className="ti ti-calendar-plus" /> Schedule Interview</>
              : purpose === "reopen" ? <><i className="ti ti-refresh" /> Reopen Application</>
              : <><i className="ti ti-device-floppy" /> Save Changes</>}
          </button>
        </>
      }
    >
          {error && (
            <div className="alert alert-error mb-16">
              <i className="ti ti-alert-circle" /><div>{error}</div>
            </div>
          )}

          {purpose === "schedule" && (
            <div className="alert alert-info mb-16">
              <i className="ti ti-info-circle" />
              <div>Saving moves the candidate to <b>Interview Scheduled</b> and sends the interview invitation.
                The status does not change until the interview details are saved.</div>
            </div>
          )}

          {purpose === "reopen" && (
            <div className="alert alert-info mb-16">
              <i className="ti ti-info-circle" />
              <div>The candidate returns to <b>Pending</b> on the same record. The previous application,
                rejection and interview rounds stay in Interview History. Schedule the new interview with Edit.</div>
            </div>
          )}

          {purpose !== "next_round" && (
          <div className="form-row cols-2">
            {purpose === "edit" && (
            <div className="field-group">
              <label className="field-label">Full Name *</label>
              <input className="field-input" value={name} onChange={e => setName(sanitizeName(e.target.value))} suppressHydrationWarning />
            </div>
            )}
            <div className="field-group">
              <label className="field-label">Position Applied *</label>
              <input className="field-input" value={positionApplied} onChange={e => setPositionApplied(sanitizePosition(e.target.value))} suppressHydrationWarning />
            </div>
          </div>
          )}

          {purpose === "next_round" && (
            <div className="settings-card mb-16">
              <div className="settings-card-title mb-8">Outcome of the current round</div>
              <div className="field-group">
                <label className="field-label">Result</label>
                <select className="field-input field-select" value={prevResult}
                  onChange={e => setPrevResult(e.target.value as InterviewResult | "")} suppressHydrationWarning>
                  <option value="">— Keep as recorded —</option>
                  {RESULT_OPTIONS.map(r => <option key={r} value={r}>{INTERVIEW_RESULT_LABELS[r]}</option>)}
                </select>
              </div>
              <div className="field-group">
                <label className="field-label">Feedback</label>
                <textarea className="field-input" rows={2} maxLength={2000} value={feedback}
                  onChange={e => setFeedback(e.target.value)} suppressHydrationWarning />
              </div>
            </div>
          )}

          {purpose !== "next_round" && (
          <div className="field-group mb-16">
            <label className="field-label">Branch <span style={{ color: "var(--error)" }}>*</span></label>
            {unrestricted ? (
              <select className="field-input field-select" value={branch}
                onChange={e => setBranch(e.target.value)} suppressHydrationWarning>
                <option value="">Select branch</option>
                {branches.map(b => (
                  <option key={b.id} value={b.id}>{b.branch_name} ({b.branch_code})</option>
                ))}
              </select>
            ) : (
              <input className="field-input" value={effectiveBranch} disabled readOnly suppressHydrationWarning />
            )}
          </div>
          )}

          {purpose !== "reopen" && (<>

          <div className="form-row cols-2">
            <div className="field-group">
              <label className="field-label">Interview Date{purpose === "schedule" && <span style={{ color: "var(--error)" }}> *</span>}</label>
              <input type="date" className="field-input"
                min={correcting ? undefined : todayStr}
                value={interviewDate.slice(0, 10)}
                onChange={e => setInterviewDate(e.target.value)}
                suppressHydrationWarning />
              {interviewDate && (fresh || !candidate.interview_date) && !schedulePassed && (
                <p style={{ fontSize: 11, color: "var(--info, #0284c7)", marginTop: 5, display: "flex", alignItems: "center", gap: 5 }}>
                  <i className="ti ti-mail" /> An interview invitation email will be sent to the candidate.
                </p>
              )}
              {!fresh && scheduleChanged && schedulePassed && (
                <p style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 5, display: "flex", alignItems: "center", gap: 5 }}>
                  <i className="ti ti-info-circle" /> This time has already passed, so no invitation email will be sent.
                </p>
              )}
            </div>
            <div className="field-group">
              <label className="field-label">Interview Time</label>
              <input type="time" className="field-input"
                value={interviewTime}
                onChange={e => setInterviewTime(e.target.value)}
                suppressHydrationWarning />
            </div>
          </div>

          <div className="form-row cols-2">
            <div className="field-group">
              <label className="field-label">Interview Mode</label>
              <select className="field-input field-select" value={interviewMode}
                onChange={e => setInterviewMode(e.target.value as InterviewMode)} suppressHydrationWarning>
                {MODE_OPTIONS.map(m => (
                  <option key={m} value={m}>{MODE_LABELS[m]}</option>
                ))}
              </select>
            </div>
            {interviewMode === "video_call" && (
              <div className="field-group">
                <label className="field-label">Meeting Link</label>
                <input type="url" className="field-input" placeholder="https://meet.google.com/..."
                  value={meetingLink}
                  onChange={e => setMeetingLink(e.target.value)}
                  suppressHydrationWarning />
              </div>
            )}
          </div>

          <div className="field-group">
            <label className="field-label">Interviewer</label>
            <select className="field-input field-select" value={interviewer}
              onChange={e => setInterviewer(e.target.value)} suppressHydrationWarning>
              <option value="">— Select interviewer —</option>
              {employees.map(e => (
                <option key={e.uuid} value={e.uuid}>{e.full_name} ({e.id})</option>
              ))}
            </select>
          </div>
          </>)}

          {(purpose === "reopen" || purpose === "next_round") && (
            <div className="field-group">
              <label className="field-label">{purpose === "reopen" ? "Remarks" : "Remarks on the current round"}</label>
              <textarea className="field-input" rows={2} maxLength={2000} value={remarks}
                onChange={e => setRemarks(e.target.value)} suppressHydrationWarning />
            </div>
          )}
    </Modal>
  );
}
