"use client";
// The route guard (proxy.ts) sends a signed-in user here when their 15-minute
// access token has expired, instead of guessing their onboarding status or
// permissions. This page renews the token with the app's shared refresh
// (lib/clientApi refreshSession — one refresh at a time) and then reopens the
// page that was requested, where the guard decides with fresh claims.
import { useEffect, useState } from "react";
import { refreshSession } from "@/lib/clientApi";
import { clearAuth } from "@/lib/auth";
import { safeNextPath, shouldStopRetrying } from "./_logic";

const ATTEMPT_KEY = "royal_session_check";

export default function SessionCheckPage() {
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const next = safeNextPath(new URLSearchParams(window.location.search).get("next"));

    // Renewed a moment ago and the guard sent us straight back: the new token
    // isn't being kept, so stop here rather than loop.
    const now = Date.now();
    const last = Number(window.sessionStorage.getItem(ATTEMPT_KEY) || 0);
    if (attempt === 0 && shouldStopRetrying(last, now)) {
      window.sessionStorage.removeItem(ATTEMPT_KEY);
      setError("We couldn't restore your session. Please sign in again.");
      return;
    }

    let cancelled = false;
    refreshSession()
      .then(() => {
        if (cancelled) return;
        window.sessionStorage.setItem(ATTEMPT_KEY, String(now));
        window.location.replace(next);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const e = err as { status?: number; message?: string };
        // clientApi reports a network failure as status 500; only a real
        // refusal (expired/invalid refresh token) ends the session.
        if (e?.status === 400 || e?.status === 401 || e?.status === 403) {
          // The server refused the refresh: the session is over.
          clearAuth();
          window.location.replace("/login");
          return;
        }
        setError(e?.message || "We couldn't reach the server. Check your connection and try again.");
      });
    return () => { cancelled = true; };
  }, [attempt]);

  return (
    <div style={{ minHeight: "100vh", display: "flex", alignItems: "center", justifyContent: "center", padding: "1.5rem" }}>
      <div style={{ textAlign: "center", maxWidth: 420 }}>
        {error ? (
          <>
            <p role="alert" style={{ color: "var(--error)", marginBottom: "1rem" }}>{error}</p>
            <div style={{ display: "flex", gap: ".75rem", justifyContent: "center" }}>
              <button type="button" className="btn btn-filled" onClick={() => { setError(null); setAttempt(a => a + 1); }}>
                Try again
              </button>
              <button type="button" className="btn" onClick={() => { clearAuth(); window.location.replace("/login"); }}>
                Sign in
              </button>
            </div>
          </>
        ) : (
          <p style={{ color: "var(--on-variant)" }}>
            <i className="ti ti-loader-2 animate-spin" /> Restoring your session…
          </p>
        )}
      </div>
    </div>
  );
}
