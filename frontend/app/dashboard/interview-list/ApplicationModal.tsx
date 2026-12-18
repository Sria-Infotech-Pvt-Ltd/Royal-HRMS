"use client";

// What a candidate submitted through an application link: their answers (with the
// labels of the form version they saw) and their resume, opened through the API.

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import Modal from "@/components/Modal";
import type { SubmittedApplication } from "@/lib/applicationForms";
import type { Candidate } from "./_data";

export function ApplicationModal({ candidate, onClose }: { candidate: Candidate; onClose: () => void }) {
  const [data, setData] = useState<SubmittedApplication | null>(null);
  const [error, setError] = useState("");
  const [opening, setOpening] = useState(false);

  useEffect(() => {
    clientApi.get(API.recruitment.application(candidate.id))
      .then(r => setData(r.data?.data ?? null))
      .catch(err => setError((err as { response?: { data?: { message?: string } } })?.response?.data?.message
        ?? "The application could not be loaded."));
  }, [candidate.id]);

  async function openResume(download: boolean) {
    if (!data) return;
    setOpening(true);
    try {
      const res = await clientApi.get(API.recruitment.applicationResume(candidate.id), {
        params: download ? { download: 1 } : undefined, responseType: "blob", timeout: 60000,
      });
      const url = URL.createObjectURL(res.data as Blob);
      if (download || data.resume_type !== "pdf") {
        const a = document.createElement("a");
        a.href = url;
        a.download = data.resume_name || `resume.${data.resume_type || "pdf"}`;
        document.body.appendChild(a);
        a.click();
        a.remove();
      } else {
        window.open(url, "_blank", "noopener");
      }
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch {
      setError("The resume could not be opened. Please try again.");
    } finally {
      setOpening(false);
    }
  }

  return (
    <Modal title={`Application — ${candidate.name}`} onClose={onClose} size="lg"
      footer={<button className="btn btn-ghost" onClick={onClose}>Close</button>}>
      {error && <div className="alert alert-error" style={{ marginBottom: 12 }}><i className="ti ti-alert-circle" /><div>{error}</div></div>}
      {!data && !error && <div className="text-center py-10"><i className="ti ti-loader-2 spin text-3xl" /></div>}
      {data && (
        <>
          <div className="text-sm" style={{ color: "var(--on-variant)", marginBottom: 12 }}>
            Applied {new Date(data.submitted_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
            {" "}for <b>{data.position || candidate.position_applied}</b>
            {data.branch_name ? ` · ${data.branch_name}` : ""} · {data.form_name} (v{data.form_version})
          </div>
          <table>
            <tbody>
              {data.answers.map(a => (
                <tr key={a.key}>
                  <th style={{ width: "40%", textAlign: "left", fontWeight: 500 }}>{a.label}</th>
                  <td style={{ whiteSpace: "pre-line", wordBreak: "break-word" }}>
                    {a.type === "url" && typeof a.value === "string" && /^https?:\/\//i.test(a.value)
                      ? <a href={a.value} target="_blank" rel="noopener noreferrer nofollow">{a.value}</a>
                      : String(a.value)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div style={{ marginTop: 16, display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <strong className="text-sm">Resume:</strong>
            {data.has_resume ? (
              <>
                <span className="text-sm">{data.resume_name}</span>
                {data.resume_type === "pdf" && (
                  <button className="btn btn-ghost btn-sm" onClick={() => openResume(false)} disabled={opening}>
                    <i className="ti ti-eye" /> View
                  </button>
                )}
                <button className="btn btn-ghost btn-sm" onClick={() => openResume(true)} disabled={opening}>
                  <i className="ti ti-download" /> Download
                </button>
              </>
            ) : <span className="text-sm" style={{ color: "var(--on-variant)" }}>Not uploaded</span>}
          </div>
        </>
      )}
    </Modal>
  );
}
