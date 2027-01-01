// Skills & Expertise: the rules for adding a skill to a list, the same ones the server applies (services_employee_skills):
// whitespace trimmed and collapsed, never empty, at most SKILL_MAX_LENGTH characters, no duplicate ignoring case within the
// list or across the primary and secondary lists, at most SKILL_MAX_TOTAL skills in all.

export const SKILL_MAX_LENGTH = 150;
export const SKILL_MAX_TOTAL = 50;

/** An English message for t(), with its placeholders. */
export interface SkillProblem {
  message: string;
  params?: Record<string, string | number>;
}

export type SkillAddResult = { skills: string[]; problem: null } | { skills: string[]; problem: SkillProblem };

export function normalizeSkill(raw: string): string {
  return raw.replace(/\s+/g, " ").trim();
}

const sameSkill = (left: string, right: string) => left.toLocaleLowerCase() === right.toLocaleLowerCase();

/** Adds `raw` to `current` unless a rule refuses it. `other` is the other list (primary vs secondary). */
export function addSkill(current: string[], raw: string, other: string[], otherKind: "primary" | "secondary"): SkillAddResult {
  const skill = normalizeSkill(raw);
  if (!skill) return { skills: current, problem: { message: "A skill cannot be empty." } };
  if (skill.length > SKILL_MAX_LENGTH) {
    return { skills: current, problem: { message: "Keep each skill under {count} characters.", params: { count: SKILL_MAX_LENGTH } } };
  }
  if (current.some(existing => sameSkill(existing, skill))) {
    return { skills: current, problem: { message: "{skill} is already in this list.", params: { skill } } };
  }
  if (other.some(existing => sameSkill(existing, skill))) {
    return {
      skills: current,
      problem: {
        message: otherKind === "primary" ? "{skill} is already a primary skill." : "{skill} is already a secondary skill.",
        params: { skill },
      },
    };
  }
  if (current.length + other.length >= SKILL_MAX_TOTAL) {
    return { skills: current, problem: { message: "An employee can have up to {count} skills in all.", params: { count: SKILL_MAX_TOTAL } } };
  }
  return { skills: [...current, skill], problem: null };
}

export function removeSkill(current: string[], skill: string): string[] {
  return current.filter(existing => existing !== skill);
}

/** How many skills were added to `before` or taken off it. */
export function countSkillChanges(before: string[], after: string[]): number {
  return after.filter(skill => !before.includes(skill)).length + before.filter(skill => !after.includes(skill)).length;
}

/** The names in a free text ("Python, Django; SQL") that are not in `held` yet and could be added as a skill. */
export function skillsFromText(text: string, held: string[]): string[] {
  const found: string[] = [];
  for (const part of text.split(/[,;\n]+/)) {
    const { skills, problem } = addSkill(found, part, held, "primary");
    if (!problem) found.splice(0, found.length, ...skills);
  }
  return found;
}

/** Suggestions not already chosen in either list. */
export function availableSuggestions(suggestions: string[], current: string[], other: string[]): string[] {
  const chosen = [...current, ...other];
  return suggestions.filter(name => !chosen.some(existing => sameSkill(existing, name)));
}
