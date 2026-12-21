"use client";

// The New Password column. After this administrator assigns a password, in this tab: masked, with Show / Hide and Copy Password,
// until the page is refreshed or they sign out (no time limit). After that, or for a change made by anyone else, "Not retrievable": no one can read it back.

import { useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useOneTimePassword } from "@/hooks/useOneTimePassword";
import { copyText } from "@/lib/copyText";
import type { EmployeePasswordRow } from "@/types/passwordManagement";

const MASK = "••••••••••";   // always ten, so the length of the password is not given away

export default function NewPasswordCell({ row }: { row: EmployeePasswordRow }) {
  const t = useT();
  const { showToast } = useToast();
  const assigned = useOneTimePassword(row.employee, row.change_id, row.is_assigned_password_current);
  const [shownChangeId, setShownChangeId] = useState<string | null>(null);   // by change, so the next password starts masked

  if (!assigned) return <span className="pwd-none">{t("Not retrievable")}</span>;
  const { password, changeId } = assigned;
  const isShown = shownChangeId === changeId;

  async function copy() {
    if (await copyText(password)) showToast(t("Password copied."), "success");
    else showToast(t("Could not copy. Select the password and copy it yourself."), "error");
  }

  return (
    <>
      <div className="pwd-secret">
        <span className="pwd-value">{isShown ? password : MASK}</span>
        <button type="button" className="pwd-icon" onClick={() => setShownChangeId(isShown ? null : changeId)} aria-pressed={isShown}
          title={isShown ? t("Hide password") : t("Show password")} aria-label={isShown ? t("Hide password") : t("Show password")}>
          <i className={`ti ${isShown ? "ti-eye-off" : "ti-eye"}`} aria-hidden />
        </button>
        <button type="button" className="pwd-icon" onClick={copy} title={t("Copy Password")} aria-label={t("Copy Password")}>
          <i className="ti ti-copy" aria-hidden />
        </button>
      </div>
      <div className="pwd-sub">{t("Until you refresh or sign out")}</div>
    </>
  );
}
