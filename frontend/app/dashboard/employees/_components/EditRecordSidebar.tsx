"use client";

import RailToggle from "@/components/shared/RailToggle";
import { useT } from "@/hooks/useI18n";
import { useNarrowRail } from "@/hooks/useNarrowRail";
import { STEPS as HIRE_STEPS } from "../../hire/[hireActionId]/_components/_wizardData";

/** The hire wizard's steps without "Review", which only makes sense before somebody is hired. */
export const EDIT_STEPS = HIRE_STEPS.slice(0, -1);

const STEP_ICONS = ["ti-user", "ti-briefcase", "ti-cash", "ti-shield-lock", "ti-users", "ti-school", "ti-files", "ti-device-laptop"];

interface Props { currentStep: number; onStepClick: (step: number) => void; hasMissing: boolean }

/** A plain section list, not the hire wizard's rail: every section of an existing record is complete and opens in any order, so there
 * are no step numbers and no "fields still required" counts. */
export default function EditRecordSidebar({ currentStep, onStepClick, hasMissing }: Props) {
  const t = useT();
  const { isNarrow, toggle } = useNarrowRail();
  return (
    <div className={`wiz-nav${isNarrow ? " is-narrow" : ""}`}>
      <RailToggle isNarrow={isNarrow} onToggle={toggle} />
      {EDIT_STEPS.map((step, index) => (
        <div key={step.label}>
          {step.group && <div className="navgrp">{t(step.group)}</div>}
          <button type="button" onClick={() => onStepClick(index)} className={`step${index === currentStep ? " on" : ""}`}
            title={isNarrow ? t(step.label) : undefined} aria-label={isNarrow ? t(step.label) : undefined} aria-current={index === currentStep ? "step" : undefined}>
            <div className="c"><i className={`ti ${STEP_ICONS[index]}`} aria-hidden="true" /></div>
            <div className="tx">
              <div className="t1">{t(step.label)}{step.tag && <span className={`tag ${step.tag.tone}`}>{t(step.tag.label)}</span>}</div>
              <div className="t2">{t(step.sub)}</div>
            </div>
          </button>
        </div>
      ))}
      <div className="rail-note mt-4 rounded-lg p-3 text-[11.5px]"
        style={hasMissing ? { background: "var(--warn-bg)", color: "var(--warn)" } : { background: "var(--ok-bg)", color: "var(--ok)" }}>
        <div style={{ fontWeight: 700, marginBottom: 2 }}>{hasMissing ? t("A few required fields are empty") : t("Nothing outstanding")}</div>
        <div>{hasMissing ? t("Fill in the required fields marked with *.") : t("All required fields are complete. Optional sections can be finished after joining.")}</div>
      </div>
    </div>
  );
}
