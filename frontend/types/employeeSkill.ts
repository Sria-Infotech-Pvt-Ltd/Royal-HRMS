/** One skill on the signed-in employee's own profile (GET /employees/me/skills/). */
export interface EmployeeSkill {
  id: string;
  skill_name: string;
  /** True for a primary skill (chosen on the employee record); a skill added in Skills & Certificates starts as secondary. */
  is_primary: boolean;
  /** "" when no certificate was uploaded. */
  certificate_name: string;
  certificate_size: number | null;
  /** Backend link that streams the certificate (the stored file is private); null when none was uploaded. */
  certificate_url: string | null;
  created_at: string;
}

/** The two lists on an employee record (Employment & Assignment → Skills & Expertise). */
export interface EmployeeSkillLists {
  primary_skills: string[];
  secondary_skills: string[];
}

/** GET /employees/<uuid>/skills/ */
export interface EmployeeSkillListsResponse extends EmployeeSkillLists {
  can_edit: boolean;
}
