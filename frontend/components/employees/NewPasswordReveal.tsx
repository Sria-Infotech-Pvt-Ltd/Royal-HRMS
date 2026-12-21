"use client";

// Shown right after Change Password succeeds from Employees: the password the administrator just assigned, with Copy Password,
// so they can pass it to the employee in person or by phone. The server never returns or keeps it. After this dialog closes it
// can still be shown on Organization > Admin Changed Employee Passwords until a refresh or sign-out (lib/oneTimePasswords), then
// never again.

import { useRef, useState } from "react";
import { useT } from "@/hooks/useI18n";
import { copyText } from "@/lib/copyText";

interface Props {
  password: string;
}

export default function NewPasswordReveal({ password }: Props) {
  const t = useT();
  const field = useRef<HTMLInputElement>(null);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");

  async function copy() {
    const isCopied = await copyText(password);
    if (!isCopied) field.current?.select();   // ready for the person to copy it themselves
    setCopyState(isCopied ? "copied" : "failed");
  }

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor="new-password-once" className="field-label">{t("New password")}</label>
      <div style={{ display: "flex", gap: 8 }}>
        <input
          id="new-password-once" ref={field} className="field-input" readOnly value={password}
          style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace", flex: 1 }}
          onFocus={event => event.currentTarget.select()} autoComplete="off" spellCheck={false}
        />
        <button className="rvbtn" type="button" onClick={copy}>
          <i className={`ti ${copyState === "copied" ? "ti-check" : "ti-copy"}`} aria-hidden /> {copyState === "copied" ? t("Copied") : t("Copy Password")}
        </button>
      </div>
      <p role="status" style={{ fontSize: 12.5, color: copyState === "failed" ? "var(--crit)" : "var(--muted)" }}>
        {copyState === "failed"
          ? t("Could not copy. Select the password and copy it yourself.")
          : t("Give it to the employee in person or by phone. After you close this window, you can still see it under Admin Changed Employee Passwords until you refresh the page or sign out.")}
      </p>
    </div>
  );
}
