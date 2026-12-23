"use client";

import { useT } from "@/hooks/useI18n";
import type { NotificationGroup, NotificationSwitch } from "@/types/notificationCatalog";
import SwitchCard from "./SwitchCard";

interface Props {
  group: NotificationGroup;
  savingKey: string | null;
  onToggle: (item: NotificationSwitch, value: boolean) => void;
  onOption: (switchKey: string, key: string, value: number | string) => void;
}

export default function GroupSection({ group, savingKey, onToggle, onOption }: Props) {
  const t = useT();
  return (
    <section className="nt-group" aria-label={t(group.name)}>
      <div className="nt-group-head">
        <span className="nt-group-name">{t(group.name)}</span>
        <span className="nt-group-count">{group.switches.length}</span>
        <span className="nt-group-line" />
      </div>
      <div className="nt-list">
        {group.switches.map(item => <SwitchCard key={item.key} item={item} savingKey={savingKey} onToggle={onToggle} onOption={onOption} />)}
      </div>
    </section>
  );
}
