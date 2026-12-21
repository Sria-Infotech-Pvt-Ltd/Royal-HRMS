"use client";

// A drop-down of submitted payroll entries (the ones that can be accrued, paid and sent to the bank).

import { useFetch } from "@/hooks/useFetch";
import { formatDate } from "@/lib/formatDate";
import { useT } from "@/hooks/useI18n";
import { rowsOf } from "@/lib/listResponse";
import { API } from "@/lib/api/endpoints";
import type { Paged, PayrollEntry } from "@/types/payrollSetup";

interface SubmittedEntryPickerProps { value: string; onChange: (id: string) => void }

export default function SubmittedEntryPicker({ value, onChange }: SubmittedEntryPickerProps) {
  const t = useT();
  const { data } = useFetch<Paged<PayrollEntry>>(`${API.payroll.setup.entries}?status=submitted&page_size=100`);
  const entries = rowsOf<PayrollEntry>(data);
  return (
    <select className="finput" style={{ width: 300, height: 38 }} value={value} onChange={event => onChange(event.target.value)} aria-label={t("Submitted payroll entry")}>
      <option value="">{t("Choose a submitted payroll entry")}</option>
      {entries.map(entry => <option key={entry.id} value={entry.id}>{formatDate(entry.period_start)} → {formatDate(entry.period_end)} ({entry.created_count})</option>)}
    </select>
  );
}
