"use client";

import { useEffect, useState } from "react";
import { API } from "@/lib/api/endpoints";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useMasterList } from "@/hooks/useMasterList";
import type { MasterListState } from "@/components/masterData/MasterDataHint";
import { getEffectiveBranch, isUnrestrictedUser } from "@/lib/auth";
import { NAME_RE, POSITION_RE, sanitizeName, sanitizePosition, todayDateString } from "@/lib/candidateValidation";
import { Branch, Candidate, InterviewMode, MODE_LABELS, RECRUITMENT_API } from "./_data";
import Modal from "@/components/Modal";
import SearchableSelect from "@/components/SearchableSelect";
import DateInput from "@/components/shared/DateInput";
import { useT } from "@/hooks/useI18n";

interface Props {
  candidate: Candidate;
  branches:  Branch[];
  branchList: MasterListState;
  onClose:   () => void;
  onSaved:   (updated: Candidate) => void;
}

interface PickerEmployee { uuid: string; id: string; full_name: string }

const MODE_OPTIONS: InterviewMode[] = ["in_person", "video_call", "phone"];
const todayStr = todayDateString();

export function EditCandidateModal({ candidate, branches, branchList, onClose, onSaved }: Props) {
  const t = useT();
  const user            = useCurrentUser();
  const unrestricted    = isUnrestrictedUser(user);
  const effectiveBranch = getEffectiveBranch(user);
  const myBranch        = branches.find(b => b.branch_name === effectiveBranch);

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
    candidate.interview_date ? candidate.interview_date.slice(0, 16) : ""
  );
  const [interviewTime,  setInterviewTime]  = useState<string>(candidate.interview_time ?? "");
  const [interviewMode,  setInterviewMode]  = useState<InterviewMode>(candidate.interview_mode ?? "in_person");
  const [meetingLink,    setMeetingLink]    = useState<string>(candidate.meeting_link ?? "");
  const [interviewer,    setInterviewer]    = useState<string>(candidate.interviewer ?? "");
  const [saving,         setSaving]         = useState(false);
  const [error,          setError]          = useState("");

  // Employees for the Interviewer picker — the candidate serializer's
  // `interviewer` field is a straight FK, so it needs the real user uuid,
  // not the human-readable employee_id code `_employee_dict` puts under `id`.
  const { rows: employees, list: employeeList } = useMasterList<PickerEmployee>(`${API.employees.list}?page_size=200`);

  async function handleSave() {
    const trimmedName = name.trim();
    const trimmedPosition = positionApplied.trim();
    if (!trimmedName || !trimmedPosition) {
      setError(t("Name and position are required."));
      return;
    }
    if (!NAME_RE.test(trimmedName)) {
      setError(t("Full name can only contain letters, spaces, apostrophes, hyphens, and periods — no numbers or special characters."));
      return;
    }
    if (!POSITION_RE.test(trimmedPosition)) {
      setError(t("Position applied can only contain letters, spaces, and & / . - — no numbers or other special characters."));
      return;
    }
    // Only unrestricted users actually pick a branch here — everyone else's
    // field is locked/read-only and the backend resolves their branch itself
    // (CandidateDetailView.put), so this required-check would otherwise block
    // a legitimate submission whenever the best-effort name-match above
    // hasn't resolved `branch` yet (branches list still loading, etc.).
    if (unrestricted && !branch) {
      setError(t("Please select a Company Code."));
      return;
    }
    const formattedDate     = interviewDate ? interviewDate.slice(0, 10) : "";
    const originalDate      = candidate.interview_date ? candidate.interview_date.slice(0, 10) : "";
    if (formattedDate && formattedDate < todayStr && formattedDate !== originalDate) {
      setError(t("Interview date cannot be in the past."));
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
        ?.response?.data?.message ?? t("Failed to save changes.");
      setError(msg);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      title={
        <div>
          <div className="modal-title">{t("Edit Interview Details")}</div>
          <p style={{ fontSize: 12, color: "var(--on-variant)", margin: "2px 0 0" }}>{candidate.email}</p>
        </div>
      }
      onClose={onClose}
      maxWidth={520}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} suppressHydrationWarning>
            {t("Cancel")}
          </button>
          <button className="btn btn-filled" onClick={handleSave} disabled={saving || !branch || !name.trim() || !positionApplied.trim()} suppressHydrationWarning>
            {saving ? <><i className="ti ti-loader-2 spin" /> {t("Saving…")}</> : <><i className="ti ti-device-floppy" /> {t("Save Changes")}</>}
          </button>
        </>
      }
    >
          {error && (
            <div className="alert alert-error mb-16">
              <i className="ti ti-alert-circle" /><div>{error}</div>
            </div>
          )}

          <div className="form-row cols-2">
            <div className="field-group">
              <label className="field-label">{t("Full Name *")}</label>
              <input className="field-input" value={name} onChange={e => setName(sanitizeName(e.target.value))} suppressHydrationWarning />
            </div>
            <div className="field-group">
              <label className="field-label">{t("Position Applied *")}</label>
              <input className="field-input" value={positionApplied} onChange={e => setPositionApplied(sanitizePosition(e.target.value))} suppressHydrationWarning />
            </div>
          </div>

          <div className="field-group mb-16">
            <label className="field-label">{t("Company Code")} <span style={{ color: "var(--error)" }}>*</span></label>
            {unrestricted ? (
              <SearchableSelect
                value={branch} onChange={setBranch}
                placeholder={t("Select Company Code")}
                options={branches.map(b => ({ value: String(b.id), label: `${b.branch_name} (${b.branch_code})` }))}
                master={{ kind: "branch", list: branchList }}
                inputClassName="field-input"
              />
            ) : (
              <input className="field-input" value={effectiveBranch} disabled readOnly suppressHydrationWarning />
            )}
          </div>

          <div className="form-row cols-2">
            <div className="field-group">
              <label className="field-label">{t("Interview Date")}</label>
              <DateInput className="field-input" min={todayStr} value={interviewDate.slice(0, 10)} onChange={isoDate => setInterviewDate(isoDate)} />
              {interviewDate && !candidate.interview_date && (
                <p style={{ fontSize: 11, color: "var(--info, #0284c7)", marginTop: 5, display: "flex", alignItems: "center", gap: 5 }}>
                  <i className="ti ti-mail" /> {t("An interview invitation email will be sent to the candidate.")}
                </p>
              )}
            </div>
            <div className="field-group">
              <label className="field-label">{t("Interview Time")}</label>
              <input type="time" className="field-input"
                value={interviewTime}
                onChange={e => setInterviewTime(e.target.value)}
                suppressHydrationWarning />
            </div>
          </div>

          <div className="form-row cols-2">
            <div className="field-group">
              <label className="field-label">{t("Interview Mode")}</label>
              <select className="field-input field-select" value={interviewMode}
                onChange={e => setInterviewMode(e.target.value as InterviewMode)} suppressHydrationWarning>
                {MODE_OPTIONS.map(m => (
                  <option key={m} value={m}>{t(MODE_LABELS[m])}</option>
                ))}
              </select>
            </div>
            {interviewMode === "video_call" && (
              <div className="field-group">
                <label className="field-label">{t("Meeting Link")}</label>
                <input type="url" className="field-input" placeholder="https://meet.google.com/..."
                  value={meetingLink}
                  onChange={e => setMeetingLink(e.target.value)}
                  suppressHydrationWarning />
              </div>
            )}
          </div>

          <div className="field-group">
            <label className="field-label">{t("Interviewer")}</label>
            <SearchableSelect
              value={interviewer} onChange={setInterviewer}
              placeholder={t("— Select interviewer —")}
              options={employees.map(e => ({ value: e.uuid, label: `${e.full_name} (${e.id})` }))}
              master={{ kind: "employee", list: employeeList }}
              inputClassName="field-input"
            />
          </div>
    </Modal>
  );
}
