"use client";

// The left half of the sign-in page: the company's culture message and a team photo. Purely decorative for the sign-in itself,
// so it is hidden on phones (the form comes first there). The company name comes from Company Info, never from the code.
// public/login-team.jpg is an illustrative, AI-generated still supplied with the design prototype (not a photo of real employees).
// Replacing it with a photo of real staff needs their prior written consent (DPDP Act 2023, s.6).

import Image from "next/image";
import { useT } from "@/hooks/useI18n";

interface LoginHeroProps { brandName: string }

const VALUES = ["Trust", "Collaboration", "Growth", "Innovation"] as const;

export default function LoginHero({ brandName }: LoginHeroProps) {
  const t = useT();
  const valueLabels: Record<(typeof VALUES)[number], string> = {
    Trust: t("Trust"), Collaboration: t("Collaboration"), Growth: t("Growth"), Innovation: t("Innovation"),
  };

  return (
    <section className="login-hero" aria-labelledby="login-hero-eyebrow">
      <div className="login-hero-copy">
        <p className="login-hero-eyebrow" id="login-hero-eyebrow">{t("Life at {brand}", { brand: brandName })}</p>
        <p className="login-hero-title">
          {t("Your talent.")}<br /><span>{t("Our trust.")}</span>
        </p>
        <p className="login-hero-lead">{t("Together, we learn, collaborate and build meaningful digital solutions.")}</p>
      </div>

      <div className="login-hero-photo">
        <Image src="/login-team.jpg" alt="" fill sizes="(max-width: 1100px) 50vw, 760px" className="login-hero-img" />
      </div>

      <div className="login-hero-foot">
        <ul className="login-hero-values">
          {VALUES.map(value => <li key={value}>{valueLabels[value]}</li>)}
        </ul>
        <strong>{t("Together, we build the future.")}</strong>
      </div>
    </section>
  );
}
