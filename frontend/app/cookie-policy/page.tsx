import type { Metadata } from "next";
import Link from "next/link";
import BrandMark from "@/components/BrandMark";
import { PRODUCT, VENDOR } from "@/lib/brand";
import CookiePolicySections from "./_content";
import "./cookie-policy.css";

// The cookie policy as opened SIGNED OUT, from the cookie notice on the sign-in page (open to everyone, see proxy.ts): it brings its own brand bar
// and footer because there is no app shell around it. Signed in, proxy.ts sends people to /dashboard/cookie-policy, the same content inside the shell.

export const metadata: Metadata = { title: `Cookie policy · ${PRODUCT.name}` };

export default function CookiePolicyPage() {
  return (
    <div className="cp-page">
      <header className="cp-bar">
        <div className="cp-bar-in">
          <Link href="/dashboard" className="cp-brand" aria-label={`${PRODUCT.name} home`}><BrandMark /></Link>
          <Link href="/dashboard" className="cp-back"><i className="ti ti-arrow-left" aria-hidden="true" /><span>Back</span></Link>
        </div>
      </header>

      <main className="cp-main">
        <section className="cp-hero">
          <span className="cp-hero-chip" aria-hidden="true"><i className="ti ti-cookie" /></span>
          <h1>Cookie policy</h1>
          <p className="cp-lede">What {PRODUCT.name} stores in your browser, and why.</p>
        </section>
        <CookiePolicySections backHref="/dashboard" />
      </main>

      <footer className="cp-foot">© {new Date().getFullYear()} {VENDOR.name}. All rights reserved.</footer>
    </div>
  );
}
