"use client";

// Settings of the workflow, for HR Admin: the rules, who approves for which company code, and who may change positions directly. Every change is written to the audit log.

import { useState } from "react";
import LoadingState from "@/components/LoadingState";
import { useToast } from "@/components/ToastProvider";
import ToggleSwitch from "@/components/ToggleSwitch";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { usePositionChangeSettings } from "@/hooks/usePositionChangeSettings";
import { parseApiError } from "@/lib/apiError";
import type { PositionChangeSettings } from "@/types/positionChange";
import PositionChangeApprovers from "./PositionChangeApprovers";
import PositionChangeEditors from "./PositionChangeEditors";

const MAX_BACKDATE_LIMIT = 365;   // PositionChangeSettings.MAX_BACKDATE_LIMIT on the server

export default function PositionChangeSettingsPanel() {
  const t = useT();
  const workflow = usePositionChangeSettings();
  const { settings, loading, error } = workflow;
  if (loading && !settings) return <section className="panel"><LoadingState /></section>;
  if (!settings) {
    return (
      <section className="panel pcr-note">
        <p role="alert" style={{ color: "var(--crit)" }}>{t(error ?? "Something went wrong. Please try again.")}</p>
        <button type="button" className="rvbtn" onClick={workflow.refetch}>{t("Retry")}</button>
      </section>
    );
  }
  return (
    <section className="panel">
      <Rules key={`${settings.max_backdate_days}-${settings.can_admin_raise}`} settings={settings} isSaving={workflow.isSaving} onSave={workflow.saveRules} />
      <PositionChangeApprovers settings={settings} isSaving={workflow.isSaving} onAdd={workflow.addApprover} onRemove={workflow.removeApprover} />
      <PositionChangeEditors branches={settings.branches} />
    </section>
  );
}

interface RulesProps {
  settings: PositionChangeSettings;
  isSaving: boolean;
  onSave: (rules: Pick<PositionChangeSettings, "max_backdate_days" | "can_admin_raise">) => Promise<void>;
}

function Rules({ settings, isSaving, onSave }: RulesProps) {
  const t = useT();
  const { showToast } = useToast();
  const [days, setDays] = useState(String(settings.max_backdate_days));
  const [canAdminRaise, setCanAdminRaise] = useState(settings.can_admin_raise);
  const [problem, setProblem] = useState("");
  const isChanged = days !== String(settings.max_backdate_days) || canAdminRaise !== settings.can_admin_raise;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    const wholeDays = /^\d+$/.test(days.trim()) ? Number(days) : -1;
    if (wholeDays < 0 || wholeDays > MAX_BACKDATE_LIMIT) { setProblem(t("Enter a whole number from {min} to {max}.", { min: 0, max: MAX_BACKDATE_LIMIT })); return; }
    setProblem("");
    try {
      await onSave({ max_backdate_days: wholeDays, can_admin_raise: canAdminRaise });
      showToast(t("Settings saved."), "success");
    } catch (failure: unknown) {
      setProblem(t(parseApiError(failure, "The settings could not be saved. Please try again.").message));
    }
  }

  return (
    <form className="pcr-settings" onSubmit={save}>
      <div className="sechead">{t("RULES")}</div>
      <div className="f">
        <label htmlFor="pcr-backdate">{t("How many days back an effective date may be")}</label>
        <input id="pcr-backdate" className="finput" inputMode="numeric" style={{ maxWidth: 120 }} value={days} onChange={event => setDays(event.target.value)} />
        <div className="hint">{t("0 allows only today and later dates.")}</div>
      </div>
      <div className="f">
        <ToggleSwitch checked={canAdminRaise} onChange={setCanAdminRaise} label={t("HR Admin may raise a request for an employee who has no reporting manager")} />
        <div className="hint">{t("Off by default. Each use needs a reason, is recorded separately in the audit log, and is still approved by somebody else.")}</div>
      </div>
      <FieldError message={problem} />
      <div><button type="submit" className="rvbtn pri" disabled={!isChanged || isSaving}>{isSaving ? t("Saving…") : t("Save settings")}</button></div>
    </form>
  );
}
