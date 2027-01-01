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
  role: SkillNeeds;
}

export type SkillImportance = "required" | "helpful";

/** A skill a position needs (organisation chart). */
export interface NeededSkill {
  skill_name: string;
  importance: SkillImportance;
  /** The part of the work it is needed for; "" when nothing was written. */
  responsibility: string;
}

/** GET /org-structure/positions/<uuid>/skills/ */
export interface PositionSkills {
  is_ready: boolean;
  waiting_message: string;
  skills: NeededSkill[];
}

export interface SkillToDevelop extends Pick<NeededSkill, "skill_name" | "responsibility"> {
  /** Skills that would do just as well. */
  alternatives: string[];
  /** The skill on the record it goes well with; "" when it is suggested for the role. */
  builds_on: string;
}

/** The employee's skills compared with those of the position they hold. */
export interface SkillNeeds {
  /** False while skills cannot be written down on a position yet (the database update is waiting). */
  is_ready: boolean;
  waiting_message: string;
  /** What they are compared with: the skills written on the position, or what is usual for the job title. "" when neither is known. */
  source: "position" | "job_title" | "";
  /** The job title; "" when the employee has none. */
  position: string;
  required_count: number;
  met_count: number;
  /** Required, and on neither list. */
  gaps: SkillToDevelop[];
  /** Required, but only a secondary skill. */
  strengthen: SkillToDevelop[];
  /** Helpful, and on neither list, then what goes well with the skills on the record. */
  next_steps: SkillToDevelop[];
}
