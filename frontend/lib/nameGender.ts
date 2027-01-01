// Fills in the gender and the salutation from a new employee's name (hire wizard). It is a help for HR, never a decision: only names whose
// usual gender is clear give an answer, HR sees that the field was filled in and can change it, and what HR chose is never replaced.
// Everything happens in the browser with the list in nameGenderNames.ts; no name is sent anywhere.

import { FEMALE_MARKERS, FEMALE_NAMES, MALE_MARKERS, MALE_NAMES, MALE_SECOND_PARTS, UNCLEAR_NAMES } from "@/lib/nameGenderNames";

export type NameGender = "male" | "female";

/** Endings that belong to one gender in Indian names, for the many names no list holds (Vijayalakshmi, Nageshwar, Venkatamma). */
const FEMALE_ENDING = /(lakshmi|laxmi|latha|avathi|avati|vathi|amma|kumari|devi|priya|rani|shree|sree|mathi|eswari|eshwari|bai)$/;
const MALE_ENDING = /(esh|endra|endar|eswar|eshwar|kumar|prasad|nath|raj|raju|krishna|swamy|swami|babu|rao|murthy|mohan|chand|kanth|kant|appa|aiah|ayya|reddy|bhai|rajan)$/;
/** Shorter words are left alone: the ending would be most of the name. */
const SHORTEST_FOR_ENDING = 6;
const SHORTEST_WORD = 3;   // initials ("K", "Ch") say nothing

const wordsOf = (name: string): string[] =>
  name.toLowerCase().split(/[^a-z]+/).filter(word => word.length >= SHORTEST_WORD);

function genderOfWord(word: string): NameGender | null {
  if (UNCLEAR_NAMES.has(word)) return null;
  if (MALE_NAMES.has(word)) return "male";
  if (FEMALE_NAMES.has(word)) return "female";
  if (word.length < SHORTEST_FOR_ENDING) return null;
  if (FEMALE_ENDING.test(word)) return "female";
  return MALE_ENDING.test(word) ? "male" : null;
}

/** The usual gender of this name, or null when the name does not say, or says both (Siva Lakshmi). */
export function genderFromName(firstName: string, middleName = "", lastName = ""): NameGender | null {
  const middle = wordsOf(middleName);
  const last = wordsOf(lastName);
  const found = new Set(wordsOf(firstName).map(genderOfWord));
  if ([...middle, ...last].some(word => FEMALE_MARKERS.has(word))) found.add("female");
  if (firstName.trim() && middle.some(word => MALE_MARKERS.has(word))) found.add("male");
  found.delete(null);
  if (found.size !== 1) return null;
  const gender: NameGender = found.has("male") ? "male" : "female";
  // A middle name can be a parent's, so it never decides. It can be the second half of the first name (Vijaya Bhaskar), so it can object.
  const isContradicted = middle.some(word => ![gender, null].includes(genderOfWord(word)))
    || (gender === "female" && last.some(word => MALE_SECOND_PARTS.has(word)));
  return isContradicted ? null : gender;
}

const SALUTATION_OF: Record<string, string> = { male: "Mr.", female: "Ms." };
const GENDER_OF: Record<string, NameGender> = { "Mr.": "male", "Ms.": "female", "Mrs.": "female" };   // "Dr." does not say

/** What a person chose: null while they have not, "" when they cleared the field on purpose. */
export interface TitleChoice { gender: string | null; salutation: string | null }
export const NOTHING_CHOSEN: TitleChoice = { gender: null, salutation: null };

export interface TitleValues { gender: string; salutation: string }

/** The two fields: what was chosen, else what the other field says, else what the name says. */
export function titleValues(choice: TitleChoice, guess: NameGender | null): TitleValues {
  const gender = choice.gender ?? GENDER_OF[choice.salutation ?? ""] ?? guess ?? "";
  return { gender, salutation: choice.salutation ?? SALUTATION_OF[gender] ?? "" };
}

/** A saved draft: values that are just what the name gives keep following the name, anything else counts as chosen. */
export function choiceFromSaved(saved: TitleValues, guess: NameGender | null): TitleChoice {
  const automatic = titleValues(NOTHING_CHOSEN, guess);
  const isAutomatic = (value: string, filledIn: string) => value === "" || value === filledIn;
  const gender = isAutomatic(saved.gender, automatic.gender) ? null : saved.gender;
  const salutation = isAutomatic(saved.salutation, SALUTATION_OF[gender ?? automatic.gender] ?? "") ? null : saved.salutation;
  // "Male" saved together with "Mrs.": odd, but it is what was saved, so the salutation must not change the gender.
  const isKept = saved.gender === "" || titleValues({ gender, salutation }, guess).gender === saved.gender;
  return { gender: isKept ? gender : saved.gender, salutation };
}
