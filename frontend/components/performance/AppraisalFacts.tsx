"use client";

// Small read-only pieces every appraisal screen uses: a labelled fact, a titled section and the status badge.
// They reuse the ESS request-summary and ess-card styles the original appraisal screens were built with.

import type { ReactNode } from "react";
import { useT } from "@/hooks/useI18n";
import { stageMeta } from "@/lib/performanceHub";
import type { AppraisalStatus } from "@/types/appraisal";

export function Fact({ label, value }: { label: string; value: ReactNode }) {
  const isEmpty = value === null || value === undefined || value === "" || value === false;
  return <div className="request-fact"><small>{label}</small><b className="appraisal-read">{isEmpty ? "—" : value}</b></div>;
}

export function FactGrid({ children }: { children: ReactNode }) {
  return <div className="request-summary">{children}</div>;
}

interface SectionProps {
  title: string;
  icon: string;
  note?: string;
  aside?: ReactNode;
  children: ReactNode;
}

export function Section({ title, icon, note, aside, children }: SectionProps) {
  return (
    <section className="ess-card perf-section">
      <header className="perf-section-head">
        <h2><i className={`ti ${icon}`} aria-hidden="true" /> {title}</h2>
        {aside}
      </header>
      {note && <p>{note}</p>}
      {children}
    </section>
  );
}

export function StatusBadge({ status, isOverdue }: { status: AppraisalStatus; isOverdue?: boolean }) {
  const t = useT();
  const meta = stageMeta(status);
  return (
    <span className="perf-badges">
      <span className={`badge badge-${meta.tone}`} title={t(meta.label)}>{t(meta.short)}</span>
      {isOverdue && <span className="badge badge-error">{t("Overdue")}</span>}
    </span>
  );
}
