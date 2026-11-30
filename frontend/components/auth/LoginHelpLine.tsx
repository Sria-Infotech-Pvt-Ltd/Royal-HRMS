"use client";

// "Need help? Contact HR / IT support" under the sign-in form. Rendered only when the company has set a support email in Company Info.

import { useT } from "@/hooks/useI18n";
import { HeadsetIcon } from "@/components/auth/LoginIcons";

interface LoginHelpLineProps {
  /** The support email from the public branding response; nothing is shown when it is empty. */
  supportEmail: string | null;
}

export default function LoginHelpLine({ supportEmail }: LoginHelpLineProps) {
  const t = useT();
  const address = supportEmail?.trim();
  if (!address) return null;

  return (
    <p className="login-help">
      <HeadsetIcon />
      <span>{t("Need help signing in?")}</span>
      <a href={`mailto:${address}`}>{t("Contact HR / IT support")}</a>
    </p>
  );
}
