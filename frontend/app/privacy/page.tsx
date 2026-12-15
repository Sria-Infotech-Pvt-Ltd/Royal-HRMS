// The privacy policy, open to everyone (see proxy.ts) so it can be read before signing in: the sign-in page links here. It renders
// the same page as /dashboard/privacy, so the two can never disagree; only the outer padding differs (there is no dashboard shell here).
import PrivacyPage from "@/app/dashboard/privacy/page";

export default function PublicPrivacyPage() {
  return (
    <main style={{ width: "100%", maxWidth: 1200, margin: "0 auto", padding: "32px 16px 96px" }}>
      <PrivacyPage />
    </main>
  );
}
