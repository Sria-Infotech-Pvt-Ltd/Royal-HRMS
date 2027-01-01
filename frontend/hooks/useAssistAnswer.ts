"use client";

import { useEffect, useState } from "react";
import clientApi from "@/lib/clientApi";
import { API } from "@/lib/api/endpoints";
import { answerTo, countRequest, type AssistAnswer, type AssistReading } from "@/lib/employeeAssist";
import type { EmployeeQuery } from "@/lib/employeeQueryParser";

const PAUSE_MS = 350;   // the count follows the typing after a short pause

async function countOf(reading: AssistReading): Promise<number> {
  const { data } = await clientApi.post<{ data: { count: number } }>(API.employees.directory.list, countRequest(reading));
  return data.data.count;
}

/** The answer to `query` as it is typed (null while it is being checked). `ask` gives it at once, for Enter and the button. */
export function useAssistAnswer(query: EmployeeQuery | null) {
  const [known, setKnown] = useState<{ query: EmployeeQuery; answer: AssistAnswer } | null>(null);

  useEffect(() => {
    if (!query) return;
    let isCurrent = true;
    const timer = setTimeout(async () => {
      const answer = await answerTo(query, countOf);
      if (isCurrent) setKnown({ query, answer });
    }, PAUSE_MS);
    return () => { isCurrent = false; clearTimeout(timer); };
  }, [query]);

  async function ask(): Promise<AssistAnswer | null> {
    if (!query) return null;
    if (known?.query === query) return known.answer;
    const answer = await answerTo(query, countOf);
    setKnown({ query, answer });
    return answer;
  }

  return { answer: known !== null && known.query === query ? known.answer : null, ask };
}
