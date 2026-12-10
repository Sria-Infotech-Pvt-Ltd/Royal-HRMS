"use client";

import Link from "next/link";
import { useT } from "@/hooks/useI18n";
import { PRODUCT, VENDOR } from "@/lib/brand";

// Global footer on every dashboard page: the product ("Powered by AIRA") and its maker's copyright on the left, the legal pages on the
// right. Terms & Conditions is the maker's published page (opens in a new tab); Privacy, Cookie and Security are AIRA's own pages,
// because they describe how this app handles your data.

// "Interactive demo" is only true of a demo build; set NEXT_PUBLIC_DEMO_BUILD=true for one. UAT and production show nothing.
const IS_DEMO_BUILD = process.env.NEXT_PUBLIC_DEMO_BUILD === "true";

export default function DashboardFooter() {
  const t = useT();
  const year = new Date().getFullYear();
  return (
    <footer className="site-footer">
      <div className="footer-inner">
        <div className="footer-brand">
          <span className="footer-logo" aria-hidden="true">
            <svg width={14} height={14} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2.2}>
              <path d="M12 3 21 8v8l-9 5-9-5V8z" />
            </svg>
          </span>
          <b>{t("Powered by {brand}", { brand: PRODUCT.name })}</b>
          <span className="footer-copy">
            {IS_DEMO_BUILD ? `${t("Interactive demo")} · ` : ""}
            {t("© {year} {company}. All rights reserved.", { year, company: VENDOR.name })}
          </span>
        </div>

        <nav className="footer-links" aria-label={t("Legal")}>
          <a href={VENDOR.termsUrl} target="_blank" rel="noopener noreferrer">{t("Terms & Conditions")}</a>
          <Link href="/dashboard/privacy">{t("Privacy Policy")}</Link>
          <Link href="/dashboard/cookie-policy">{t("Cookie Policy")}</Link>
          <Link href="/dashboard/security">{t("Security")}</Link>
        </nav>
      </div>
    </footer>
  );
}
