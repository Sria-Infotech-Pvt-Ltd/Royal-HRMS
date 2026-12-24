"use client";

import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import type { NotificationOption } from "@/types/notificationCatalog";
import OptionField from "./OptionField";

interface Props {
  options: NotificationOption[];
  isOn: boolean;
  isSaving: boolean;
  onSave: (key: string, value: number | string) => void;
}

/** The numeric sub-settings of a switch, in a panel that opens under it. Quieter (not locked) while the switch is off. */
export default function OptionsPanel({ options, isOn, isSaving, onSave }: Props) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  return (
    <>
      <button type="button" className="nt-toggle" aria-expanded={isOpen} onClick={() => setIsOpen(open => !open)}>
        <i className="ti ti-adjustments-horizontal" /> {t("Timing")}
        <i className="ti ti-chevron-down nt-caret" />
      </button>
      <div className={`nt-panel${isOpen ? " is-open" : ""}`} aria-hidden={!isOpen}>
        <div>
          {isOpen && (
            <div className="nt-fields">
              {options.map(option => (
                <OptionField key={`${option.key}:${String(option.value)}`} option={option} isQuiet={!isOn} isSaving={isSaving} onSave={value => onSave(option.key, value)} />
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
