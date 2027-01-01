"use client";

// Hire wizard: gender and salutation follow the name until somebody chooses them (the rules are in lib/nameGender.ts).

import { useCallback, useMemo, useState } from "react";
import { NOTHING_CHOSEN, choiceFromSaved, genderFromName, titleValues, type TitleChoice, type TitleValues } from "@/lib/nameGender";

interface PersonName { firstName: string; middleName: string; lastName: string }

export function useNameDefaults({ firstName, middleName, lastName }: PersonName) {
  const [choice, setChoice] = useState<TitleChoice>(NOTHING_CHOSEN);
  const guess = useMemo(() => genderFromName(firstName, middleName, lastName), [firstName, middleName, lastName]);
  const values = useMemo(() => titleValues(choice, guess), [choice, guess]);

  const chooseGender = useCallback((gender: string) => setChoice(held => ({ ...held, gender })), []);
  const chooseSalutation = useCallback((salutation: string) => setChoice(held => ({ ...held, salutation })), []);
  /** The values of a saved draft, together with the name they were saved with. */
  const load = useCallback((saved: TitleValues, name: PersonName) =>
    setChoice(choiceFromSaved(saved, genderFromName(name.firstName, name.middleName, name.lastName))), []);

  return {
    ...values, chooseGender, chooseSalutation, load,
    /** The gender on screen came from the name, so HR is asked to check it. */
    isGenderFromName: values.gender !== "" && choice.gender === null && titleValues(choice, null).gender === "",
    /** There is a full name and still no gender: the name does not say. */
    isNameUnclear: values.gender === "" && choice.gender === null && firstName.trim().length > 2 && lastName.trim() !== "",
  };
}
