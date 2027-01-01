"use client";

import { useRef, useState } from "react";
import DocumentLockNote from "@/components/documents/DocumentLockNote";
import SecretNumberField from "@/components/documents/SecretNumberField";
import FieldError from "@/components/shared/FieldError";
import { useT } from "@/hooks/useI18n";
import { useIfscLookup } from "@/hooks/useIfscLookup";
import { NUMBER_RULES } from "@/lib/statutoryNumbers";
import { markField, type StatutoryDraft, type StatutoryFieldsProps } from "./statutoryDraft";

const IFSC = /^[A-Z]{4}0[A-Z0-9]{6}$/;
type LookupStatus = "idle" | "checking" | "found" | "not_found";

interface Props extends StatutoryFieldsProps {
  /** The newest form values. The lookup answers seconds later, so what was typed meanwhile is judged on these, not on an old render. */
  getLatest: () => StatutoryDraft;
}

/** Looks the bank up for a complete IFSC and fills the bank name and branch that are still empty; it never replaces typed text. */
function useIfscFill(getLatest: Props["getLatest"], onPatch: Props["onPatch"]) {
  const { lookup } = useIfscLookup();
  const latestCode = useRef("");
  const [status, setStatus] = useState<LookupStatus>("idle");
  function setIfsc(raw: string) {
    const code = raw.toUpperCase();
    onPatch({ ifsc_code: code });
    latestCode.current = code;
    if (!IFSC.test(code)) { setStatus("idle"); return; }
    setStatus("checking");
    void lookup(code).then(info => {
      if (latestCode.current !== code) return;
      if (!info) { setStatus("not_found"); return; }
      setStatus("found");
      const patch: Partial<StatutoryDraft> = {};
      if (info.bank && !getLatest().bank_name.trim()) patch.bank_name = info.bank;
      const branchAddress = [info.branch, info.address, info.city, info.state].filter(Boolean).join(", ");
      if (branchAddress && !getLatest().bank_branch_address.trim()) patch.bank_branch_address = branchAddress;
      if (Object.keys(patch).length > 0) onPatch(patch);
    });
  }
  return { status, setIfsc };
}

function LookupHint({ status }: { status: LookupStatus }) {
  const t = useT();
  if (status === "checking") return <div className="hint">{t("Looking up bank…")}</div>;
  if (status === "found") return <div className="hint" style={{ color: "var(--success, #16a34a)" }}>{t("Bank and branch found — filled in below.")}</div>;
  // Amber, not red: a well-formed code the lookup does not know is still accepted.
  if (status === "not_found") return <div className="hint" style={{ color: "var(--warn, #b45309)" }}>{t("Couldn't auto-fill bank details for this code — it's still accepted, just enter the bank name/branch manually below.")}</div>;
  return null;
}

export default function BankAccountSection({ value, onPatch, errors, onFile, lockFor, revealFor, getLatest }: Props) {
  const t = useT();
  const { status, setIfsc } = useIfscFill(getLatest, onPatch);
  return (
    <>
      <div className="sechead">{t("BANK ACCOUNT")}</div>
      <div className="g3">
        <div {...markField("account_holder_name", errors)}>
          <label>{t("Account holder name")} <span className="req">*</span></label>
          <input value={value.account_holder_name} onChange={event => onPatch({ account_holder_name: event.target.value })} placeholder={t("Should match the PAN name")} className="finput" />
          <FieldError message={errors.account_holder_name} />
        </div>
        <div {...markField("account_number", errors)}>
          <SecretNumberField label={t("Account number")} isRequired value={value.account_number} onChange={account_number => onPatch({ account_number })}
            rule={NUMBER_RULES.account_number} onFile={onFile.account_number} error={errors.account_number} lock={lockFor("account_number")}
            onReveal={revealFor("account_number")} />
        </div>
        <div className="f">
          <label>{t("Account type")}</label>
          <select value={value.account_type} onChange={event => onPatch({ account_type: event.target.value })} className="finput">
            <option value="savings">{t("Savings")}</option>
            <option value="current">{t("Current")}</option>
          </select>
        </div>
        <div {...markField("ifsc_code", errors)}>
          <label>{t("IFSC code")} <span className="req">*</span></label>
          <input value={value.ifsc_code} onChange={event => setIfsc(event.target.value)} placeholder="HDFC0001234" maxLength={11} disabled={lockFor("ifsc_code") !== undefined} className="finput" />
          <FieldError message={errors.ifsc_code} />
          {status === "idle" && value.ifsc_code === "" && onFile.ifsc_code && <div className="hint">{t("On file: {masked}. Leave blank to keep it.", { masked: onFile.ifsc_code })}</div>}
          <LookupHint status={status} />
          <DocumentLockNote lock={lockFor("ifsc_code")} />
        </div>
        <div className="f">
          <label>{t("Bank name")}</label>
          <input value={value.bank_name} onChange={event => onPatch({ bank_name: event.target.value })} placeholder={t("e.g. HDFC Bank")} className="finput" />
        </div>
        <div className="f">
          <label>{t("Branch / address")}</label>
          <input value={value.bank_branch_address} onChange={event => onPatch({ bank_branch_address: event.target.value })} placeholder={t("Auto-filled from IFSC, or enter manually")} className="finput" />
        </div>
      </div>
    </>
  );
}
