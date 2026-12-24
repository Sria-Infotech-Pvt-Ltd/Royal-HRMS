"use client";

import { useT } from "@/hooks/useI18n";
import type { NotificationSwitch } from "@/types/notificationCatalog";
import FirebaseStatus from "./FirebaseStatus";
import OptionsPanel from "./OptionsPanel";

interface Props {
  item: NotificationSwitch;
  savingKey: string | null;
  onToggle: (item: NotificationSwitch, value: boolean) => void;
  onOption: (switchKey: string, key: string, value: number | string) => void;
}

export default function SwitchCard({ item, savingKey, onToggle, onOption }: Props) {
  const t = useT();
  const isBusy = savingKey !== null && savingKey.split(".")[0] === item.key;
  const lockHint = t("You do not have permission to change this setting.");
  return (
    <div className={`nt-card${item.value ? " is-on" : ""}${item.canEdit ? "" : " is-locked"}`}>
      <div className="nt-main">
        <div className="nt-lead">
          <div className="nt-tile"><i className={`ti ${item.icon}`} /></div>
          <div style={{ minWidth: 0 }}>
            <div className="nt-title" id={`nt-${item.key}`}>
              {t(item.label)}
              <span className={`nt-pill${item.value ? " is-on" : ""}`}>{item.value ? t("On") : t("Off")}</span>
            </div>
            <div className="nt-desc">{t(item.description)}</div>
            {item.status && <FirebaseStatus status={item.status} />}
            {!item.canEdit && <div className="nt-note is-lock" title={lockHint}><i className="ti ti-lock" /> {lockHint}</div>}
          </div>
        </div>
        <div className="nt-switch-row">
          <button
            type="button" role="switch" className="nt-switch" aria-checked={item.value} aria-labelledby={`nt-${item.key}`}
            title={item.canEdit ? undefined : lockHint} disabled={!item.canEdit || isBusy} onClick={() => onToggle(item, !item.value)}
          />
        </div>
      </div>
      {item.options && item.options.length > 0 && <OptionsPanel options={item.options} isOn={item.value} isSaving={isBusy} onSave={(key, value) => onOption(item.key, key, value)} />}
    </div>
  );
}
