"use client";

// My Profile → Skills & Certificates: the employee's skills (primary ones are set by HR on the employee record). With the
// profile self-edit permission they add skills one by one, each with its certificate if they have one, and remove them;
// without it the list is read-only and HR keeps it up to date, as for the rest of the profile. The server checks both.

import { useRef, useState, type FormEvent } from "react";
import { useT } from "@/hooks/useI18n";
import { useMySkills } from "@/hooks/useMySkills";
import { confirmDialog } from "@/components/DialogProvider";
import { DOC_ACCEPT, fmtBytes } from "./_profileClientData";

interface Props {
  /** employees.edit_own_profile: the same switch that lets someone edit the rest of their own profile. */
  canEdit: boolean;
}

export default function ProfileSkillsCard({ canEdit }: Props) {
  const t = useT();
  const { skills, loading, error, isAdding, addError, add, removingId, removeError, remove } = useMySkills();
  const [skillName, setSkillName] = useState("");
  const [certificate, setCertificate] = useState<File | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  async function handleAdd(event: FormEvent) {
    event.preventDefault();
    if (!skillName.trim()) return;
    if (await add({ skillName, certificate })) {
      // Ready for the next one.
      setSkillName("");
      setCertificate(null);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  async function handleRemove(id: string, name: string) {
    const isConfirmed = await confirmDialog({ body: t("Remove {name} from your skills?", { name }), confirmLabel: t("Remove"), danger: true });
    if (isConfirmed) await remove(id);
  }

  return (
    <div className="card mb-16">
      <div className="card-header">
        <span className="card-title"><i className="ti ti-certificate" />{t("Skills & Certificates")}</span>
      </div>
      <div className="card-body">
        {!canEdit && (
          <p style={{ fontSize: 13, color: "var(--on-variant)", margin: 0 }}>
            {t("Your skills are kept on your employee record by HR. Ask HR to add or change them.")}
          </p>
        )}
        {canEdit && <>
        <form onSubmit={handleAdd} style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-end" }}>
          <div className="field-group" style={{ flex: "1 1 220px", margin: 0 }}>
            <label className="field-label" htmlFor="profile-skill-name">{t("Skill name")}</label>
            <input
              id="profile-skill-name" className="field-input" maxLength={150} value={skillName}
              placeholder={t("e.g. Python, Tally, Forklift operation")}
              onChange={event => setSkillName(event.target.value)}
            />
          </div>
          <div className="field-group" style={{ flex: "1 1 220px", margin: 0 }}>
            <label className="field-label" htmlFor="profile-skill-certificate">{t("Certificate (optional)")}</label>
            <input
              id="profile-skill-certificate" ref={fileInput} type="file" accept={DOC_ACCEPT} className="field-input"
              onChange={event => setCertificate(event.target.files?.[0] ?? null)}
            />
          </div>
          <button type="submit" className="btn btn-filled" disabled={isAdding || !skillName.trim()} suppressHydrationWarning>
            {isAdding ? <><i className="ti ti-loader-2 spin" /> {t("Adding…")}</> : <><i className="ti ti-plus" /> {t("Add")}</>}
          </button>
        </form>
        <div style={{ fontSize: 11, color: "var(--on-variant)", marginTop: 6 }}>{t("PDF, JPG or PNG, up to 5 MB.")}</div>
        </>}

        {[addError, removeError, error].filter(Boolean).map(message => (
          <div key={message} className="alert alert-error" role="alert" style={{ marginTop: 10 }}>
            <i className="ti ti-alert-circle" /> {message}
          </div>
        ))}

        <div style={{ marginTop: 14, borderTop: "1px solid var(--bg-high)" }}>
          {!loading && skills.length === 0 && (
            <p style={{ fontSize: 13, color: "var(--on-variant)", margin: "12px 0 0" }}>
              {canEdit ? t("No skills added yet. Add them one by one, each with its certificate if you have one.") : t("No skills recorded yet.")}
            </p>
          )}
          {skills.map(skill => (
            <div key={skill.id} style={{ display: "flex", alignItems: "center", gap: 10, padding: "10px 0", borderBottom: "1px solid var(--bg-high)" }}>
              <i className={`ti ${skill.certificate_url ? "ti-certificate" : "ti-bulb"}`} style={{ color: skill.certificate_url ? "var(--success)" : "var(--on-variant)" }} />
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: 13, fontWeight: 600, color: "var(--on-bg)" }}>
                  {skill.skill_name}{" "}
                  <span className={skill.is_primary ? "chip brand" : "chip"} style={{ fontSize: 10.5, marginLeft: 4 }}>
                    {skill.is_primary ? t("Primary") : t("Secondary")}
                  </span>
                </div>
                <div style={{ fontSize: 11, color: "var(--on-variant)", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {skill.certificate_url ? `${skill.certificate_name} · ${fmtBytes(skill.certificate_size ?? 0)}` : t("No certificate")}
                </div>
              </div>
              {skill.certificate_url && (
                <a href={skill.certificate_url} target="_blank" rel="noreferrer" className="btn btn-ghost btn-sm" title={t("Preview document")} aria-label={t("Preview document")}>
                  <i className="ti ti-eye" />
                </a>
              )}
              {canEdit && (
                <button
                  type="button" className="btn btn-ghost btn-sm" disabled={removingId === skill.id}
                  title={t("Remove")} aria-label={t("Remove")} onClick={() => handleRemove(skill.id, skill.skill_name)} suppressHydrationWarning
                >
                  <i className={`ti ${removingId === skill.id ? "ti-loader-2 spin" : "ti-trash"}`} />
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
