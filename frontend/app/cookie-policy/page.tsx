import type { Metadata } from "next";
import Link from "next/link";
import AiraWordmark from "@/components/AiraWordmark";
import { PRODUCT, VENDOR } from "@/lib/brand";
import "./cookie-policy.css";

// The cookie policy linked from the cookie notice. Open to everyone (signed in or not, see proxy.ts). It lists exactly what the app
// stores in the browser; keep it in step with lib/auth.ts and backend/apps/accounts/views/auth.py when a cookie is added or changed.
// The legal text is in English only.

export const metadata: Metadata = { title: `Cookie policy · ${PRODUCT.name}` };

interface StoredItem { name: string; purpose: string; lasts: string }

// How long the signed-in marker cookies last must match COOKIE_MAX_AGE in lib/auth.ts (7 days) and the refresh cookie on the server.
const REMEMBER_ME_LIFETIME = "7 days with \"Remember me\" ticked; until you close the browser if unticked";

const COOKIES: StoredItem[] = [
  { name: "aira_access_token", purpose: "Keeps you signed in. Not readable by scripts on the page (httpOnly); sent only over HTTPS.", lasts: "15 minutes, renewed while you use the app. Until you close the browser if you untick \"Remember me\"" },
  { name: "aira_refresh_token", purpose: "Renews your sign-in without asking for your password again. httpOnly; HTTPS only.", lasts: "7 days with \"Remember me\" ticked; until you close the browser (at most 12 hours) if unticked" },
  { name: "aira_hrms_auth", purpose: "Tells the app that this browser has signed in, so pages can send you to sign-in when needed.", lasts: REMEMBER_ME_LIFETIME },
  { name: "aira_hrms_user", purpose: "Your name, role and the menus you may see, so the screen can be drawn before data loads. Not used to decide what you may access.", lasts: REMEMBER_ME_LIFETIME },
  { name: "aira_hrms_session_only", purpose: "Set only when you signed in with \"Remember me\" unticked, so aira_hrms_auth and aira_hrms_user also end when you close the browser. Holds no data.", lasts: "Until you close the browser" },
];

const BROWSER_STORAGE: StoredItem[] = [
  { name: "Theme and language", purpose: "The colour theme and language you picked.", lasts: "Until you change them or clear site data" },
  { name: "Notices and settings", purpose: "Whether you have dismissed this cookie notice or the Face ID banner, voice assistant muting, and screen preferences.", lasts: "Until you clear site data" },
  { name: "Face ID lock timer", purpose: "How long Face ID punching stays locked after repeated failed attempts.", lasts: "Until the lock ends" },
];

const FACTS = [
  { value: String(COOKIES.length), label: "cookies, all set by this site itself" },
  { value: "0", label: "advertising, analytics or third-party tracking cookies" },
  { value: String(BROWSER_STORAGE.length), label: "preferences kept only on your device" },
  { value: "7 days", label: "the longest a sign-in is remembered, with \"Remember me\" ticked" },
];

function ItemTable({ caption, items, areNamesCode }: { caption: string; items: StoredItem[]; areNamesCode: boolean }) {
  return (
    <div className="cp-table-wrap">
      <table className="cp-table">
        <caption>{caption}</caption>
        <thead><tr><th scope="col">Name</th><th scope="col">Why it is used</th><th scope="col">How long it lasts</th></tr></thead>
        <tbody>
          {items.map(item => (
            <tr key={item.name}>
              <td data-label="Name">{areNamesCode ? <code className="cp-code">{item.name}</code> : <span className="cp-name">{item.name}</span>}</td>
              <td data-label="Why it is used">{item.purpose}</td>
              <td data-label="How long it lasts"><span className="cp-life">{item.lasts}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function CookiePolicyPage() {
  return (
    <div className="cp-page">
      <header className="cp-bar">
        <div className="cp-bar-in">
          <Link href="/dashboard" className="cp-brand" aria-label={`${PRODUCT.name} home`}><AiraWordmark /></Link>
          <Link href="/dashboard" className="cp-back"><i className="ti ti-arrow-left" aria-hidden="true" /><span>Back to {PRODUCT.name}</span></Link>
        </div>
      </header>

      <main className="cp-main">
        <section className="cp-hero">
          <span className="cp-hero-chip" aria-hidden="true"><i className="ti ti-cookie" /></span>
          <h1>Cookie policy</h1>
          <p className="cp-lede">What {PRODUCT.name} stores in your browser, and why.</p>
        </section>

        <ul className="cp-stats" aria-label="Key facts">
          {FACTS.map(fact => (
            <li key={fact.label} className="cp-stat">
              <div className="cp-stat-value">{fact.value}</div>
              <div className="cp-stat-label">{fact.label}</div>
            </li>
          ))}
        </ul>

        <section className="cp-card" aria-labelledby="cp-signin">
          <h2 id="cp-signin"><span className="cp-chip" aria-hidden="true"><i className="ti ti-lock" /></span>Only what is needed to sign you in</h2>
          <p>
            {PRODUCT.name} uses a small number of cookies, all set by this site itself, to keep you signed in securely. It does not use
            advertising, analytics or third-party tracking cookies, and it does not share cookie data with anyone.
          </p>
          <ItemTable caption="Cookies" items={COOKIES} areNamesCode />
        </section>

        <section className="cp-card" aria-labelledby="cp-storage">
          <h2 id="cp-storage"><span className="cp-chip" aria-hidden="true"><i className="ti ti-device-desktop" /></span>Other things kept in your browser</h2>
          <p>A few preferences are kept in your browser&apos;s local storage (not cookies). They never leave your device.</p>
          <ItemTable caption="Browser storage" items={BROWSER_STORAGE} areNamesCode={false} />
        </section>

        <section className="cp-card" aria-labelledby="cp-choices">
          <h2 id="cp-choices"><span className="cp-chip" aria-hidden="true"><i className="ti ti-adjustments" /></span>Your choices</h2>
          <p>
            The sign-in cookies are strictly necessary: without them you cannot sign in. You can delete all of them at any time from your
            browser&apos;s settings, which signs you out. Questions about how your personal data is handled go to your HR team or the
            administrator of this workspace.
          </p>
          <div className="cp-actions">
            <Link href="/dashboard" className="cp-button"><i className="ti ti-arrow-left" aria-hidden="true" />Back to {PRODUCT.name}</Link>
          </div>
        </section>
      </main>

      <footer className="cp-foot">© {new Date().getFullYear()} {VENDOR.name}. All rights reserved.</footer>
    </div>
  );
}
