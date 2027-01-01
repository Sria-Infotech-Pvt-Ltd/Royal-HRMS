// What AI Assist asks the directory for, and which of its two readings of an unknown word has people in it.

import { toolbarParams } from "@/lib/employeeDirectoryToolbar";
import type { EmployeeQuery } from "@/lib/employeeQueryParser";
import type { DirectoryFilter } from "@/types/employeeDirectory";

/** One way to read the question: the toolbar's filters, a search by name, ID or email, and added filters. */
export interface AssistReading {
  toolbar: EmployeeQuery["toolbar"];
  search: string;
  filters: DirectoryFilter[];
}

export interface AssistAnswer {
  reading: AssistReading;
  /** How many employees match, or null when that could not be checked. */
  count: number | null;
}

/** "developers" finds "Senior Developer" too. */
function singular(text: string): string {
  return text.length > 4 ? text.replace(/([^s])s$/i, "$1") : text;
}

/** Words that name no filter are a person's name, ID or email, or else a position. */
export function readingsOf({ toolbar, filters, text }: EmployeeQuery): AssistReading[] {
  if (!text) return [{ toolbar, search: "", filters }];
  return [
    { toolbar, search: text, filters },
    { toolbar, search: "", filters: [...filters, { field: "designation", op: "contains", value: singular(text) }] },
  ];
}

export function countRequest({ toolbar, search, filters }: AssistReading) {
  return { columns: [], filters, sort: null, toolbar: toolbarParams(toolbar, search), page: 1, page_size: 1 };
}

/** The first reading that has people in it; the first one when none has, or when the count could not be asked for. */
export async function answerTo(query: EmployeeQuery, countOf: (reading: AssistReading) => Promise<number>): Promise<AssistAnswer> {
  const readings = readingsOf(query);
  try {
    for (const reading of readings) {
      const count = await countOf(reading);
      if (count > 0) return { reading, count };
    }
    return { reading: readings[0], count: 0 };
  } catch {
    return { reading: readings[0], count: null };
  }
}
