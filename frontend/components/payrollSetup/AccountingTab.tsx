"use client";

// Accounting for the new engine (shadow): the GL mapping and the journals. The account codes for Payroll Payable, Bank and Rounding, and the
// switch "post the accrual when an entry is submitted", are under Settings.

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import GlMappingPanel from "./GlMappingPanel";
import JournalsPanel from "./JournalsPanel";

interface AccountingTabProps { canEdit: boolean }

export default function AccountingTab({ canEdit }: AccountingTabProps) {
  const t = useT();
  const [part, setPart] = useState<"mapping" | "journals">("mapping");
  return (
    <div>
      <div className="seg" role="group" aria-label={t("Accounting")} style={{ marginBottom: 12 }}>
        <button type="button" aria-pressed={part === "mapping"} onClick={() => setPart("mapping")}>{t("GL mapping")}</button>
        <button type="button" aria-pressed={part === "journals"} onClick={() => setPart("journals")}>{t("Journals")}</button>
      </div>
      {part === "mapping" ? <GlMappingPanel canEdit={canEdit} /> : <JournalsPanel />}
    </div>
  );
}
