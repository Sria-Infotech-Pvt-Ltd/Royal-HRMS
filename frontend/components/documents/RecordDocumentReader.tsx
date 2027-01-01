"use client";

import ScanFillModal from "@/app/dashboard/hire/[hireActionId]/_components/ScanFillModal";
import type { useRecordDocuments } from "@/hooks/useRecordDocuments";
import DocumentConsentBar from "./DocumentConsentBar";

type RecordDocuments = Pick<ReturnType<typeof useRecordDocuments>, "reading" | "opened" | "open" | "close" | "applyFields">;

/** The reading window, shown while it is open. */
export function DocumentReaderWindow({ documents }: { documents: RecordDocuments }) {
  const { reading, opened, close, applyFields } = documents;
  if (!opened) return null;
  return (
    <ScanFillModal state={reading.state} result={reading.result} isBusy={reading.isBusy} error={reading.error} chosen={opened.chosen}
      onRead={reading.read} onApply={applyFields} onClose={close} />
  );
}

/** The line above the government IDs: read a document, and the consent on record. */
export function DocumentReaderBar({ documents }: { documents: RecordDocuments }) {
  const { reading, open } = documents;
  return <DocumentConsentBar state={reading.state} isBusy={reading.isBusy} onOpenReader={open} onWithdraw={() => reading.decideConsent("withdrawn")} />;
}
