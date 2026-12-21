"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { fieldError, useCompanyCodePf } from "@/hooks/useCompanyCodePf";
import PfOverrideFields from "./PfOverrideFields";
import PfEffectiveTable from "./PfEffectiveTable";
import PfResetPanel from "./PfResetPanel";

interface Props {
  branchId: string;
  branchName: string;
  /** Called after a save or reset, so the company code list can show its new state. */
  onSaved: () => void;
}

/** Provident Fund for one company code: the dated override form, the configuration in effect and its history.
 *  Render it with key={branchId}: switching company code starts a fresh form, so nothing is saved to the wrong one. */
export default function CompanyCodePfCard({ branchId, branchName, onSaved }: Props) {
  const t = useT();
  const pf = useCompanyCodePf(branchId);
  const [resetting, setResetting] = useState(false);
  const config = pf.config;
  const hasOverride = Boolean(config?.override_effective_from);
  const nextChange = config?.scheduled[0] ?? null;   // a saved override that starts after today

  async function save() {
    if (await pf.save(t("PF configuration saved."))) onSaved();
  }

  async function reset(effectiveFrom: string, reason: string) {
    if (await pf.reset(effectiveFrom, reason || t("Reset to system defaults."), t("PF configuration reset to the system defaults."))) {
      setResetting(false);
      onSaved();
    }
  }

  if (pf.loading && !config) {
    return <div className="py-8 text-center text-[var(--outline)]"><i className="ti ti-loader-2 animate-spin" aria-hidden /> {t("Loading…")}</div>;
  }
  if (!config) {
    return <div role="alert" className="px-4 py-3 rounded-lg bg-[var(--error-c)] text-[var(--error)] text-sm">{pf.loadError || t("Could not load the PF configuration.")}</div>;
  }

  return (
    <section aria-labelledby="pf-card-title" className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id="pf-card-title" className="text-[12px] font-bold text-[var(--on-variant)] uppercase tracking-wider">{t("Provident Fund (PF)")}</h3>
          <p className="text-[12px] text-[var(--outline)] mt-0.5">
            {hasOverride
              ? t("Company code override in force from {date}", { date: config.override_effective_from ?? "" })
              : t("Using system defaults")}
          </p>
          {nextChange && (
            <p className="text-[12px] font-medium text-[var(--on-variant)] mt-0.5">
              {t("Saved change scheduled from {date} (see the history below)", { date: nextChange.effective_from })}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-outline btn-sm" onClick={pf.discard} disabled={!pf.dirty || pf.saving}>
            {t("Discard")}
          </button>
          <button type="button" className="btn-outline btn-sm" onClick={() => setResetting(true)}
            disabled={!hasOverride || pf.saving || resetting}>
            <i className="ti ti-restore" aria-hidden /> {t("Reset to System Defaults")}
          </button>
          <button type="button" className="btn-filled btn-sm" onClick={save} disabled={!pf.dirty || pf.saving}
            aria-busy={pf.saving}>
            {pf.saving ? t("Saving…") : <><i className="ti ti-device-floppy" aria-hidden /> {t("Save Override")}</>}
          </button>
        </div>
      </div>

      {pf.notice && (
        <div role={pf.notice.isError ? "alert" : "status"}
          className={`px-4 py-2.5 rounded-lg text-sm font-medium ${pf.notice.isError ? "bg-[var(--error-c)] text-[var(--error)]" : "bg-[var(--success-c)] text-[var(--success)]"}`}>
          {pf.notice.text || t("The PF configuration could not be saved.")}
        </div>
      )}
      {!pf.dirty && !resetting && (
        <p className="text-[12px] text-[var(--outline)]">
          {hasOverride
            ? t("Change a value, or the Effective From date of the override in force, to enable Save Override.")
            : t("Change a value to enable Save Override.")}
        </p>
      )}

      {resetting && (
        <PfResetPanel branchName={branchName} saving={pf.saving} dateError={fieldError(pf.errors, "effective_from")}
          onConfirm={reset} onCancel={() => setResetting(false)} />
      )}

      <PfOverrideFields draft={pf.draft} errors={pf.errors} config={config} disabled={pf.saving} onChange={pf.change} />
      <PfEffectiveTable config={config} />
    </section>
  );
}
