"use client";

import type { ApprovalEmail } from "@/hooks/useApprovalEmail";
import { useT } from "@/hooks/useI18n";
import MasterDataHint from "@/components/masterData/MasterDataHint";

interface Props {
  email:          ApprovalEmail;
  employeeName:   string;
  employeeEmail?: string;
}

/** The approve / reject dialog's notification email: template, the fields it still needs, and a preview. */
export function ApprovalEmailSection({ email, employeeName, employeeEmail }: Props) {
  const t = useT();
  const manualKeys = Object.keys(email.manualVars);

  return (
    <>
      <div className="field-group mb-16">
        <label className="field-label" htmlFor="approval-email-template">{t("Notification Email Template")}</label>
        {email.loading ? (
          <div style={{ fontSize: 13, color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 spin" /> {t("Loading templates…")}
          </div>
        ) : (
          <select
            id="approval-email-template"
            className="field-input field-select"
            value={email.selected?.name ?? ""}
            onChange={e => email.choose(e.target.value)}
          >
            <option value="">{t("Don't notify the employee")}</option>
            {email.groups.map(group => (
              <optgroup key={group.category} label={group.category.charAt(0).toUpperCase() + group.category.slice(1)}>
                {group.templates.map(tpl => (
                  <option key={tpl.name} value={tpl.name}>{tpl.display_name}</option>
                ))}
              </optgroup>
            ))}
          </select>
        )}
        <MasterDataHint kind="emailTemplate" count={email.groups.length} list={email.templateList} />
      </div>

      {manualKeys.length > 0 && (
        <div className="settings-card mb-16">
          <div className="settings-card-title mb-8">{t("Fill in template variables")}</div>
          <div className="form-row cols-2">
            {manualKeys.map(key => (
              <div key={key} className="field-group">
                <label className="field-label">
                  {key.replace(/_/g, " ")} <span style={{ color: "var(--error)" }}>*</span>
                </label>
                <input
                  className="field-input"
                  placeholder={t("Enter {name}", { name: key.replace(/_/g, " ") })}
                  value={email.manualVars[key]}
                  onChange={e => email.setManualVar(key, e.target.value)}
                />
              </div>
            ))}
          </div>
        </div>
      )}

      {email.selected && (
        <div className="settings-card mb-16">
          <div className="settings-card-title mb-8">
            <i className="ti ti-mail" /> {t("Email Preview")}
          </div>
          <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 2 }}>
            <strong>{t("To:")}</strong> {employeeName}{employeeEmail ? ` <${employeeEmail}>` : ""}
          </div>
          <div style={{ fontSize: 12, color: "var(--on-variant)", marginBottom: 10 }}>
            <strong>{t("Subject:")}</strong> {email.subject}
          </div>
          <iframe
            srcDoc={email.html}
            sandbox="allow-same-origin"
            style={{ width: "100%", height: 320, border: "1px solid var(--outline-v)", borderRadius: 6, display: "block" }}
            title={t("Email preview")}
          />
        </div>
      )}
    </>
  );
}
