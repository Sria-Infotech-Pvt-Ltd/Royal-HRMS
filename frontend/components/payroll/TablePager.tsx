"use client";

import { useMemo, useState } from "react";

export const TABLE_PAGE_SIZE = 20;

/** Rows of the current page; totals and checks keep using the full list. */
export function usePagedRows<T>(rows: T[], pageSize: number = TABLE_PAGE_SIZE) {
  const [page, setPage] = useState(1);
  const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
  const current = Math.min(page, totalPages);          // stays valid when the list shrinks
  const pageRows = useMemo(
    () => rows.slice((current - 1) * pageSize, current * pageSize), [rows, current, pageSize]);
  return { pageRows, page: current, totalPages, setPage, total: rows.length, pageSize };
}

/** Prev / Next pager under a table (same look as the other paged lists). Hidden for one page. */
export default function TablePager({ page, totalPages, total, pageSize, setPage }: {
  page: number; totalPages: number; total: number; pageSize: number; setPage: (p: number) => void;
}) {
  if (totalPages <= 1) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);
  return (
    <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 20px",
      borderTop: "1px solid var(--outline-v)" }}>
      <span style={{ fontSize: 12, color: "var(--on-variant)" }}>
        Showing {from}–{to} of {total} · Page {page} of {totalPages}
      </span>
      <div style={{ display: "flex", gap: 6 }}>
        <button type="button" className="btn btn-ghost btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
          <i className="ti ti-chevron-left" /> Prev
        </button>
        <button type="button" className="btn btn-ghost btn-sm" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
          Next <i className="ti ti-chevron-right" />
        </button>
      </div>
    </div>
  );
}
