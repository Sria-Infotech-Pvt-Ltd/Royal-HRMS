"use client";

// Public job application page — no login. Reached through a link or QR code HR
// shares (Interview List → Application Links). Works for any company with the
// Recruitment module; the Company ID in the URL selects the company.

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams } from "next/navigation";
import { API_BASE } from "@/lib/config";
import ApplicationFormFields from "@/components/ApplicationFormFields";
import {
  carryOverAnswers, validateAnswers,
  type Answers, type AnswerValue, type PublicFormPayload,
} from "@/lib/applicationForms";

type Phase = "loading" | "ready" | "submitting" | "done" | "closed";

interface ApiEnvelope<T> { message?: string; data?: T }
interface ErrorData { field?: string; code?: string; form?: PublicFormPayload }

export default function PublicApplicationPage() {
  const params = useParams<{ company: string; token: string }>();
  const endpoint = `${API_BASE}/public/apply/${encodeURIComponent(params.company)}/${encodeURIComponent(params.token)}/`;

  const [phase, setPhase]         = useState<Phase>("loading");
  const [payload, setPayload]     = useState<PublicFormPayload | null>(null);
  const [answers, setAnswers]     = useState<Answers>({});
  const [resume, setResume]       = useState<File | null>(null);
  const [errors, setErrors]       = useState<Record<string, string>>({});
  const [notice, setNotice]       = useState("");
  const [closedMsg, setClosedMsg] = useState("");
  const [doneMsg, setDoneMsg]     = useState("");
  const honeypot = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setPhase("loading");
    try {
      const res = await fetch(endpoint, { credentials: "omit", cache: "no-store" });
      const body = (await res.json().catch(() => ({}))) as ApiEnvelope<PublicFormPayload>;
      if (!res.ok || !body.data) {
        setClosedMsg(body.message || "This application link is not available.");
        setPhase("closed");
        return;
      }
      setPayload(body.data);
      setPhase("ready");
    } catch {
      setClosedMsg("The form could not be loaded. Check your internet connection and try again.");
      setPhase("closed");
    }
  }, [endpoint]);

  useEffect(() => { load(); }, [load]);

  function setAnswer(key: string, value: AnswerValue) {
    setAnswers(prev => ({ ...prev, [key]: value }));
    setErrors(prev => { const { [key]: _gone, ...rest } = prev; return rest; });
  }

  function focusFirstError(errs: Record<string, string>) {
    const first = payload?.form.fields.find(f => errs[f.key]);
    if (first) document.getElementById(`apf-${first.key}`)?.focus();
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!payload || phase === "submitting") return;
    const errs = validateAnswers(payload.form.fields, answers, resume, payload.resume.max_bytes);
    setErrors(errs);
    if (Object.keys(errs).length) { focusFirstError(errs); return; }

    const data = new FormData();
    data.append("answers", JSON.stringify(answers));
    data.append("form_version", String(payload.form.version));
    data.append("fill_token", payload.fill_token);
    data.append("website", honeypot.current?.value ?? "");
    if (resume && payload.form.fields.some(f => f.type === "file")) data.append("resume", resume);

    setPhase("submitting");
    setNotice("");
    try {
      const res = await fetch(endpoint, { method: "POST", body: data, credentials: "omit" });
      const body = (await res.json().catch(() => ({}))) as ApiEnvelope<ErrorData>;
      if (res.ok) {
        setDoneMsg(body.message || "Thank you for applying. We have received your application.");
        setPhase("done");
        return;
      }
      const info = body.data ?? {};
      if (res.status === 409 && info.form) {
        // The form changed (or the page was open too long): show the current form,
        // keep every answer that still fits, and ask the candidate to check and resend.
        const fresh = info.form;
        setPayload(fresh);
        setAnswers(prev => carryOverAnswers(prev, fresh.form.fields));
        if (!fresh.form.fields.some(f => f.type === "file")) setResume(null);
        setErrors(validateAnswers(fresh.form.fields, carryOverAnswers(answers, fresh.form.fields),
          resume, fresh.resume.max_bytes));
        setNotice(body.message || "Please review the form and submit again.");
        setPhase("ready");
        return;
      }
      if (res.status === 404 || res.status === 410) {
        setClosedMsg(body.message || "This application link is no longer accepting applications.");
        setPhase("closed");
        return;
      }
      if (res.status === 429) {
        setNotice("Too many attempts from this network. Please wait a while and try again.");
      } else if (info.field) {
        const errs = { [info.field]: body.message || "Please check this field." };
        setErrors(errs);
        focusFirstError(errs);
      } else {
        setNotice(body.message || "Your application could not be sent. Please try again.");
      }
      setPhase("ready");
    } catch {
      setNotice("Your application could not be sent. Check your internet connection and try again.");
      setPhase("ready");
    }
  }

  const company = payload?.company;

  return (
    <main style={{ minHeight: "100vh", background: "var(--bg-low, #f5f7fb)", padding: "24px 12px 48px" }}>
      <div style={{ maxWidth: 640, margin: "0 auto" }}>
        <header style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 16 }}>
          {company?.logo_url
            // eslint-disable-next-line @next/next/no-img-element -- company logo from its own storage URL
            ? <img src={company.logo_url} alt="" style={{ maxHeight: 48, maxWidth: 160, objectFit: "contain" }} />
            : null}
          <div style={{ fontWeight: 600, fontSize: "1.1rem" }}>{company?.name || "Careers"}</div>
        </header>

        <div className="card" style={{ padding: "20px 18px" }}>
          {phase === "loading" && (
            <div className="text-center py-10" aria-live="polite">
              <i className="ti ti-loader-2 spin text-3xl" /><div className="sr-only">Loading…</div>
            </div>
          )}

          {phase === "closed" && (
            <div className="empty-state" role="status">
              <i className="ti ti-link-off" />
              <h3>{closedMsg}</h3>
              <p>If you think this is a mistake, contact the company that shared this link.</p>
            </div>
          )}

          {phase === "done" && (
            <div className="empty-state" role="status">
              <i className="ti ti-circle-check" style={{ color: "var(--success)" }} />
              <h3>{doneMsg}</h3>
              <p>You can close this page now.</p>
            </div>
          )}

          {(phase === "ready" || phase === "submitting") && payload && (
            <form onSubmit={submit} noValidate>
              <h1 style={{ fontSize: "1.25rem", fontWeight: 600, margin: 0 }}>Apply for {payload.position}</h1>
              <div className="text-sm" style={{ color: "var(--on-variant)", margin: "4px 0 12px" }}>
                {payload.form.name}{payload.branch_name ? ` · ${payload.branch_name}` : ""}
              </div>
              {payload.form.description && (
                <p className="text-sm" style={{ whiteSpace: "pre-line", marginBottom: 16 }}>{payload.form.description}</p>
              )}
              {notice && (
                <div className="alert alert-warn" role="alert" style={{ marginBottom: 16 }}>
                  <i className="ti ti-alert-triangle" /><div>{notice}</div>
                </div>
              )}

              <ApplicationFormFields
                fields={payload.form.fields} answers={answers} onChange={setAnswer}
                resume={resume} onResume={f => { setResume(f); setErrors(p => { const { resume: _r, ...rest } = p; return rest; }); }}
                errors={errors} accept={payload.resume.accept} disabled={phase === "submitting"} />

              {/* Honeypot: hidden from people and screen readers; bots tend to fill it. */}
              <div aria-hidden="true" style={{ position: "absolute", left: -10000, width: 1, height: 1, overflow: "hidden" }}>
                <label htmlFor="apf-website">Website</label>
                <input id="apf-website" ref={honeypot} name="website" type="text" tabIndex={-1} autoComplete="off" />
              </div>

              <button type="submit" className="btn btn-filled" style={{ width: "100%", justifyContent: "center", marginTop: 8 }}
                disabled={phase === "submitting"}>
                {phase === "submitting"
                  ? <><i className="ti ti-loader-2 spin" /> Sending…</>
                  : <><i className="ti ti-send" /> Submit application</>}
              </button>
              <p className="text-xs" style={{ color: "var(--on-variant)", marginTop: 12 }}>
                Your details are shared only with {company?.name || "the company"}&apos;s recruitment team.
              </p>
            </form>
          )}
        </div>

        <footer className="text-xs" style={{ textAlign: "center", color: "var(--on-variant)", marginTop: 16 }}>
          Powered by Royal HRMS
        </footer>
      </div>
    </main>
  );
}
