"use client";

// A titled table card for an information page (e.g. a retention schedule). Presentational only.

import { useT } from "@/hooks/useI18n";
import type { InfoSection } from "@/components/dashboard/InfoPage";

export interface InfoTableData {
  icon: InfoSection["icon"];
  title: string;
  intro?: string;
  columns: string[];
  rows: string[][];
}

export default function InfoTable({ icon, title, intro, columns, rows }: InfoTableData) {
  const t = useT();
  return (
    <section aria-label={t(title)} className="info-table-card">
      <h2 className="info-card-head">
        <span aria-hidden="true" className="info-chip"><i className={`ti ${icon}`} /></span>
        {t(title)}
      </h2>
      {intro && <p className="info-intro">{t(intro)}</p>}
      <div className="info-table-wrap">
        <table className={`info-table${columns.length === 3 ? " info-table--3" : ""}`}>
          <thead>
            <tr>
              {columns.map(column => <th key={column} scope="col">{t(column)}</th>)}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => (
              <tr key={row[0]}>
                {row.map((cell, index) => <td key={index}>{t(cell)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
