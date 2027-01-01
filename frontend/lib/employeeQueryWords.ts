// The words AI Assist knows (Employee Directory). Whole words only, so "with" never counts as the department "IT".

import { EMPLOYMENT_TYPES, UNASSIGNED_EMPLOYMENT_TYPE } from "@/lib/employmentType";
import type { AccountAccess } from "@/types/accountAccess";
import type { EmployeeStatusFilter } from "@/app/dashboard/employees/_data";

export interface Meaning<Value> { value: Value; phrases: string[] }

/** One word of the question: as typed, and as it is compared. */
export interface Word { raw: string; key: string }

const SAME_NAMES: [RegExp, string][] = [
  [/\bhuman resources?\b/gi, "HR"], [/\binformation technology\b/gi, "IT"], [/\bquality assurance\b/gi, "QA"], [/\bdev[\s-]ops\b/gi, "DevOps"],
];

export function wordsOf(text: string): Word[] {
  return SAME_NAMES.reduce((current, [pattern, name]) => current.replace(pattern, name), text)
    .replace(/&/g, " and ").replace(/['’]s\b/gi, " ").split(/[\s,;:/|()"“”]+/)
    .map(part => part.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}+#]+$/gu, ""))
    .filter(Boolean)
    .map(raw => ({ raw, key: raw.toLowerCase() }));
}

export const STATUS_WORDS: Meaning<EmployeeStatusFilter>[] = [
  { value: "inactive", phrases: ["inactive", "not active", "no longer active", "exited", "ex employees", "ex-employees", "former", "past employees", "deactivated", "resigned", "who left", "have left", "has left", "left the company", "no longer working", "not working"] },
  { value: "notice_period", phrases: ["notice period", "on notice period", "serving notice period", "on notice", "serving notice", "under notice", "notice", "resigning", "leaving", "exiting"] },
  { value: "probation", phrases: ["probation", "on probation", "under probation", "in probation", "probationers", "probationary"] },
  { value: "onboarding_submitted", phrases: ["onboarding submitted", "submitted onboarding", "onboarding completed", "completed onboarding", "onboarding complete"] },
  { value: "onboarding", phrases: ["onboarding", "in onboarding", "being onboarded", "onboarding pending", "pending onboarding", "new joiner", "new joiners", "new hire", "new hires"] },
  { value: "stage:pre_joining", phrases: ["pre-joining", "pre joining", "prejoining", "yet to join", "not joined yet", "not yet joined", "joining soon", "future joiners", "upcoming joiners"] },
  { value: "stage:unknown", phrases: ["joining date missing", "missing joining date", "no joining date", "without joining date", "without a joining date"] },
  { value: "stage:terminated", phrases: ["terminated"] },
  { value: "active", phrases: ["active", "currently active", "current employees", "currently employed"] },
];

export const ACCESS_WORDS: Meaning<AccountAccess>[] = [
  { value: "disabled", phrases: ["disabled", "disabled account", "disabled accounts", "account disabled", "accounts disabled", "login disabled", "cannot sign in", "cannot log in", "blocked"] },
  { value: "enabled", phrases: ["enabled", "enabled account", "enabled accounts", "account enabled", "accounts enabled"] },
];

// "Consultant" is a common job title as well, so it is only the employment type when the question says so.
const TYPE_PHRASES: Record<string, string[]> = {
  Permanent: ["permanent", "full time", "full-time", "fulltime"],
  Contract: ["contract", "on contract", "contractor", "contractors", "contractual", "fixed term", "fixed-term"],
  Freelancer: ["freelancer", "freelancers", "freelance"],
  Consultant: ["consultant type", "type consultant"],
  "Part-Time": ["part-time", "part time", "part timers", "part-timers"],
  Temporary: ["temporary", "temp", "temps"],
  Intern: ["intern", "interns", "internship", "trainee", "trainees"],
};
export const TYPE_WORDS: Meaning<string>[] = [
  ...EMPLOYMENT_TYPES.map(type => ({ value: type, phrases: TYPE_PHRASES[type] ?? [type] })),
  { value: UNASSIGNED_EMPLOYMENT_TYPE, phrases: ["no employment type", "without employment type", "no employee type", "without employee type", "employee type missing"] },
];

export const GENDER_WORDS: Meaning<string>[] = [
  { value: "female", phrases: ["female", "females", "women", "woman", "ladies"] },
  { value: "male", phrases: ["male", "males", "men", "man", "gents"] },
];

export const NO_MANAGER_PHRASES = [
  "no manager", "no reporting manager", "without manager", "without a manager", "without reporting manager", "without a reporting manager",
  "missing manager", "missing reporting manager", "manager missing", "reporting manager missing",
];

export const JOINED_PHRASES = [
  "joined", "who joined", "joining", "who are joining", "joiners", "new joiner", "new joiners", "new hire", "new hires", "hired", "who were hired", "started", "date of joining", "joining date",
];

/** Words of a question that say nothing about whom to look for. */
export const FILLER_WORDS = new Set((
  "show list find get give display search filter view see look looking need want tell bring open please me us i we my our all every each everyone everybody anyone anybody any "
  + "people person persons staff employee employees member members worker workers colleague colleagues team teams record records details "
  + "in at on for from of to with and or the a an who whom whose which that this those these there is are was were be been has have had do does did "
  + "working work works belong belongs belonging currently current now still only just also how many much count number total what where when "
  + "branch branches location locations office offices city site department departments dept unit units org organisation organization company code "
  + "status stage type types account accounts employment named called name names id ids email emails"
).split(" "));
