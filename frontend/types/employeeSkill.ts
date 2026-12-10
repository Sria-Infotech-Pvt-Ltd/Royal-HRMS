/** One skill on the signed-in employee's own profile (GET /employees/me/skills/). */
export interface EmployeeSkill {
  id: string;
  skill_name: string;
  /** "" when no certificate was uploaded. */
  certificate_name: string;
  certificate_size: number | null;
  /** Backend link that streams the certificate (the stored file is private); null when none was uploaded. */
  certificate_url: string | null;
  created_at: string;
}
