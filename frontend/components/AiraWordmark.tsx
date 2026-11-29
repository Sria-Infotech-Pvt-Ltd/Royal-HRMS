"use client";

// The AIRA wordmark for the top bar: the name in the brand's purple gradient with a small cyan sparkle, a swoosh under it and the
// tagline below. Drawn with text and two tiny inline SVGs, so it stays sharp at any zoom and needs no image file.

import { PRODUCT } from "@/lib/brand";

export default function AiraWordmark() {
  return (
    <span className="airamark" aria-label={PRODUCT.name}>
      <span className="airamark-word" aria-hidden="true">
        {PRODUCT.name}
        <svg className="airamark-spark" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 0 C13 8 16 11 24 12 C16 13 13 16 12 24 C11 16 8 13 0 12 C8 11 11 8 12 0 Z" />
        </svg>
      </span>
      <svg className="airamark-swoosh" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">
        <defs>
          <linearGradient id="airamark-swoosh-fill" x1="0" x2="1" y1="0" y2="0">
            <stop offset="0" stopColor="#3b82f6" />
            <stop offset="1" stopColor="#7c3aed" />
          </linearGradient>
        </defs>
        <path d="M2 7 Q50 1 98 1" fill="none" stroke="url(#airamark-swoosh-fill)" strokeWidth="1.6" strokeLinecap="round" />
      </svg>
      <span className="airamark-tag" aria-hidden="true">{PRODUCT.tagline}</span>
    </span>
  );
}
