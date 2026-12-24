"use client";

import { useState } from "react";
import ConfirmModal from "@/components/ConfirmModal";
import { useT } from "@/hooks/useI18n";
import type { NotificationGroup, NotificationSwitch } from "@/types/notificationCatalog";
import GroupSection from "./GroupSection";
import "./notifications.css";

interface Props {
  groups: NotificationGroup[];
  savingKey: string | null;
  onSwitch: (key: string, value: boolean) => void;
  onOption: (switchKey: string, key: string, value: number | string) => void;
}

export default function NotificationGroups({ groups, savingKey, onSwitch, onOption }: Props) {
  const t = useT();
  const [pending, setPending] = useState<NotificationSwitch | null>(null);
  const all = groups.flatMap(group => group.switches);
  const onCount = all.filter(item => item.value).length;

  function handleToggle(item: NotificationSwitch, value: boolean) {
    if (value && item.confirmOn) { setPending(item); return; }
    onSwitch(item.key, value);
  }

  if (groups.length === 0) return null;
  return (
    <>
      <div className="nt-chips">
        <span className="nt-chip is-on"><i className="ti ti-bell-check" /> {t("{count} on", { count: onCount })}</span>
        <span className="nt-chip"><i className="ti ti-bell-off" /> {t("{count} off", { count: all.length - onCount })}</span>
      </div>
      {groups.map(group => <GroupSection key={group.name} group={group} savingKey={savingKey} onToggle={handleToggle} onOption={onOption} />)}
      {pending && (
        <ConfirmModal
          title={t("Turn on {label}?", { label: t(pending.label) })} body={t(pending.confirmOn ?? "")} confirmLabel={t("Turn on")}
          onCancel={() => setPending(null)} onConfirm={() => { onSwitch(pending.key, true); setPending(null); }}
        />
      )}
    </>
  );
}
