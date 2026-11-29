"use client";

// The cookie notice at the bottom of every page (sign-in included) until the person presses "Got it". The choice is remembered in
// this browser only. It is a notice, not a consent gate: AIRA sets only the cookies it needs to sign people in (see /cookie-policy).

import Link from "next/link";
import { useEffect, useState } from "react";
import { useT } from "@/hooks/useI18n";

const SEEN_KEY = "aira_cookie_notice_seen";
const POLICY_PLACEHOLDER = "{policy}";

function hasSeenNotice(): boolean {
  try {
    return window.localStorage.getItem(SEEN_KEY) === "1";
  } catch {
    return false;   // storage blocked (private window): show the notice, it simply comes back next time
  }
}

export default function CookieNotice() {
  const t = useT();
  // Hidden until mounted: the server cannot know whether this browser has seen it, so it never flashes for people who have.
  const [isVisible, setIsVisible] = useState(false);
  useEffect(() => { setIsVisible(!hasSeenNotice()); }, []);

  function dismiss() {
    setIsVisible(false);
    try { window.localStorage.setItem(SEEN_KEY, "1"); } catch { /* not remembered; the notice returns next visit */ }
  }

  if (!isVisible) return null;
  // The sentence is translated as a whole with a {policy} placeholder, so each language keeps its own word order around the link.
  const [before, after = ""] = t("We use cookies to ensure you get the best experience. Check our {policy}.").split(POLICY_PLACEHOLDER);
  return (
    <div className="cookie-notice" role="region" aria-label={t("Cookie notice")}>
      <i className="ti ti-cookie" aria-hidden="true" />
      <p>
        {before}
        <Link href="/cookie-policy">{t("cookie policy")}</Link>
        {after}
      </p>
      <button type="button" className="rvbtn pri" onClick={dismiss}>{t("Got it")}</button>
    </div>
  );
}
