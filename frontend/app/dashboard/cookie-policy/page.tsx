"use client";

import { useRouter } from "next/navigation";
import CookiePolicySections from "@/app/cookie-policy/_content";
import { useT } from "@/hooks/useI18n";

// The cookie policy inside the app (sidebar, top bar and footer around it), like Privacy & retention. Signed-out visitors open the standalone
// page at /cookie-policy instead; proxy.ts sends signed-in people here. The policy text itself is English only (see _content.tsx).

export default function DashboardCookiePolicyPage() {
  const t = useT();
  const router = useRouter();
  return (
    <div className="cp-embedded">
      <div className="page-header">
        <div>
          <div className="page-title">Cookie policy</div>
          <div className="page-sub">What AIRA stores in your browser, and why.</div>
        </div>
        <div className="page-actions">
          <button className="btn btn-ghost" onClick={() => router.back()}>
            <i className="ti ti-arrow-left" /> {t("Back")}
          </button>
        </div>
      </div>
      <CookiePolicySections />
    </div>
  );
}
