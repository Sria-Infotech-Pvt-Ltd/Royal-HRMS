"use client";

// Top of the sign-in form: the company's logo, a thin divider, then the AIRA wordmark. With no company logo configured the fallback
// would be AIRA's own icon, so only the wordmark is shown (never AIRA twice).

import AiraWordmark from "@/components/AiraWordmark";

interface LoginBrandLockupProps {
  brandName: string;
  /** The company logo URL from Company Info, or null when none is configured. */
  brandLogo: string | null;
}

export default function LoginBrandLockup({ brandName, brandLogo }: LoginBrandLockupProps) {
  return (
    <div className="login-brand-wrap">
      {brandLogo && (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element -- the company logo is an admin-uploaded URL of unknown size and host */}
          <img src={brandLogo} alt={brandName} width={170} height={72} className="login-brand-logo" />
          <span className="login-brand-divider" aria-hidden="true" />
        </>
      )}
      <span className="login-brand-aira">
        <AiraWordmark />
      </span>
    </div>
  );
}
