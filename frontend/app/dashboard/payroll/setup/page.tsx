import { redirect } from "next/navigation";

// Payroll setup (the trial payroll engine's screens, components/payrollSetup) is not in use, so nothing links to it and its old
// address opens Payroll Management. Live payroll never used it: its rules are in Settings > Payroll and Salary Setup.
export default function PayrollSetupPage() {
  redirect("/dashboard/payroll");
}
