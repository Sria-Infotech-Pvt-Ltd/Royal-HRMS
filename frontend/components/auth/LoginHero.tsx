"use client";

// The left side of the sign-in page: the company logo, "Build a Meaningful Future with {name}" and its promise, the photo, and the five
// things the company stands for. Decorative for the sign-in itself: on phones only the logo is kept (the form comes first there). The
// headline is a <p>, not a heading: the card's welcome is the page's only <h1>. The company name and logo come from Company Info.
// public/login-hero-photo.jpg is an illustrative, AI-generated image supplied with the approved design (not a photo of real employees).
// Replacing it with a photo of real staff needs their prior written consent (DPDP Act 2023, s.6). Present it as illustrative, never as
// the company's own staff; the visible "Illustrative image" note says so. The value cards are the company's culture, not AIRA modules (that
// is the strip below), and are worded so none reads as a contractual promise (no "benefits" beyond statutory ones, no job "stability").
// They are the same for every installation; making them editable in Company Info is a planned follow-up.

import { Fragment } from "react";
import Image from "next/image";
import { useT } from "@/hooks/useI18n";
import { BookIcon, GrowthIcon, HeartPulseIcon, LeafIcon, RupeeIcon } from "@/components/auth/LoginIcons";

interface LoginHeroProps {
  brandName: string;
  /** Company Info > Trade name (e.g. "SRIA"); the full company name stands in without it. */
  portalName: string | null;
  brandLogo: string | null;
}

type IconComponent = (props: { className?: string }) => React.JSX.Element;
type ValueKey = "Career Growth" | "Feedback & Development" | "Well-being & Balance" | "Financial Well-being" | "Personal Fulfilment";
type ValueLineKey =
  | "Learn • Build • Lead" | "Goals • Feedback • Grow" | "Health • Balance • Peace" | "Fair Pay • Statutory Benefits • Recognition"
  | "Purpose • Pride • Happiness";

const VALUES: readonly { key: ValueKey; line: ValueLineKey; Icon: IconComponent }[] = [
  { key: "Career Growth", line: "Learn • Build • Lead", Icon: GrowthIcon },
  { key: "Feedback & Development", line: "Goals • Feedback • Grow", Icon: BookIcon },
  { key: "Well-being & Balance", line: "Health • Balance • Peace", Icon: HeartPulseIcon },
  { key: "Financial Well-being", line: "Fair Pay • Statutory Benefits • Recognition", Icon: RupeeIcon },
  { key: "Personal Fulfilment", line: "Purpose • Pride • Happiness", Icon: LeafIcon },
];

function useValueLabels() {
  const t = useT();
  const titles: Record<ValueKey, string> = {
    "Career Growth": t("Career Growth"), "Feedback & Development": t("Feedback & Development"),
    "Well-being & Balance": t("Well-being & Balance"), "Financial Well-being": t("Financial Well-being"),
    "Personal Fulfilment": t("Personal Fulfilment"),
  };
  const lines: Record<ValueLineKey, string> = {
    "Learn • Build • Lead": t("Learn • Build • Lead"), "Goals • Feedback • Grow": t("Goals • Feedback • Grow"),
    "Health • Balance • Peace": t("Health • Balance • Peace"),
    "Fair Pay • Statutory Benefits • Recognition": t("Fair Pay • Statutory Benefits • Recognition"),
    "Purpose • Pride • Happiness": t("Purpose • Pride • Happiness"),
  };
  return { titles, lines };
}

export default function LoginHero({ brandName, portalName, brandLogo }: LoginHeroProps) {
  const t = useT();
  const { titles, lines } = useValueLabels();
  const name = portalName ?? brandName;
  // Translated whole, with {name} marking where the highlighted company name goes.
  const headline = t("Build a Meaningful Future with {name}").split("{name}");

  return (
    <div className="login-hero">
      <div className="login-hero-brand">
        {brandLogo ? (
          // eslint-disable-next-line @next/next/no-img-element -- the company logo is an admin-uploaded URL of unknown size and host
          <img src={brandLogo} alt={brandName} className="login-hero-logo" width={170} height={72} />
        ) : (
          <span className="login-hero-company">{brandName}</span>
        )}
      </div>

      <div className="login-hero-copy">
        <p className="login-hero-title">
          {headline.map((part, index) => (
            <Fragment key={index}>{index > 0 && <span className="login-hero-name">{name}</span>}{part}</Fragment>
          ))}
        </p>
        <div className="login-hero-bar" aria-hidden="true" />
        <p className="login-hero-lead">
          {t("A people-first workplace where your career grows, your well-being matters, and your life is more fulfilling.")}
        </p>
      </div>

      {/* Kept at its own shape and anchored to the bottom, so the person is never cropped at any width. */}
      <div className="login-hero-photo">
        <Image src="/login-hero-photo.jpg" alt="" width={296} height={500} sizes="296px" loading="eager" fetchPriority="high" className="login-hero-img" />
        <span className="login-hero-photo-note">{t("Illustrative image")}</span>
      </div>

      <ul className="login-hero-values" aria-label={t("What we stand for")}>
        {VALUES.map(({ key, line, Icon }) => (
          <li key={key}>
            <span className="login-hero-value-icon"><Icon /></span>
            <span><b>{titles[key]}</b><small>{lines[line]}</small></span>
          </li>
        ))}
      </ul>
    </div>
  );
}
