"use client";

// Everything a form needs around documents and hidden numbers: the reading window, the fields locked by a reading with the reasons
// given to correct them, and showing one full number. Used by the hire wizard and by Edit full record.

import { useCallback, useMemo, useState } from "react";
import clientApi from "@/lib/clientApi";
import { isReadableDocument } from "@/lib/documentReading";
import { usePermission } from "@/hooks/usePermission";
import { useDocumentReading, type ReadingAddress } from "@/hooks/useDocumentReading";
import type { FieldLocks } from "@/app/dashboard/hire/[hireActionId]/_components/statutoryDraft";
import type { DocumentToRead } from "@/app/dashboard/hire/[hireActionId]/_components/ScanFillModal";
import type { NumberField } from "@/lib/statutoryNumbers";

interface Options<ChangedRecord> {
  address: ReadingAddress;
  revealUrl: string;
  /** Lets saves that are on their way finish first, so none of them lands after the filled-in details. */
  beforeApply?: () => Promise<unknown>;
  onApplied: (record: ChangedRecord, fields: string[]) => void;
}

export function useRecordDocuments<ChangedRecord>({ address, revealUrl, beforeApply, onApplied }: Options<ChangedRecord>) {
  const reading = useDocumentReading<ChangedRecord>(address);
  const canReveal = usePermission("employees.view_sensitive");
  const [opened, setOpened] = useState<{ chosen: DocumentToRead | null } | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const { state, read, apply, reset, refresh } = reading;

  const open = useCallback(() => setOpened({ chosen: null }), []);
  const close = useCallback(() => { setOpened(null); reset(); }, [reset]);

  /** After an upload: a PAN card, Aadhaar card, passport or cheque is offered for reading, at once when consent is on record. */
  const offer = useCallback((file: File, documentType: string) => {
    if (!isReadableDocument(documentType)) return;
    setOpened({ chosen: { file, documentType } });
    if (state.has_consent) void read(file, documentType, true);
  }, [read, state.has_consent]);

  const applyFields = useCallback(async (fields: string[]) => {
    await beforeApply?.();
    const written = await apply(fields);
    if (!written) return;
    onApplied(written.record, written.fields);
    setReasons({});
    setOpened(null);
  }, [apply, beforeApply, onApplied]);

  const reveal = useCallback(async (field: NumberField): Promise<string> => {
    const { data } = await clientApi.post<{ data: Partial<Record<NumberField, string>> }>(revealUrl, { fields: [field] });
    return data.data[field] ?? "";
  }, [revealUrl]);

  const giveReason = useCallback((field: string, reason: string) => setReasons(held => ({ ...held, [field]: reason })), []);
  const locks: FieldLocks = useMemo(() => ({ rows: reading.locks, reasons, onReason: giveReason }), [reading.locks, reasons, giveReason]);

  /** The reasons that belong to the fields of this save, or null when it corrects nothing that was read from a document. */
  const reasonsFor = useCallback((fields: string[]): Record<string, string> | null => {
    const own = Object.entries(reasons).filter(([field]) => fields.includes(field));
    return own.length > 0 ? Object.fromEntries(own) : null;
  }, [reasons]);

  /** After a save that corrected something: those fields are ordinary fields from now on. */
  const corrected = useCallback(() => { setReasons({}); refresh(); }, [refresh]);

  return { reading, opened, open, close, offer, applyFields, locks, reasonsFor, corrected, onReveal: canReveal ? reveal : undefined };
}
