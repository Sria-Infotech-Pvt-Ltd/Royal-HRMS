"use client";

// Top of the sign-in card: the AIRA mark with its tagline and the areas it covers. The company's own logo sits at the top of the hero
// (LoginHero); this says which software the person is signing in to (lib/brand.ts: the product mark is never the company's). The name,
// tagline and areas are part of the product's wordmark, so, like the top bar, they are not translated.

import { PRODUCT } from "@/lib/brand";

export default function LoginBrandLockup() {
  return (
    <div className="login-aira" aria-label={`${PRODUCT.name}, ${PRODUCT.tagline}`} role="img">
      <span className="login-aira-mark" aria-hidden="true">
        <span className="login-aira-word">
          {PRODUCT.name}
          <svg className="login-aira-spark" viewBox="0 0 24 24">
            <path d="M12 0 C13 8 16 11 24 12 C16 13 13 16 12 24 C11 16 8 13 0 12 C8 11 11 8 12 0 Z" />
          </svg>
        </span>
        <svg className="login-aira-swoosh" viewBox="0 0 100 10" preserveAspectRatio="none">
          <path d="M2 8 Q50 1 98 3" />
        </svg>
      </span>
      <span className="login-aira-text" aria-hidden="true">
        <b>{PRODUCT.tagline}</b>
        <span>{PRODUCT.areas.join(" | ")}</span>
      </span>
    </div>
  );
}
