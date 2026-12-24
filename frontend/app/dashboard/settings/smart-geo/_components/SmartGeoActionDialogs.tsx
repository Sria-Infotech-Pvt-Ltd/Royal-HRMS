"use client";

// Opens the right window for the action HR picked (switch on or off, phone code, remove phone), runs it, and shows what happened.
import { useState } from "react";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoActions } from "@/hooks/useSmartGeoActions";
import type { SmartGeoBulkResult, SmartGeoEnrollment } from "@/types/smartGeo";
import BulkResultModal from "./BulkResultModal";
import EnrollmentCodeModal from "./EnrollmentCodeModal";
import ReasonModal from "./ReasonModal";

export interface PersonRef { employeeId: string; name: string; branchId: number | null; requestReason?: string | null }

export type PendingAction =
  | { kind: "setEnabled"; isEnabled: boolean; sendCodes?: boolean; people: PersonRef[] }
  | { kind: "phoneCode"; person: PersonRef }
  | { kind: "removePhone"; person: PersonRef };

interface SmartGeoActionDialogsProps {
  /** The branch chosen on screen; null in the all-branches view, where each person's own branch is used. */
  branchId: number | null;
  action: PendingAction | null;
  onClose: () => void;
  onChanged: () => void;
}

/** Mounted only while an action is open, so what it learned (the result, the code) is forgotten the moment the window closes. */
export default function SmartGeoActionDialogs({ branchId, action, onClose, onChanged }: SmartGeoActionDialogsProps) {
  if (!action) return null;
  return <ActionBody branchId={branchId} action={action} onClose={onClose} onChanged={onChanged} />;
}

interface ActionBodyProps extends SmartGeoActionDialogsProps { action: PendingAction }

type Translate = (text: string, values?: Record<string, string | number>) => string;

/** The sentence above the reason box: says exactly what will happen to the chosen people. */
function introText(action: Extract<PendingAction, { kind: "setEnabled" }>, count: number, t: Translate): string {
  if (!action.isEnabled) return t("Smart Geo will stop recording for {count} people. Their earlier records stay.", { count });
  if (action.sendCodes) return t("Smart Geo will be turned on for {count} people. Anyone without a phone gets a one-time phone code by email. It does not change their official attendance.", { count });
  return t("Smart Geo will record arrival and leaving for {count} people. It does not change their official attendance.", { count });
}

function ActionBody({ branchId, action, onClose, onChanged }: ActionBodyProps) {
  const t = useT();
  const { isBusy, setBranchEmployees, openEnrollment, revokeDevice } = useSmartGeoActions(onChanged);
  const [result, setResult] = useState<SmartGeoBulkResult | null>(null);
  const [enrollment, setEnrollment] = useState<SmartGeoEnrollment | null>(null);

  if (result && action.kind === "setEnabled") {
    return <BulkResultModal people={action.people} result={result} onClose={onClose} />;
  }
  if (enrollment && action.kind === "phoneCode") {
    return <EnrollmentCodeModal employeeName={action.person.name} enrollment={enrollment} onClose={onClose} />;
  }
  if (action.kind === "setEnabled") {
    const count = action.people.length;
    return (
      <ReasonModal
        title={action.isEnabled ? (action.sendCodes ? t("Turn on and email codes") : t("Turn on Smart Geo")) : t("Turn off Smart Geo")} isBusy={isBusy} onClose={onClose}
        confirmLabel={action.isEnabled ? (action.sendCodes ? t("Turn on and email codes") : t("Turn on")) : t("Turn off")}
        intro={introText(action, count, t)}
        onConfirm={async reason => {
          const target = branchId ?? action.people[0]?.branchId;
          if (target != null) setResult(await setBranchEmployees(target, action.people.map(person => person.employeeId), action.isEnabled, reason, action.sendCodes));
        }}
      />
    );
  }
  if (action.kind === "phoneCode") {
    return (
      <ReasonModal
        title={t("Give a phone code")} isBusy={isBusy} onClose={onClose} confirmLabel={t("Create code")}
        intro={
          <>
            {t("This creates a one-time code for {name} to register their phone. Any earlier unused code stops working.", { name: action.person.name })}
            {action.person.requestReason && <div style={{ marginTop: 8, fontWeight: 600 }}>{t("Employee's reason: {reason}", { reason: action.person.requestReason })}</div>}
          </>
        }
        onConfirm={async reason => setEnrollment(await openEnrollment(action.person.employeeId, reason))}
      />
    );
  }
  return (
    <ReasonModal
      title={t("Remove phone")} isBusy={isBusy} onClose={onClose} confirmLabel={t("Remove phone")} isDanger
      intro={t("{name}'s phone stops working for Smart Geo straight away. They need a new phone code to register again.", { name: action.person.name })}
      onConfirm={async reason => { if (await revokeDevice(action.person.employeeId, reason)) onClose(); }}
    />
  );
}
