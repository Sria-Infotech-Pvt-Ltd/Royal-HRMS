// AI Assist of the Employee Directory: turns a question in plain English into the directory's own filters. Rules only: no AI service
// is called and nothing leaves the app. Words that name no filter are left in `text` and looked for among names and positions.

import { NO_TOOLBAR_FILTERS, type ToolbarFilters } from "@/lib/employeeDirectoryToolbar";
import { joiningPeriod } from "@/lib/employeeQueryDates";
import {
  ACCESS_WORDS, FILLER_WORDS, GENDER_WORDS, JOINED_PHRASES, NO_MANAGER_PHRASES, STATUS_WORDS, TYPE_WORDS, wordsOf, type Meaning, type Word,
} from "@/lib/employeeQueryWords";
import type { FieldsByKey } from "@/lib/employeeDirectory";
import type { DirectoryFilter, DirectoryOperator } from "@/types/employeeDirectory";

export interface EmployeeQueryOptions {
  departments: string[];
  branches: string[];
  /** The fields this person may filter by. */
  fields: FieldsByKey;
  today: Date;
}

export interface EmployeeQuery {
  toolbar: ToolbarFilters;
  filters: DirectoryFilter[];
  text: string;
}

/** `words` without the first place where `phrase` stands in them, or null when it does not. */
function without(words: Word[], phrase: string): Word[] | null {
  const wanted = wordsOf(phrase).map(word => word.key);
  const at = wanted.length === 0 ? -1 : words.findIndex((_, place) => wanted.every((key, offset) => words[place + offset]?.key === key));
  return at < 0 ? null : [...words.slice(0, at), ...words.slice(at + wanted.length)];
}

/** The meaning with the longest phrase in the question, so "not active" wins over "active". */
function meaningOf<Value>(words: Word[], meanings: Meaning<Value>[]): { value: Value | null; rest: Word[] } {
  const longestFirst = meanings.flatMap(({ value, phrases }) => phrases.map(phrase => ({ value, phrase })))
    .sort((first, second) => second.phrase.length - first.phrase.length);
  for (const { value, phrase } of longestFirst) {
    const rest = without(words, phrase);
    if (rest) return { value, rest };
  }
  return { value: null, rest: words };
}

const asMeanings = (names: string[]): Meaning<string>[] => names.filter(Boolean).map(name => ({ value: name, phrases: [name] }));

/** Part of a name is enough when only one name has it: "devops" for "Cloud & DevOps". */
function partlyNamed(words: Word[], names: string[]): { value: string | null; rest: Word[] } {
  const asked = new Set(words.map(word => word.key).filter(key => key.length > 1 && !FILLER_WORDS.has(key)));
  const scored = names.map(name => ({ name, shared: wordsOf(name).map(word => word.key).filter(key => asked.has(key)) }));
  const most = Math.max(0, ...scored.map(({ shared }) => shared.length));
  const best = most === 0 ? [] : scored.filter(({ shared }) => shared.length === most);
  if (best.length !== 1) return { value: null, rest: words };
  return { value: best[0].name, rest: words.filter(word => !best[0].shared.includes(word.key)) };
}

export function parseEmployeeQuery(question: string, { departments, branches, fields, today }: EmployeeQueryOptions): EmployeeQuery {
  const filters: DirectoryFilter[] = [];
  let words = wordsOf(question);
  const mayFilter = (field: string, op: DirectoryOperator) => fields.get(field)?.operators.includes(op) === true;

  function take<Value>({ value, rest }: { value: Value | null; rest: Word[] }): Value | null {
    words = rest;
    return value;
  }

  // Full names first, so a department called "Contract Management" is not read as an employment type.
  let department = take(meaningOf(words, asMeanings(departments)));
  let branch = take(meaningOf(words, asMeanings(branches)));

  const joined = mayFilter("date_of_joining", "between") ? meaningOf(words, [{ value: true, phrases: JOINED_PHRASES }]) : null;
  const period = joined?.value ? joiningPeriod(joined.rest, today) : null;
  if (period) {
    words = period.rest;
    filters.push({ field: "date_of_joining", op: "between", value: [period.from, period.to] });
  }

  const status = take(meaningOf(words, STATUS_WORDS));
  const accountAccess = take(meaningOf(words, ACCESS_WORDS));
  const employmentType = take(meaningOf(words, TYPE_WORDS));
  const gender = mayFilter("gender", "is") ? take(meaningOf(words, GENDER_WORDS)) : null;
  if (gender) filters.push({ field: "gender", op: "is", value: [gender] });
  if (mayFilter("reporting_manager", "is_empty") && take(meaningOf(words, [{ value: true, phrases: NO_MANAGER_PHRASES }]))) {
    filters.push({ field: "reporting_manager", op: "is_empty", value: null });
  }

  department ??= take(partlyNamed(words, departments));
  branch ??= take(partlyNamed(words, branches));

  return {
    toolbar: {
      ...NO_TOOLBAR_FILTERS, ...(department && { dept: department }), ...(branch && { branch }), ...(status && { status }),
      ...(accountAccess && { accountAccess }), ...(employmentType && { employmentType }),
    },
    filters,
    text: words.filter(word => !FILLER_WORDS.has(word.key)).map(word => word.raw).join(" "),
  };
}
