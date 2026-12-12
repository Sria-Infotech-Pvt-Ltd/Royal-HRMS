"use client";

import { useEffect, useRef, useState, type MutableRefObject } from "react";
import { API } from "@/lib/api/endpoints";
import clientApi, { NO_AUTH_RETRY, refreshSession } from "@/lib/clientApi";
import { useToast } from "@/components/ToastProvider";
import Modal from "@/components/Modal";
import { useConfirmDialog } from "@/components/ConfirmDialog";
import {
  MATERIAL_ICON, apiError, conversionInProgress, formatBytes, formatDuration, materialKindLabel, needsVideoLength,
  parseVideoLength, streamingStatus,
  materialsLeavePrompt, parseVideoLink, sessionRefreshMessage, uploadError, uploadFailureMessage, videoExtensions, videoFormatsLabel, videoLengthSeconds, type Course, type Material,
  type MaterialType, type MaterialsLeaveAction, type MaterialsLeavePrompt, type PendingMaterialForm, type VideoUploadLimits,
} from "@/lib/training";
import MaterialPreview from "./MaterialPreview";

// Client-side pre-checks only; the server enforces its own configurable limits. Documents pass
// through the /api proxy (at most 10 MB); the video limit and formats come from the server
// (course.video_upload) — 9 MB when it is missing.
const MAX_DOC_MB = 9;
const MAX_VIDEO_MB = 9;
// While a video is being converted for streaming, the list refreshes this often.
const CONVERSION_POLL_MS = 15_000;

export default function MaterialsEditor({ course, canEdit, onChanged, onContinue, continueLabel, onClose }: {
  course: Course; canEdit: boolean; onChanged: () => void;
  /** Next step (Assign, or Progress for users who can't assign). Materials save as they are added. */
  onContinue?: () => void;
  continueLabel?: string;
  /** Back to the course list. */
  onClose?: () => void;
}) {
  const materials = course.materials ?? [];
  const { showToast } = useToast();
  const { confirm, dialog } = useConfirmDialog();
  const [openId, setOpenId] = useState<string | null>(null);
  // The add form starts open only while the course has no materials.
  const [addOpen, setAddOpen] = useState(materials.length === 0);
  // The add form's unsaved input / upload, so Continue and Done & Close can ask first.
  const pending = useRef<PendingMaterialForm | null>(null);
  const [leave, setLeave] = useState<{ action: MaterialsLeaveAction; prompt: Exclude<MaterialsLeavePrompt, null>; title: string } | null>(null);
  const [leaveBusy, setLeaveBusy] = useState(false);
  const [retrying, setRetrying] = useState<string | null>(null);

  // Streaming conversions finish in the background: refresh until none is queued / running.
  const converting = conversionInProgress(materials);
  useEffect(() => {
    if (!converting) return;
    const t = setInterval(onChanged, CONVERSION_POLL_MS);
    return () => clearInterval(t);
  }, [converting, onChanged]);

  async function retryConversion(m: Material) {
    if (retrying) return;
    setRetrying(m.id);
    try {
      await clientApi.post(API.training.hlsRetry(m.id), {});
      showToast(`"${m.title}" is queued for streaming conversion.`, "success");
    } catch (e) {
      showToast(apiError(e, "The conversion could not be queued. Please try again."), "error");
    } finally {
      setRetrying(null);
      onChanged();
    }
  }

  function applyDetectedLength(m: Material) {
    if (!m.detected_duration_seconds) return;
    confirm({
      title: "Use the Video's Actual Length", confirmLabel: "Use Actual Length",
      message: (
        <>
          <b>{m.title}</b> was entered as <b>{formatDuration(m.duration_seconds)}</b>, but the file is{" "}
          <b>{formatDuration(m.detected_duration_seconds)}</b> long. Progress will be measured against the actual
          length from now on. Employees who already completed it stay completed, and time already watched is kept.
        </>
      ),
      action: async () => {
        try {
          await clientApi.post(API.training.confirmDuration(m.id), {});
          showToast("Video length updated.", "success");
          onChanged();
        } catch (e) {
          showToast(apiError(e, "Failed to update the video length."), "error");
        }
      },
    });
  }

  function go(action: MaterialsLeaveAction) {
    setLeave(null);
    if (action === "continue") onContinue?.(); else onClose?.();
  }

  function requestLeave(action: MaterialsLeaveAction) {
    // Only editors are asked — users who can't add materials (or an archived course) just move on.
    const prompt = canEdit ? materialsLeavePrompt(action, pending.current, materials.length) : null;
    if (prompt) setLeave({ action, prompt, title: pending.current?.title ?? "" }); else go(action);
  }

  async function addThenLeave(action: MaterialsLeaveAction) {
    const form = pending.current;
    if (!form) return go(action);
    setLeaveBusy(true);
    const saved = await form.submit();
    setLeaveBusy(false);
    if (saved) { go(action); return; }
    // Not added (form errors or a failed upload): stay, with the form open to fix it.
    setLeave(null);
    setAddOpen(true);
  }

  async function move(index: number, delta: number) {
    const ids = materials.map(m => m.id);
    const j = index + delta;
    if (j < 0 || j >= ids.length) return;
    [ids[index], ids[j]] = [ids[j], ids[index]];
    try {
      await clientApi.post(API.training.reorder(course.id), { order: ids });
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Failed to reorder."), "error");
    }
  }

  async function patch(m: Material, body: Record<string, unknown>) {
    try {
      await clientApi.patch(API.training.material(m.id), body);
      onChanged();
    } catch (e) {
      showToast(apiError(e, "Failed to save the material."), "error");
    }
  }

  async function setLength(m: Material) {
    const text = window.prompt(`Length of "${m.title}" (minutes:seconds, e.g. 12:30)`);
    if (text == null) return;
    const seconds = parseVideoLength(text);
    if (!seconds) { showToast("Enter the length as minutes:seconds, e.g. 12:30.", "error"); return; }
    await patch(m, { duration_seconds: seconds });
  }

  function remove(m: Material) {
    confirm({
      title: "Remove Material", confirmLabel: "Remove Material", danger: true,
      message: <>Remove <b>{m.title}</b> from this course? Employees&apos; progress history is kept.</>,
      action: async () => {
        try {
          await clientApi.delete(API.training.material(m.id));
          showToast(`"${m.title}" removed.`, "success");
          onChanged();
        } catch (e) {
          showToast(apiError(e, "Failed to remove the material."), "error");
        }
      },
    });
  }

  return (
    <div className="card card-body" data-testid="materials-editor">
      {dialog}
      {materials.length === 0 && (
        <div className="text-[13px] text-[var(--on-variant)] py-3">No learning materials yet.</div>
      )}
      {materials.length > 0 && (
        <div className="text-[12px] text-[var(--on-variant)]" style={{ marginBottom: 6 }}>
          Click a material to preview it.
        </div>
      )}
      {materials.map((m, i) => (
        <div key={m.id} style={{ borderBottom: "1px solid var(--outline-v)" }}>
        <div style={{ display: "flex", gap: 12, alignItems: "center", padding: "10px 0", flexWrap: "wrap" }}>
          <button type="button" onClick={() => setOpenId(openId === m.id ? null : m.id)}
                  aria-expanded={openId === m.id} aria-label={`${openId === m.id ? "Hide" : "Preview"} ${m.title}`}
                  style={{ display: "flex", gap: 12, alignItems: "center", flex: 1, minWidth: 220, textAlign: "left",
                           background: "none", border: 0, padding: 0, cursor: "pointer" }}>
          <i className={`ti ti-chevron-${openId === m.id ? "down" : "right"}`} style={{ fontSize: 16, color: "var(--on-variant)" }} />
          <span className="text-[12px] text-[var(--on-variant)]" style={{ width: 18 }}>{i + 1}.</span>
          <i className={`ti ${MATERIAL_ICON[m.material_type]}`} style={{ fontSize: 20, color: "var(--primary)" }} />
          <div style={{ flex: 1, minWidth: 180 }}>
            <div style={{ fontWeight: 600, fontSize: 13, color: "var(--on-bg)" }}>{m.title}</div>
            <div className="text-[11px] text-[var(--on-variant)]">
              {[materialKindLabel(m), formatBytes(m.file_size), formatDuration(m.duration_seconds),
                m.material_type === "document" && m.min_view_seconds ? `min. ${formatDuration(m.min_view_seconds)} reading` : "",
                !m.is_tracked && m.material_type !== "document"
                  ? (m.allow_manual_completion ? "completion confirmed by employee" : "not trackable — allow confirmation")
                  : ""].filter(Boolean).join(" · ")}
            </div>
          </div>
          </button>
          {canEdit && (
            <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
              {m.hls_status === "failed" && (
                <button className="btn btn-outline btn-sm" onClick={() => retryConversion(m)} disabled={retrying !== null}
                        title="Convert this video for smooth streaming again">
                  <i className={`ti ${retrying === m.id ? "ti-loader-2" : "ti-refresh"}`} />
                  {retrying === m.id ? " Queuing…" : " Retry"}
                </button>
              )}
              {m.is_tracked && !m.duration_seconds && (
                <button className="btn btn-outline btn-sm" onClick={() => setLength(m)}
                        title="Needed to check how much of the video was watched">
                  <i className="ti ti-alert-triangle" /> Set video length
                </button>
              )}
              {course.videos_optional && m.material_type !== "document" ? (
                <span className="badge badge-neutral" title="Course setting: video watching optional">Optional (course setting)</span>
              ) : (
                <label style={{ display: "flex", gap: 4, alignItems: "center", fontSize: 12 }}
                       title={requiredHint(m.material_type, !!course.assessment)}>
                  <input type="checkbox" checked={m.is_required} onChange={e => patch(m, { is_required: e.target.checked })} />
                  {requiredLabel(m.material_type, !!course.assessment)}
                </label>
              )}
              {m.material_type === "external_video" && !m.is_tracked && (
                <label style={{ display: "flex", gap: 4, alignItems: "center", fontSize: 12 }}>
                  <input type="checkbox" checked={m.allow_manual_completion}
                         onChange={e => patch(m, { allow_manual_completion: e.target.checked })} />
                  Allow confirmation
                </label>
              )}
              <button className="btn btn-ghost" style={{ padding: "2px 8px" }} aria-label="Move up" disabled={i === 0}
                      onClick={() => move(i, -1)}><i className="ti ti-arrow-up" /></button>
              <button className="btn btn-ghost" style={{ padding: "2px 8px" }} aria-label="Move down"
                      disabled={i === materials.length - 1} onClick={() => move(i, 1)}><i className="ti ti-arrow-down" /></button>
              <button className="btn btn-ghost" style={{ padding: "2px 8px" }} aria-label="Remove" onClick={() => remove(m)}>
                <i className="ti ti-trash" />
              </button>
            </div>
          )}
        </div>
        <MaterialVideoNotes m={m} canEdit={canEdit} onUseDetected={() => applyDetectedLength(m)} />
        {openId === m.id && (
          <div style={{ padding: "4px 0 16px 46px" }} data-testid="material-preview">
            {m.description && <div className="text-[13px] mb-2">{m.description}</div>}
            <MaterialPreview material={m} />
          </div>
        )}
        </div>
      ))}
      {canEdit && <AddMaterial courseId={course.id} onAdded={onChanged} open={addOpen} pendingRef={pending}
                               onToggle={() => setAddOpen(o => !o)} hasAssessment={!!course.assessment}
                               videosOptional={!!course.videos_optional} videoUpload={course.video_upload} />}

      {(onClose || onContinue) && (
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap",
                      marginTop: 18, paddingTop: 16, borderTop: "1px solid var(--outline-v)" }}>
          <span className="text-[12px] text-[var(--on-variant)]">
            <i className="ti ti-circle-check" style={{ color: "var(--success)" }} /> Materials are saved as soon as they are added.
          </span>
          <div style={{ display: "flex", gap: 10 }}>
            {onClose && (
              <button className="btn btn-outline" onClick={() => requestLeave("close")}>
                <i className="ti ti-check" /> Done &amp; Close
              </button>
            )}
            {onContinue && (
              <button className="btn btn-filled" onClick={() => requestLeave("continue")}>
                {continueLabel ?? "Continue"} <i className="ti ti-arrow-right" />
              </button>
            )}
          </div>
        </div>
      )}

      {leave && (
        <LeaveModal prompt={leave.prompt} action={leave.action} busy={leaveBusy}
                    title={leave.title} continueLabel={continueLabel ?? "Continue"}
                    onCancel={() => { if (leave.prompt === "empty") setAddOpen(true); setLeave(null); }}
                    onLeave={() => go(leave.action)}
                    onAddThenLeave={() => addThenLeave(leave.action)} />
      )}
    </div>
  );
}

/** Confirmation before leaving the Materials step: an upload in progress (wait for it), a material entered but not
 *  added, or (Continue only) a course with no materials yet — which may still be assigned. */
export function LeaveModal({ prompt, action, busy, title, continueLabel, onCancel, onLeave, onAddThenLeave }: {
  prompt: Exclude<MaterialsLeavePrompt, null>; action: MaterialsLeaveAction; busy: boolean; title: string;
  continueLabel: string; onCancel: () => void; onLeave: () => void; onAddThenLeave: () => void;
}) {
  const leaveLabel = action === "continue" ? continueLabel : "Close";
  const heading = prompt === "uploading" ? "Upload in progress"
    : prompt === "unsaved" ? "Material not added yet" : "No learning materials yet";
  return (
    <Modal title={<span><i className={`ti ${prompt === "empty" ? "ti-info-circle" : "ti-alert-triangle"}`} /> {heading}</span>}
           onClose={onCancel} closeDisabled={busy} maxWidth="min(480px, 94vw)" zIndex={1010}
           footer={<>
             {prompt !== "uploading" && (
               <button className="btn btn-ghost" onClick={onCancel} disabled={busy}>
                 {prompt === "empty" ? "Add a material" : "Stay here"}
               </button>
             )}
             {prompt === "unsaved" && (
               <button className="btn btn-outline" onClick={onLeave} disabled={busy}>Discard &amp; {leaveLabel}</button>
             )}
             {prompt === "unsaved" ? (
               <button className="btn btn-filled" onClick={onAddThenLeave} disabled={busy}>
                 {busy ? <><i className="ti ti-loader-2" style={{ animation: "spin 1s linear infinite" }} /> Adding…</>
                       : <><i className="ti ti-plus" /> Add &amp; {leaveLabel}</>}
               </button>
             ) : prompt === "uploading" ? (
               <button className="btn btn-filled" onClick={onCancel}>OK, I&apos;ll wait</button>
             ) : (
               <button className="btn btn-filled" onClick={onLeave}>{leaveLabel} anyway</button>
             )}
           </>}>
      <p style={{ fontSize: 14, margin: 0 }}>
        {prompt === "uploading" && "A material is still uploading. Please wait until it has been added, then continue."}
        {prompt === "unsaved" && (<>
          {title.trim() ? <>&ldquo;<b>{title.trim()}</b>&rdquo; has</> : "The Add learning material form has"}
          {" details that haven't been added to the course. Add it now, or discard it?"}
        </>)}
        {prompt === "empty" && "This course has no learning materials. You can still continue and add materials later."}
      </p>
      {prompt === "unsaved" && busy && (
        <p className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 8, marginBottom: 0 }}>
          Keep this page open until the upload finishes.
        </p>
      )}
    </Modal>
  );
}

/** "Required — must be read/watched before the assessment" (or "to complete the course"). */
export function requiredLabel(kind: MaterialType, hasAssessment: boolean): string {
  return `Required — must be ${kind === "document" ? "read" : "watched"} ${hasAssessment ? "before the assessment" : "to complete the course"}`;
}

function requiredHint(kind: MaterialType, hasAssessment: boolean): string {
  return `Unticked: optional — employees can skip this ${kind === "document" ? "document" : "video"}${
    hasAssessment ? " and still take the assessment" : ""}.`;
}

function AddMaterial({ courseId, onAdded, open, onToggle, hasAssessment, videosOptional, videoUpload, pendingRef }: {
  courseId: string; onAdded: () => void; open: boolean; onToggle: () => void;
  pendingRef?: MutableRefObject<PendingMaterialForm | null>;
  hasAssessment: boolean; videosOptional: boolean; videoUpload?: VideoUploadLimits;
}) {
  const maxVideoMb = videoUpload?.max_mb ?? MAX_VIDEO_MB;
  const videoFormats = videoUpload?.formats;
  const [kind, setKind] = useState<MaterialType>("document");
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [link, setLink] = useState("");
  const [minView, setMinView] = useState("");
  const [durMin, setDurMin] = useState("");
  const [durSec, setDurSec] = useState("");
  const [required, setRequired] = useState(true);
  const [allowConfirm, setAllowConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [pct, setPct] = useState(0);
  const [tried, setTried] = useState(false);
  const { showToast } = useToast();

  const parsed = kind === "external_video" && link ? parseVideoLink(link) : null;
  const titleError = title.trim() ? "" : "Give the material a title.";
  const sourceError = kind === "external_video"
    ? (parsed && "error" in parsed ? parsed.error : link.trim() ? "" : "Paste the video link.")
    : uploadError(file, kind === "video" ? "video" : "document", kind === "video" ? maxVideoMb : MAX_DOC_MB,
                  videoFormats);
  const lengthSeconds = videoLengthSeconds(durMin, durSec);
  // Uploaded videos: the server reads the length from the file when it can (entry = fallback only).
  const autoLength = kind === "video" && !!videoUpload?.detects_length;
  const lengthRequired = !autoLength && needsVideoLength(kind, parsed && !("error" in parsed) ? parsed.provider : null);
  const lengthError = kind === "document" ? ""
    : Number(durSec || 0) > 59 ? "Seconds must be 0–59."
    : lengthRequired && !lengthSeconds ? "Enter the video length." : "";

  async function add(): Promise<boolean> {
    setTried(true);
    if (titleError || sourceError || lengthError) return false;
    setBusy(true);
    setPct(0);
    try {
      if (kind === "external_video") {
        await clientApi.post(API.training.materials(courseId), {
          material_type: kind, title: title.trim(), external_url: link.trim(), is_required: required,
          allow_manual_completion: allowConfirm, duration_seconds: lengthSeconds || null,
        });
      } else {
        const fd = new FormData();
        fd.append("material_type", kind);
        fd.append("title", title.trim());
        fd.append("file", file as File);
        fd.append("is_required", String(required));
        if (kind === "document" && minView) fd.append("min_view_seconds", String(Number(minView) * 60));
        if (kind === "video" && lengthSeconds) fd.append("duration_seconds", String(lengthSeconds));
        // Videos can take many minutes to send: renew the sign-in first, and never resend the file
        // automatically on a 401 (it would upload twice) — the user is asked to try again instead.
        if (kind === "video") {
          try {
            await refreshSession();
          } catch (e) {
            showToast(sessionRefreshMessage(e), "error");
            return false;
          }
        }
        const config = {
          timeout: 0,
          onUploadProgress: (ev: { loaded: number; total?: number }) =>
            setPct(ev.total ? Math.round((ev.loaded / ev.total) * 100) : 0),
          ...(kind === "video" ? NO_AUTH_RETRY : {}),
        };
        await clientApi.post(API.training.materials(courseId), fd, config);
      }
      showToast(`"${title.trim()}" added.`, "success");
      setTitle(""); setFile(null); setLink(""); setMinView(""); setDurMin(""); setDurSec(""); setRequired(true);
      setAllowConfirm(false); setTried(false);
      onAdded();
      return true;
    } catch (e) {
      showToast(kind === "external_video" ? apiError(e, "Failed to add the material.")
                                          : uploadFailureMessage(e, kind === "video" ? maxVideoMb : MAX_DOC_MB), "error");
      return false;
    } finally {
      setBusy(false);
    }
  }

  // Reported to the Materials step (Continue / Done & Close ask before discarding it).
  const dirty = !!(title.trim() || file || link.trim() || minView || durMin || durSec);
  useEffect(() => {
    if (!pendingRef) return;
    pendingRef.current = { dirty, busy, title, submit: add };
  });
  useEffect(() => () => { if (pendingRef) pendingRef.current = null; }, [pendingRef]);

  const untrackedLink = parsed && !("error" in parsed) && parsed.provider === "vimeo";
  const maxMb = kind === "video" ? maxVideoMb : MAX_DOC_MB;
  const mp4Only = !videoExtensions(videoFormats).includes(".webm");
  const CONTROL_HEIGHT = 44;
  const hint = (text: string, error?: string) => (
    <div style={{ minHeight: 18, marginTop: 6, fontSize: 12, lineHeight: "18px" }}
         className={error ? "text-red-600" : "text-[var(--on-variant)]"} role={error ? "alert" : undefined}>
      {error || text}
    </div>
  );

  return (
    <div style={{ marginTop: 16, padding: 18, borderRadius: 12, background: "var(--bg-low)",
                  border: "1px solid var(--outline-v)" }} data-testid="add-material">
      <button type="button" onClick={onToggle} aria-expanded={open}
              style={{ display: "flex", alignItems: "center", gap: 8, width: "100%", background: "none", border: 0,
                       padding: 0, cursor: "pointer", fontWeight: 600, fontSize: 14, color: "var(--on-bg)",
                       marginBottom: open ? 12 : 0 }}>
        <i className={`ti ${open ? "ti-chevron-down" : "ti-plus"}`} style={{ color: "var(--primary)", fontSize: 16 }} />
        Add learning material
        {!open && <span className="text-[12px] text-[var(--on-variant)]" style={{ fontWeight: 400 }}>— click to open</span>}
      </button>
      {open && (<>

      <div role="radiogroup" aria-label="Material type" style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 16 }}>
        {([["document", "ti-file-text", "Document", "PDF, PPTX, DOCX"],
           ["video", "ti-video", "Upload video", videoFormatsLabel(videoFormats)],
           ["external_video", "ti-link", "Video link", "YouTube, Vimeo, .mp4"]] as [MaterialType, string, string, string][])
          .map(([k, icon, label, sub]) => {
            const on = kind === k;
            return (
              <button key={k} type="button" role="radio" aria-checked={on}
                      onClick={() => { setKind(k); setFile(null); setTried(false); }}
                      style={{ display: "flex", alignItems: "center", gap: 8, padding: "8px 14px", borderRadius: 8,
                               cursor: "pointer", background: on ? "#fff" : "transparent",
                               border: `1.5px solid ${on ? "var(--primary)" : "var(--outline-v)"}` }}>
                <i className={`ti ${icon}`} style={{ fontSize: 17, color: on ? "var(--primary)" : "var(--on-variant)" }} />
                <span style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>{label}</span>
                <span className="text-[11px] text-[var(--on-variant)]">{sub}</span>
              </button>
            );
          })}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))", gap: 16,
                    alignItems: "start" }}>
        <div>
          <label className="field-label" htmlFor="am-title">Title *</label>
          <input id="am-title" className="field-input" style={{ height: CONTROL_HEIGHT }} value={title} maxLength={200}
                 placeholder="e.g. Fire safety basics" onChange={e => setTitle(e.target.value)} />
          {hint("Shown to employees in the course", tried ? titleError : "")}
        </div>

        {kind === "external_video" ? (
          <div>
            <label className="field-label" htmlFor="am-link">Video link *</label>
            <input key="link" id="am-link" className="field-input" style={{ height: CONTROL_HEIGHT }} value={link}
                   placeholder="https://www.youtube.com/watch?v=…" onChange={e => setLink(e.target.value)} />
            {hint("Public YouTube, Vimeo or https .mp4 / .webm link", tried ? sourceError : "")}
          </div>
        ) : (
          <div>
            <label className="field-label" htmlFor="am-file">File *</label>
            {/* Own key per type: the file chosen for the other type is cleared. */}
            <input key={`file-${kind}`} id="am-file" type="file" hidden
                   accept={kind === "video" ? (mp4Only ? ".mp4,.m4v,video/mp4" : ".mp4,.webm,.m4v,video/mp4,video/webm")
                                            : ".pdf,.pptx,.docx"}
                   onChange={e => setFile(e.target.files?.[0] ?? null)} />
            <label htmlFor="am-file" className="field-input"
                   style={{ height: CONTROL_HEIGHT, display: "flex", alignItems: "center", gap: 10, cursor: "pointer",
                            padding: "0 8px 0 6px", background: "#fff" }}>
              <span className="btn btn-outline btn-sm" style={{ pointerEvents: "none", flexShrink: 0 }}>
                <i className="ti ti-upload" /> Choose file
              </span>
              <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontSize: 13,
                             color: file ? "var(--on-bg)" : "var(--on-variant)" }}>
                {file ? file.name : "No file chosen"}
              </span>
            </label>
            {hint(kind === "video"
                    ? (mp4Only ? `Max ${maxMb} MB · MP4 (H.264 video, AAC audio)` : `Max ${maxMb} MB · longer videos: use a Video link`)
                    : `Max ${maxMb} MB`,
                  tried ? sourceError : "")}
          </div>
        )}

        {kind === "document" ? (
          <div>
            <label className="field-label" htmlFor="am-min">Minimum reading time</label>
            <input id="am-min" className="field-input" style={{ height: CONTROL_HEIGHT }} inputMode="numeric"
                   placeholder="Minutes (optional)" value={minView}
                   onChange={e => setMinView(e.target.value.replace(/\D/g, ""))} />
            {hint("Employees can confirm reading after this time")}
          </div>
        ) : (
          <div>
            <label className="field-label" htmlFor="am-dur">Video length{lengthRequired ? " *" : ""}</label>
            <div style={{ display: "flex", gap: 8 }}>
              <input id="am-dur" className="field-input" style={{ height: CONTROL_HEIGHT }} inputMode="numeric"
                     placeholder="Minutes" aria-label="Video length minutes" value={durMin} maxLength={4}
                     onChange={e => setDurMin(e.target.value.replace(/\D/g, ""))} />
              <input id="am-dur-sec" className="field-input" style={{ height: CONTROL_HEIGHT }} inputMode="numeric"
                     placeholder="Seconds" aria-label="Video length seconds" value={durSec} maxLength={2}
                     onChange={e => setDurSec(e.target.value.replace(/\D/g, ""))} />
            </div>
            {hint(autoLength ? "Optional — read from the video file automatically"
                  : lengthRequired ? "Required — used to check how much was watched" : "Optional for Vimeo links",
                  tried || Number(durSec || 0) > 59 ? lengthError : "")}
          </div>
        )}
      </div>

      {kind !== "document" && videosOptional ? (
        <div className="text-[12px] text-[var(--on-variant)]" style={{ marginTop: 4 }}>
          <i className="ti ti-info-circle" /> Video watching is optional for this course (course setting).
        </div>
      ) : (
        <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, marginTop: 4 }}
               title={requiredHint(kind, hasAssessment)}>
          <input type="checkbox" checked={required} onChange={e => setRequired(e.target.checked)} />
          {requiredLabel(kind, hasAssessment)}
        </label>
      )}

      {untrackedLink && (
        <label style={{ display: "flex", gap: 8, alignItems: "center", fontSize: 13, marginTop: 4 }}>
          <input type="checkbox" checked={allowConfirm} onChange={e => setAllowConfirm(e.target.checked)} />
          Vimeo playback can&apos;t be tracked — let employees confirm they watched it
        </label>
      )}

      <div style={{ display: "flex", justifyContent: "flex-end", alignItems: "center", gap: 12, marginTop: 14,
                    paddingTop: 14, borderTop: "1px solid var(--outline-v)" }}>
        {busy && kind !== "external_video" && (
          <span className="text-[12px] text-[var(--on-variant)]" role="status">
            {pct >= 100 ? "Upload complete — saving to secure storage…" : `Uploading… ${pct}%`}
          </span>
        )}
        <button className="btn btn-filled" onClick={() => { void add(); }} disabled={busy}>
          <i className="ti ti-plus" /> {busy ? "Saving…" : "Add Material"}
        </button>
      </div>
      </>)}
    </div>
  );
}

/** Under a video row: streaming conversion status (HR) and a length that differs from the file. */
function MaterialVideoNotes({ m, canEdit, onUseDetected }: { m: Material; canEdit: boolean; onUseDetected: () => void }) {
  const status = streamingStatus(m);
  if (!status && !m.duration_mismatch) return null;
  const badge = status?.tone === "success" ? "badge-success" : status?.tone === "error" ? "badge-error" : "badge-info";
  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", padding: "0 0 10px 46px", fontSize: 12 }}
         data-testid="video-notes">
      {status && (
        <span className={`badge ${badge}`} title={m.hls_status === "failed" && m.hls_error ? m.hls_error : undefined}>
          {(m.hls_status === "pending" || m.hls_status === "processing") && <i className="ti ti-loader-2" />} {status.label}
        </span>
      )}
      {m.hls_status === "failed" && m.hls_error && (
        <span className="text-[var(--on-variant)]">{m.hls_error}</span>
      )}
      {m.duration_mismatch && m.detected_duration_seconds && (
        <span style={{ display: "inline-flex", gap: 6, alignItems: "center", color: "var(--warning, #b45309)" }}>
          <i className="ti ti-alert-triangle" />
          Length entered {formatDuration(m.duration_seconds)} · actual {formatDuration(m.detected_duration_seconds)}
          {canEdit && (
            <button type="button" className="btn btn-outline btn-sm" onClick={onUseDetected}>
              Use {formatDuration(m.detected_duration_seconds)}
            </button>
          )}
        </span>
      )}
    </div>
  );
}
