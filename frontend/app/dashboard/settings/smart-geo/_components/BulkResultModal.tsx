"use client";

// What happened after HR switched people on or off: the counts, why anyone failed, and (when codes were emailed) who still needs a code from HR.
import Modal from "@/components/Modal";
import { useT } from "@/hooks/useI18n";
import { CODE_PROBLEM_LABEL, failureLabel } from "@/lib/smartGeoText";
import type { SmartGeoBulkResult } from "@/types/smartGeo";
import type { PersonRef } from "./SmartGeoActionDialogs";

interface BulkResultModalProps {
  people: PersonRef[];
  result: SmartGeoBulkResult;
  onClose: () => void;
}

export default function BulkResultModal({ people, result, onClose }: BulkResultModalProps) {
  const t = useT();
  const names = new Map(people.map(person => [person.employeeId, person.name]));
  const nameOf = (employeeId: string) => names.get(employeeId) ?? employeeId;
  const failures = result.results.filter(item => item.outcome === "failed");
  const needCode = result.results.filter(item => item.codeStatus !== undefined && item.codeStatus in CODE_PROBLEM_LABEL);
  return (
    <Modal title={t("Smart Geo updated")} onClose={onClose} maxWidth={460} footer={<button className="btn btn-filled" onClick={onClose}>{t("Done")}</button>}>
      <p style={{ fontSize: 13, marginTop: 0 }}>{t("{updated} changed, {unchanged} already as asked, {failed} could not be changed.", { updated: result.updated, unchanged: result.unchanged, failed: result.failed })}</p>
      {result.codesEmailed !== undefined && (
        <p style={{ fontSize: 13 }}>{t("{emailed} codes emailed, {skipped} already had a phone or a code, {problems} need a code from you.", { emailed: result.codesEmailed, skipped: result.codesSkipped ?? 0, problems: result.codesNeedYou ?? 0 })}</p>
      )}
      {failures.map(item => (
        <div key={item.employeeId} style={{ fontSize: 12.5, color: "var(--error)" }}>{nameOf(item.employeeId)}: {t(failureLabel(item.code))}</div>
      ))}
      {needCode.map(item => (
        <div key={`code-${item.employeeId}`} style={{ fontSize: 12.5, color: "var(--error)" }}>{nameOf(item.employeeId)}: {t(CODE_PROBLEM_LABEL[item.codeStatus ?? ""] ?? "")}</div>
      ))}
    </Modal>
  );
}
