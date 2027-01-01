"use client";

// Letters HR gave to the signed-in person (confirmation letter, certificates…), in their Documents tab. Hidden while there are none.

import { useState } from "react";
import { useToast } from "@/components/ToastProvider";
import { useT } from "@/hooks/useI18n";
import { useFetch } from "@/hooks/useFetch";
import { API } from "@/lib/api/endpoints";
import { formatDate } from "@/lib/formatDate";
import { openPdf } from "@/lib/openPdf";

interface MyLetter { id: string; name: string; issued_at: string }
interface MyLettersPage { results: MyLetter[]; count: number; total_pages: number }

export default function MyLettersCard() {
  const t = useT();
  const { showToast } = useToast();
  const [page, setPage] = useState(1);
  const { data } = useFetch<MyLettersPage>(`${API.myLetters.list}?page=${page}`);
  if (!data || data.count === 0) return null;

  async function open(letterId: string) {
    const problem = await openPdf(API.myLetters.file(letterId), t("The letter could not be opened."));
    if (problem) showToast(problem, "error");
  }

  return (
    <div className="card" style={{ marginBottom: 20 }}>
      <div className="card-header">
        <div className="card-title"><i className="ti ti-mail" /> {t("Letters from HR")}</div>
      </div>
      <div style={{ padding: "4px 24px 16px" }}>
        {data.results.map(letter => (
          <div key={letter.id} style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, padding: "12px 0", borderBottom: "1px solid var(--outline-v)" }}>
            <div style={{ minWidth: 0 }}>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{t(letter.name)}</div>
              <div style={{ fontSize: 12, color: "var(--on-variant)" }}>{formatDate(letter.issued_at)}</div>
            </div>
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => open(letter.id)}><i className="ti ti-download" aria-hidden="true" /> {t("Open")}</button>
          </div>
        ))}
        {data.total_pages > 1 && (
          <div style={{ display: "flex", justifyContent: "flex-end", gap: 8, paddingTop: 12 }}>
            <button type="button" className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("Previous")}</button>
            <button type="button" className="btn btn-ghost btn-sm" disabled={page >= data.total_pages} onClick={() => setPage(page + 1)}>{t("Next")}</button>
          </div>
        )}
      </div>
    </div>
  );
}
