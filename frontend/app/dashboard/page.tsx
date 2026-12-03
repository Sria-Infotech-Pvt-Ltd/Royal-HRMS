import { redirect } from "next/navigation";
import { getSession } from "@/lib/session";
import { resolveDashboard } from "@/lib/dashboardHome";
import HRDashboard from "./_components/HRDashboard";

// Superusers see the Workforce Dashboard and team managers the Manager dashboard (/dashboard/team). Everyone else —
// employees and HR alike — lands on the employee-style workspace (frontend/app/dashboard/ess); extra permissions add
// modules to the top bar, they do not change the home screen.
export default async function DashboardPage() {
  const session = await getSession();
  const home = session ? resolveDashboard(session) : "employee";
  if (session && home === "hr") return <HRDashboard session={session} />;
  redirect(home === "manager" ? "/dashboard/team" : "/dashboard/ess");
}
