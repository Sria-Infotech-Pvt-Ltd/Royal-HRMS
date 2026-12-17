"use client";

// Opens the right window for the action HR picked (switch on or off, phone code, remove phone), runs it, and shows what happened.
import { useState } from "react";
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { useSmartGeoActions } from "@/hooks/useSmartGeoActions";
import { failureLabel } from "@/lib/smartGeoText";
import type { SmartGeoBulkResult, SmartGeoEnrollment } from "@/types/smartGeo";
import EnrollmentCodeModal from "./EnrollmentCodeModal";
import ReasonModal from "./ReasonModal";

export interface PersonRef { employeeId: string; name: string }

export type PendingAction =
  | { kind: "setEnabled"; isEnabled: boolean; people: PersonRef[] }
  | { kind: "phoneCode"; person: PersonRef }
  | { kind: "removePhone"; person: PersonRef };

interface SmartGeoActionDialogsProps {
  branchId: number;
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

function ActionBody({ branchId, action, onClose, onChanged }: ActionBodyProps) {
  const t = useT();
  const { isBusy, setBranchEmployees, openEnrollment, revokeDevice } = useSmartGeoActions(onChanged);
  const [result, setResult] = useState<SmartGeoBulkResult | null>(null);
  const [enrollment, setEnrollment] = useState<SmartGeoEnrollment | null>(null);

  if (result && action.kind === "setEnabled") {
    const names = new Map(action.people.map(person => [person.employeeId, person.name]));
    const failures = result.results.filter(item => item.outcome === "failed");
    return (
      <Modal title={t("Smart Geo updated")} onClose={onClose} maxWidth={460} footer={<button className="btn btn-filled" onClick={onClose}>{t("Done")}</button>}>
        <p style={{ fontSize: 13, marginTop: 0 }}>{t("{updated} changed, {unchanged} already as asked, {failed} could not be changed.", { updated: result.updated, unchanged: result.unchanged, failed: result.failed })}</p>
        {failures.map(item => (
          <div key={item.employeeId} style={{ fontSize: 12.5, color: "var(--error)" }}>{names.get(item.employeeId) ?? item.employeeId}: {t(failureLabel(item.code))}</div>
        ))}
      </Modal>
    );
  }
  if (enrollment && action.kind === "phoneCode") {
    return <EnrollmentCodeModal employeeName={action.person.name} enrollment={enrollment} onClose={onClose} />;
  }
  if (action.kind === "setEnabled") {
    const count = action.people.length;
    return (
      <ReasonModal
        title={action.isEnabled ? t("Turn on Smart Geo") : t("Turn off Smart Geo")} isBusy={isBusy} onClose={onClose}
        confirmLabel={action.isEnabled ? t("Turn on") : t("Turn off")}
        intro={action.isEnabled
          ? t("Smart Geo will record arrival and leaving for {count} people. It does not change their official attendance.", { count })
          : t("Smart Geo will stop recording for {count} people. Their earlier records stay.", { count })}
        onConfirm={async reason => setResult(await setBranchEmployees(branchId, action.people.map(person => person.employeeId), action.isEnabled, reason))}
      />
    );
  }
  if (action.kind === "phoneCode") {
    return (
      <ReasonModal
        title={t("Give a phone code")} isBusy={isBusy} onClose={onClose} confirmLabel={t("Create code")}
        intro={t("This creates a one-time code for {name} to register their phone. Any earlier unused code stops working.", { name: action.person.name })}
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
