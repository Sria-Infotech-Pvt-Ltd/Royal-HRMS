"use client";

// "Need help?" in the sign-in page footer, with "Contact HR" and "IT Support". Each link opens an email to the address set in Company Info
// (HR support email, IT support email); a link with no address is left out, and with neither the whole block is hidden.

import { useT } from "@/hooks/useI18n";
import { HeadsetIcon, LockIcon } from "@/components/auth/LoginIcons";

interface LoginHelpLineProps {
  /** Company Info > HR support email, or null. */
  supportEmail: string | null;
  /** Company Info > IT support email, or null. */
  itSupportEmail: string | null;
}

/** Encoded, so an address containing "?" or "&" cannot add hidden cc/bcc/subject fields to the email it opens. */
function mailtoLink(address: string): string {
  return `mailto:${encodeURIComponent(address).replace(/%40/g, "@")}`;
}

export default function LoginHelpLine({ supportEmail, itSupportEmail }: LoginHelpLineProps) {
  const t = useT();
  const hrAddress = supportEmail?.trim();
  const itAddress = itSupportEmail?.trim();
  if (!hrAddress && !itAddress) return null;

  return (
    <div className="login-help">
      <p className="login-help-title"><span>{t("Need help?")}</span></p>
      <div className="login-help-links">
        {hrAddress && <a href={mailtoLink(hrAddress)}><HeadsetIcon />{t("Contact HR")}</a>}
        {hrAddress && itAddress && <span className="login-help-divider" aria-hidden="true" />}
        {itAddress && <a href={mailtoLink(itAddress)}><LockIcon />{t("IT Support")}</a>}
      </div>
    </div>
  );
}
