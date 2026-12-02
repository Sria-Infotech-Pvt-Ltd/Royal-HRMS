"use client";

// Income tax inputs for the new engine (shadow): previous employer income, exemption proofs, and the declaration windows with the
// regime lock date. The slabs themselves are under "Income tax slabs".

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import PreviousIncomePanel from "./PreviousIncomePanel";
import RegimeOverridePanel from "./RegimeOverridePanel";
import TaxProofsPanel from "./TaxProofsPanel";
import TaxWindowPanel from "./TaxWindowPanel";

const PARTS = [
  { key: "previous", label: "Previous employer income" },
  { key: "proofs", label: "Exemption proofs" },
  { key: "windows", label: "Declaration windows" },
  { key: "override", label: "Regime override" },
] as const;
type PartKey = (typeof PARTS)[number]["key"];

interface TaxInputsTabProps { canEdit: boolean }

export default function TaxInputsTab({ canEdit }: TaxInputsTabProps) {
  const t = useT();
  const [part, setPart] = useState<PartKey>("previous");
  return (
    <div>
      <div className="seg" role="group" aria-label={t("Income tax inputs")} style={{ marginBottom: 12 }}>
        {PARTS.map(item => <button key={item.key} type="button" aria-pressed={part === item.key} onClick={() => setPart(item.key)}>{t(item.label)}</button>)}
      </div>
      {part === "previous" && <PreviousIncomePanel canEdit={canEdit} />}
      {part === "proofs" && <TaxProofsPanel />}
      {part === "windows" && <TaxWindowPanel canEdit={canEdit} />}
      {part === "override" && <RegimeOverridePanel />}
    </div>
  );
}
