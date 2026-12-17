import { redirect } from "next/navigation"

// Email Design is now a tab of Email Templates; this keeps old links and bookmarks working.
export default function EmailDesignRedirect() {
  redirect("/dashboard/settings/email-templates?tab=design")
}
