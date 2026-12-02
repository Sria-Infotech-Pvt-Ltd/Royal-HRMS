"use client";

// The security note at the bottom of the sign-in card. It says only what the server really does (apps/accounts/models.py
// increment_failed_login: after LOGIN_MAX_ATTEMPTS failures the account is locked for LOGIN_LOCKOUT_MINUTES, and the owner is emailed).
// It gives no numbers, so it stays true when those settings change, and it promises no CAPTCHA: AIRA has none.

import { useT } from "@/hooks/useI18n";
import { ShieldCheckIcon } from "@/components/auth/LoginIcons";

export default function LoginSecurityNote() {
  const t = useT();
  return (
    <p className="login-security-note">
      <ShieldCheckIcon className="login-security-icon" />
      <span>
        {t("For your security, repeated unsuccessful sign-in attempts lock your account for a while, and we email you when that happens.")}
      </span>
    </p>
  );
}
