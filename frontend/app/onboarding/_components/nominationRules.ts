// Pure rules for the Family & nomination step: ages, nominee totals per scheme, equal split, and hints about the family list.
// No React and no network, so every rule is unit-tested on its own. A scheme that has nominees must add up to exactly 100%: every
// screen checks it here before saving, and the server checks the rows it stores again (services_family_nomination.py).

import { tr } from "@/lib/i18n/tr";
import { MINOR_AGE_YEARS, SCHEMES, type FamilyEntry, type NomineeEntry } from "./familyNominationTypes";

const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

/** Whole years between a yyyy-mm-dd date of birth and `today`; null when the date is missing, malformed or in the future. */
export function ageInYears(isoDate: string, today: Date = new Date()): number | null {
  const match = ISO_DATE.exec(isoDate ?? "");
  if (!match) return null;
  const [year, month, day] = [Number(match[1]), Number(match[2]), Number(match[3])];
  let age = today.getFullYear() - year;
  if (today.getMonth() + 1 < month || (today.getMonth() + 1 === month && today.getDate() < day)) age -= 1;
  return age >= 0 ? age : null;
}

export function isMinor(isoDate: string, today: Date = new Date()): boolean {
  const age = ageInYears(isoDate, today);
  return age !== null && age < MINOR_AGE_YEARS;
}

/** "Asha Rao" -> "AR", "meera" -> "M", "" -> "?". */
export function initialsOf(name: string): string {
  const letters = name.trim().split(/\s+/).filter(Boolean).slice(0, 2).map(word => word[0].toUpperCase());
  return letters.length > 0 ? letters.join("") : "?";
}

export type SchemeState = "empty" | "short" | "complete" | "over";

export function sharesIn(nominees: NomineeEntry[], scheme: string): NomineeEntry[] {
  return nominees.filter(nominee => (nominee.scheme || "epf_eps") === scheme);
}

export function schemeTotal(nominees: NomineeEntry[], scheme: string): number {
  return sharesIn(nominees, scheme).reduce((sum, nominee) => sum + (Number(nominee.share_percentage) || 0), 0);
}

export function schemeState(total: number, nomineeCount: number): SchemeState {
  if (nomineeCount === 0) return "empty";
  if (total > 100) return "over";
  return total === 100 ? "complete" : "short";
}

type Share = Pick<NomineeEntry, "scheme" | "share_percentage">;

/** Why these shares cannot be saved, or null: every scheme that has a nominee adds up to exactly 100%. */
export function sharesProblem(nominees: Share[]): string | null {
  const totals = new Map<string, number>();
  for (const nominee of nominees) {
    const scheme = nominee.scheme || "epf_eps";
    totals.set(scheme, (totals.get(scheme) ?? 0) + (Number(nominee.share_percentage) || 0));
  }
  for (const [value, total] of totals) {
    const scheme = tr(SCHEMES.find(entry => entry.value === value)?.label ?? value);
    if (total > 100) return tr("{scheme} nominee shares add up to {total}%. They cannot be more than 100%: reduce them by {excess}%.", { scheme, total, excess: total - 100 });
    if (total < 100) return tr("{scheme} nominee shares add up to {total}%. They must add up to exactly 100%: {remaining}% is still to be given.", { scheme, total, remaining: 100 - total });
  }
  return null;
}

/** Why the whole Family & nomination section cannot be saved, or null. */
export function familyNominationProblem(family: FamilyEntry[], nominees: NomineeEntry[]): string | null {
  if (family.some(entry => !entry.name.trim())) return tr("Name is required for every family member — remove any blank ones, or fill them in.");
  if (nominees.some(entry => !entry.family_member)) return tr("Select a family member for every nominee — remove any incomplete ones, or fill them in.");
  return sharesProblem(nominees);
}

/** Shares for `count` nominees that add up to exactly 100: 3 -> [34, 33, 33], with the extra points going to the first ones. */
export function equalShares(count: number): number[] {
  if (count <= 0) return [];
  const base = Math.floor(100 / count);
  const extra = 100 - base * count;
  return Array.from({ length: count }, (_, index) => base + (index < extra ? 1 : 0));
}

/** What is still unassigned in a scheme once this nominee's own share is left out (never negative). */
export function remainingFor(nominees: NomineeEntry[], scheme: string, excludingId: string): number {
  const others = sharesIn(nominees, scheme).filter(nominee => nominee.id !== excludingId);
  return Math.max(0, 100 - others.reduce((sum, nominee) => sum + (Number(nominee.share_percentage) || 0), 0));
}

/** The gender a relationship starts with: father and mother say it themselves, a spouse is suggested from the employee's own gender.
 *  Empty for everyone else. It is only a starting value; the card's Gender box can always be changed. */
export function usualGender(relationship: string, employeeGender = ""): string {
  if (relationship === "father") return "male";
  if (relationship === "mother") return "female";
  if (relationship === "spouse") return { male: "female", female: "male" }[employeeGender.toLowerCase()] ?? "";
  return "";
}

/** Starting values for a quick-add button. */
export function presetFor(relationship: string, employeeGender = ""): Partial<FamilyEntry> {
  const gender = usualGender(relationship, employeeGender);
  return gender ? { relationship, gender } : { relationship };
}

/** The gender after the relationship of a card is changed: it follows the new relationship unless somebody chose it by hand. */
export function genderAfterChange(entry: Pick<FamilyEntry, "relationship" | "gender">, relationship: string, employeeGender = ""): string {
  const isChosen = entry.gender !== "" && entry.gender !== usualGender(entry.relationship, employeeGender);
  return isChosen ? entry.gender : usualGender(relationship, employeeGender);
}

const SINGLE_ROLES = new Set(["father", "mother"]);

/** Ids of the second and later "father" / "mother" entries, so the card can say another one is already listed. */
export function duplicateRoleIds(entries: FamilyEntry[]): Set<string> {
  const seen = new Set<string>();
  const duplicates = new Set<string>();
  for (const entry of entries) {
    if (!SINGLE_ROLES.has(entry.relationship)) continue;
    if (seen.has(entry.relationship)) duplicates.add(entry.id);
    seen.add(entry.relationship);
  }
  return duplicates;
}

/** People who can be picked as a nominee: anyone in the list who has been given a name. */
export function namedMembers(entries: FamilyEntry[]): FamilyEntry[] {
  return entries.filter(entry => entry.name.trim() !== "");
}
