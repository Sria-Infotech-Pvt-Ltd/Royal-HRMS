"use client";

// An IFSC box that says which bank and branch the code belongs to once it is complete, so a wrong code is noticed before it is sent.

import { useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useIfscLookup, type IfscBankInfo } from "@/hooks/useIfscLookup";

const IFSC = /^[A-Z]{4}0[A-Z0-9]{6}$/;

interface IfscInputProps {
  value: string;
  onChange: (value: string) => void;
  maxLength?: number | null;
  id?: string;
  disabled?: boolean;
  /** The bank and branch of a complete code, for a form that fills them in. */
  onFound?: (bank: IfscBankInfo) => void;
}

type Lookup = { status: "idle" | "checking" | "not_found" } | { status: "found"; bank: IfscBankInfo };

export default function IfscInput({ value, onChange, maxLength, id, disabled, onFound }: IfscInputProps) {
  const t = useT();
  const { lookup } = useIfscLookup();
  const [result, setResult] = useState<Lookup>({ status: "idle" });
  const latestCode = useRef(value);

  function change(raw: string) {
    const code = raw.toUpperCase().replace(/[^A-Z0-9]/g, "");
    latestCode.current = code;
    onChange(code);
    if (!IFSC.test(code)) { setResult({ status: "idle" }); return; }
    setResult({ status: "checking" });
    void lookup(code).then(bank => {
      if (latestCode.current !== code) return;   // an older answer is ignored
      setResult(bank ? { status: "found", bank } : { status: "not_found" });
      if (bank) onFound?.(bank);
    });
  }

  return (
    <>
      <input id={id} disabled={disabled} className="field-input" value={value} maxLength={maxLength ?? 11} autoCapitalize="characters" autoComplete="off" placeholder={t("e.g. SBIN0001234")}
        onChange={event => change(event.target.value)} />
      <div role="status" style={{ fontSize: 11.5, marginTop: result.status === "idle" ? 0 : 4, color: result.status === "found" ? "var(--success)" : result.status === "not_found" ? "var(--warn)" : "var(--on-variant)" }}>
        {result.status === "checking" && t("Looking up bank…")}
        {result.status === "found" && [result.bank.bank, result.bank.branch, result.bank.city].filter(Boolean).join(" · ")}
        {result.status === "not_found" && t("No bank was found for this code. Please check it before you send it.")}
      </div>
    </>
  );
}
