"use client";

// "Welcome to SRIA HR Portal" and its strapline, under the AIRA mark on the sign-in card. The short name comes from Company Info > Trade
// name; without one the heading reads "Welcome to your HR Portal". The sentence is translated whole, with {name} marking the highlight.

import { Fragment } from "react";
import { useT } from "@/hooks/useI18n";

interface LoginWelcomeProps {
  /** Company Info > Trade name (e.g. "SRIA"), or null. */
  portalName: string | null;
}

export default function LoginWelcome({ portalName }: LoginWelcomeProps) {
  const t = useT();
  const title = portalName ? t("Welcome to {name} HR Portal").split("{name}") : [t("Welcome to your HR Portal")];

  return (
    <>
      <h1 className="login-title">
        {title.map((part, index) => (
          <Fragment key={index}>{index > 0 && <span>{portalName}</span>}{part}</Fragment>
        ))}
      </h1>
      <p className="login-subtitle">{t("People • Growth • Well-being • Together")}</p>
    </>
  );
}
