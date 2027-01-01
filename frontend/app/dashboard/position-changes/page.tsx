"use client";

// Position changes are a section of the Inbox. This address stays for bookmarks and notifications: whoever has an Inbox is taken to the
// section there, with the same request open; somebody who only follows the requests they raised has no Inbox and sees them here.

import { Suspense, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import { useT } from "@/hooks/useI18n";
import { withTabParam } from "@/hooks/useUrlTab";
import { APPROVALS_PATH } from "@/lib/approvalSections";
import { canOpenRoute } from "@/lib/routeAccess";
import PositionChangeWorkspace from "./_components/PositionChangeWorkspace";
import "@/components/positionChange/positionChange.css";

export default function PositionChangesPage() {
  return (
    <Suspense fallback={null}>
      <PositionChanges />
    </Suspense>
  );
}

function PositionChanges() {
  const t = useT();
  const router = useRouter();
  const user = useCurrentUser();
  const hasInbox = user !== null && (user.is_superuser === true || canOpenRoute(user, APPROVALS_PATH));
  useEffect(() => {
    if (hasInbox) router.replace(`${APPROVALS_PATH}${withTabParam(window.location.search, "section", "position_changes")}`);
  }, [hasInbox, router]);
  if (!user || hasInbox) return null;
  return (
    <>
      <div className="pagehead">
        <div>
          <h1>{t("Position Change")} <em className="hl">{t("Approvals")}</em></h1>
          <p className="lede">{t("A position changes only after HR approves the request.")}</p>
        </div>
      </div>
      <PositionChangeWorkspace />
    </>
  );
}
