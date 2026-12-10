"use client";

// A plain information page for the footer links (Privacy & retention, Security): a header with Back on the right, then titled sections
// of short facts. It states how the system works; it is not a legal document.

import type { ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useSupportTarget } from "@/hooks/useSupportTarget";
import { useT } from "@/hooks/useI18n";
import "./infoPage.css";

export interface InfoSection { icon: string; title: string; intro?: string; points: string[] }

interface Props {
  icon: string; title: string; subtitle: string; sections: InfoSection[]; footnote: string;
  /** Shown above the section cards (e.g. a row of key facts). */
  lead?: ReactNode;
  /** Shown below the section cards (e.g. tables). */
  extra?: ReactNode;
}

export default function InfoPage({ icon, title, subtitle, sections, footnote, lead, extra }: Props) {
  const t = useT();
  const router = useRouter();
  // "Contact HR" opens the HR help ticket form, so it is only offered to people who raise tickets (not to HR / admins who answer them).
  const supportTarget = useSupportTarget();
  return (
    <div className="info-wrap">
      <div className="page-header">
        <div>
          <div className="page-title">{t(title)}</div>
          <div className="page-sub">{t(subtitle)}</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.back()}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>

      {lead}

      <div className="info-cols">
        {sections.map(section => (
          <section key={section.title} aria-label={t(section.title)} className="info-card">
            <h2 className="info-card-head">
              <span aria-hidden="true" className="info-chip"><i className={`ti ${section.icon}`} /></span>
              {t(section.title)}
            </h2>
            {section.intro && <p className="info-intro">{t(section.intro)}</p>}
            <ul className="info-points">
              {section.points.map(point => <li key={point}>{t(point)}</li>)}
            </ul>
          </section>
        ))}
      </div>

      {extra}

      <p className="info-note">
        <i className={`ti ${icon}`} aria-hidden="true" />
        <span>{t(footnote)}</span>
        {supportTarget.canRaiseHrHelp && <button type="button" className="btn btn-ghost btn-sm" onClick={() => router.push(supportTarget.path)}>{t("Contact HR")}</button>}
      </p>
    </div>
  );
}
