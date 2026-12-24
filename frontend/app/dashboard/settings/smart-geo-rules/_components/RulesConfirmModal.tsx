"use client";

// Lists exactly what a save will change (old -> new), then asks to confirm.
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import type { SmartGeoRuleChange } from "@/types/smartGeoRules";

interface RulesConfirmModalProps {
  groupName: string;
  changes: SmartGeoRuleChange[];
  isBusy: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

export default function RulesConfirmModal({ groupName, changes, isBusy, onConfirm, onClose }: RulesConfirmModalProps) {
  const t = useT();
  return (
    <Modal
      title={t("Confirm changes")} onClose={onClose} maxWidth={520} closeDisabled={isBusy}
      footer={
        <>
          <button className="btn btn-ghost" onClick={onClose} disabled={isBusy}>{t("Cancel")}</button>
          <button className="btn btn-filled" onClick={onConfirm} disabled={isBusy}>
            {isBusy ? <><i className="ti ti-loader-2" /> {t("Working…")}</> : t("Save changes")}
          </button>
        </>
      }
    >
      <p style={{ fontSize: 13, margin: "0 0 10px" }}><strong>{groupName}</strong> · {t("These changes will be saved:")}</p>
      <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, display: "grid", gap: 8 }}>
        {changes.map(change => (
          <li key={change.rule.name}>
            <div style={{ fontWeight: 600 }}>{change.rule.label}</div>
            <div style={{ wordBreak: "break-word" }}>{change.oldText} → {change.newText}</div>
          </li>
        ))}
      </ul>
    </Modal>
  );
}
