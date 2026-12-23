import { redirect } from "next/navigation";

// The rules are now the second tab of the Smart Geo Attendance page; this keeps old links and bookmarks working.
export default function SmartGeoRulesSettingsPage() {
  redirect("/dashboard/settings/smart-geo?tab=rules");
}
