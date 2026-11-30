import type { Metadata } from "next";
import Link from "next/link";

// The cookie policy linked from the cookie notice. Open to everyone (signed in or not, see proxy.ts). It lists exactly what the app
// stores in the browser; keep it in step with lib/auth.ts and backend/apps/accounts/views/auth.py when a cookie is added or changed.
// The legal text is in English only.

export const metadata: Metadata = { title: "Cookie policy · Aira HRMS" };

interface StoredItem { name: string; purpose: string; lasts: string }

const COOKIES: StoredItem[] = [
  { name: "royal_access_token", purpose: "Keeps you signed in. Not readable by scripts on the page (httpOnly); sent only over HTTPS.", lasts: "15 minutes, renewed while you use the app. Until you close the browser if you untick \"Remember me\"" },
  { name: "royal_refresh_token", purpose: "Renews your sign-in without asking for your password again. httpOnly; HTTPS only.", lasts: "7 days with \"Remember me\" ticked; until you close the browser (at most 12 hours) if unticked" },
  { name: "royal_hrms_auth", purpose: "Tells the app that this browser has signed in, so pages can send you to sign-in when needed.", lasts: "8 hours" },
  { name: "royal_hrms_session_only", purpose: "Set only when you signed in with \"Remember me\" unticked, so the two cookies below also end when you close the browser. Holds no data.", lasts: "Until you close the browser" },
  { name: "royal_hrms_user", purpose: "Your name, role and the menus you may see, so the screen can be drawn before data loads. Not used to decide what you may access.", lasts: "8 hours" },
];

const BROWSER_STORAGE: StoredItem[] = [
  { name: "Theme and language", purpose: "The colour theme and language you picked.", lasts: "Until you change them or clear site data" },
  { name: "Notices and settings", purpose: "Whether you have dismissed this cookie notice or the Face ID banner, voice assistant muting, and screen preferences.", lasts: "Until you clear site data" },
  { name: "Face ID lock timer", purpose: "How long Face ID punching stays locked after repeated failed attempts.", lasts: "Until the lock ends" },
];

function ItemTable({ caption, items, areNamesCode }: { caption: string; items: StoredItem[]; areNamesCode: boolean }) {
  return (
    <table className="cookie-table">
      <caption>{caption}</caption>
      <thead><tr><th scope="col">Name</th><th scope="col">Why it is used</th><th scope="col">How long it lasts</th></tr></thead>
      <tbody>
        {items.map(item => (
          <tr key={item.name}><td>{areNamesCode ? <code>{item.name}</code> : item.name}</td><td>{item.purpose}</td><td>{item.lasts}</td></tr>
        ))}
      </tbody>
    </table>
  );
}

export default function CookiePolicyPage() {
  return (
    <main className="cookie-policy">
      <h1>Cookie policy</h1>
      <p className="lede">What Aira HRMS stores in your browser, and why.</p>

      <h2>Only what is needed to sign you in</h2>
      <p>
        Aira HRMS uses a small number of cookies, all set by this site itself, to keep you signed in securely. It does not use
        advertising, analytics or third-party tracking cookies, and it does not share cookie data with anyone.
      </p>
      <ItemTable caption="Cookies" items={COOKIES} areNamesCode />

      <h2>Other things kept in your browser</h2>
      <p>A few preferences are kept in your browser&apos;s local storage (not cookies). They never leave your device.</p>
      <ItemTable caption="Browser storage" items={BROWSER_STORAGE} areNamesCode={false} />

      <h2>Your choices</h2>
      <p>
        The sign-in cookies are strictly necessary: without them you cannot sign in. You can delete all of them at any time from your
        browser&apos;s settings, which signs you out. Questions about how your personal data is handled go to your HR team or the
        administrator of this workspace.
      </p>

      <p><Link href="/dashboard">Back to Aira HRMS</Link></p>
    </main>
  );
}
