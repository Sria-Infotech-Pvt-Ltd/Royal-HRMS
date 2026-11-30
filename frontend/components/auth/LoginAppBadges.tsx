"use client";

// "Download on the App Store" / "Get it on Google Play" at the bottom of the sign-in page. Each badge appears only when its store link
// is configured (NEXT_PUBLIC_APP_STORE_URL / NEXT_PUBLIC_PLAY_STORE_URL, lib/config.ts); with neither set nothing is rendered.
// The badge wording is the stores' own badge text, so it is kept in English like their official artwork.

import { APP_STORE_URL, PLAY_STORE_URL } from "@/lib/config";
import { useT } from "@/hooks/useI18n";

const APPLE_ICON = (
  <svg viewBox="0 0 24 24" width="26" height="26" fill="currentColor" aria-hidden="true">
    <path d="M16.37 12.6c-.03-2.6 2.12-3.85 2.22-3.91-1.21-1.77-3.09-2.01-3.76-2.04-1.6-.16-3.12.94-3.93.94-.81 0-2.06-.92-3.39-.89-1.74.03-3.35 1.01-4.25 2.57-1.81 3.14-.46 7.79 1.3 10.34.86 1.25 1.89 2.65 3.24 2.6 1.3-.05 1.79-.84 3.36-.84 1.57 0 2.01.84 3.38.81 1.4-.02 2.29-1.27 3.14-2.53.99-1.45 1.4-2.86 1.42-2.93-.03-.01-2.72-1.04-2.75-4.12zM13.79 4.97c.72-.87 1.2-2.08 1.07-3.29-1.03.04-2.28.69-3.02 1.56-.66.77-1.24 2-1.09 3.18 1.15.09 2.32-.58 3.04-1.45z" />
  </svg>
);

const PLAY_ICON = (
  <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
    <path d="M3.6 2.3 13.4 12l-9.8 9.7c-.4-.2-.6-.6-.6-1.1V3.4c0-.5.2-.9.6-1.1z" fill="#00d7fe" />
    <path d="m16.7 8.7-3.3 3.3-9.8-9.7c.3-.2.8-.2 1.2 0l11.9 6.4z" fill="#00f076" />
    <path d="m16.7 15.3-11.9 6.4c-.4.2-.9.2-1.2 0l9.8-9.7 3.3 3.3z" fill="#ff3a44" />
    <path d="m20.4 13.3-3.7 2-3.3-3.3 3.3-3.3 3.7 2c1 .6 1 2 0 2.6z" fill="#ffd500" />
  </svg>
);

interface BadgeProps { href: string; icon: React.ReactNode; small: string; big: string; label: string }

function StoreBadge({ href, icon, small, big, label }: BadgeProps) {
  return (
    <a className="login-store-badge" href={href} target="_blank" rel="noopener noreferrer" aria-label={label}>
      {icon}
      <span><small>{small}</small><b>{big}</b></span>
    </a>
  );
}

export default function LoginAppBadges() {
  const t = useT();
  if (!APP_STORE_URL && !PLAY_STORE_URL) return null;
  return (
    <div className="login-store-badges">
      {APP_STORE_URL && <StoreBadge href={APP_STORE_URL} icon={APPLE_ICON} small="Download on the" big="App Store" label={t("Download the app from the App Store")} />}
      {PLAY_STORE_URL && <StoreBadge href={PLAY_STORE_URL} icon={PLAY_ICON} small="GET IT ON" big="Google Play" label={t("Get the app on Google Play")} />}
    </div>
  );
}
