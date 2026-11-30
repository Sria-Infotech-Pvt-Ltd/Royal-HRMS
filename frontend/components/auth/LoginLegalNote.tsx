"use client";

// "By signing in, you agree to the AIRA Terms of Use and Privacy Policy", with the AIRA mark, at the bottom of the sign-in page.
// The Terms are the maker's published terms (VENDOR.termsUrl); the Privacy Policy is AIRA's own page, public at /privacy so it can
// be read before signing in. The sentence is translated whole, with {terms} and {privacy} marking where the two links go.

import Link from "next/link";
import { Fragment } from "react";
import { PRODUCT, VENDOR } from "@/lib/brand";
import { useT } from "@/hooks/useI18n";

export default function LoginLegalNote() {
  const t = useT();
  const sentence = t("By signing in, you agree to the {product} {terms} and {privacy}.", { product: PRODUCT.name });
  const links: Record<string, React.ReactNode> = {
    "{terms}": <a href={VENDOR.termsUrl} target="_blank" rel="noopener noreferrer">{t("Terms of Use")}</a>,
    "{privacy}": <Link href="/privacy">{t("Privacy Policy")}</Link>,
  };

  return (
    <p className="login-legal">
      {/* eslint-disable-next-line @next/next/no-img-element -- a 28px project asset: next/image adds nothing here */}
      <img src={PRODUCT.logo} alt="" width={28} height={28} />
      <span>
        {sentence.split(/(\{terms\}|\{privacy\})/).map((part, index) => <Fragment key={index}>{links[part] ?? part}</Fragment>)}
      </span>
    </p>
  );
}
