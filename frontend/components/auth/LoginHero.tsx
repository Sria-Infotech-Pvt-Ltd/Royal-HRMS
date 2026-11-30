"use client";

// The left side of the sign-in page: the culture message over a team photo. Purely decorative for the sign-in itself, so it is hidden on
// phones (the form comes first there). The headline is a <p>, not a heading: "Welcome back" is the page's only <h1>.
// public/login-team.jpg is an illustrative, AI-generated still supplied with the design prototype (not a photo of real employees).
// Replacing it with a photo of real staff needs their prior written consent (DPDP Act 2023, s.6).

import Image from "next/image";
import { useT } from "@/hooks/useI18n";
import { BulbIcon, GrowthIcon, PeopleIcon, ShieldCheckIcon } from "@/components/auth/LoginIcons";

interface HeroValue {
  key: "Trust" | "Collaboration" | "Growth" | "Innovation";
  Icon: (props: { className?: string }) => React.JSX.Element;
}

const VALUES: readonly HeroValue[] = [
  { key: "Trust", Icon: ShieldCheckIcon },
  { key: "Collaboration", Icon: PeopleIcon },
  { key: "Growth", Icon: GrowthIcon },
  { key: "Innovation", Icon: BulbIcon },
];

export default function LoginHero() {
  const t = useT();
  const valueLabels: Record<HeroValue["key"], string> = {
    Trust: t("Trust"), Collaboration: t("Collaboration"), Growth: t("Growth"), Innovation: t("Innovation"),
  };

  return (
    <div className="login-hero">
      <Image src="/login-team.jpg" alt="" fill sizes="60vw" className="login-hero-img" />
      <div className="login-hero-veil" aria-hidden="true" />
      <svg className="login-hero-wave" viewBox="0 0 800 220" preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <defs>
          <linearGradient id="login-wave-fill" x1="0" x2="1" y1="0" y2="1">
            <stop offset="0" stopColor="#a855f7" stopOpacity="0.85" />
            <stop offset="1" stopColor="#4c1d95" stopOpacity="0.55" />
          </linearGradient>
        </defs>
        <path d="M0 70 C130 150 320 205 560 208 C660 209 740 206 800 200 L800 220 L0 220 Z" fill="url(#login-wave-fill)" />
        <path d="M0 70 C130 150 320 205 560 208 C660 209 740 206 800 200" fill="none" stroke="rgba(255,255,255,0.75)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </svg>

      <div className="login-hero-copy">
        <p className="login-hero-title">
          {t("Great work begins with")}<br /><span>{t("great people.")}</span>
        </p>
        <div className="login-hero-bar" aria-hidden="true" />
        <p className="login-hero-lead">{t("Together, we learn, innovate and deliver meaningful digital transformation.")}</p>
      </div>

      <ul className="login-hero-values">
        {VALUES.map(({ key, Icon }) => (
          <li key={key}>
            <Icon />
            <span>{valueLabels[key]}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
