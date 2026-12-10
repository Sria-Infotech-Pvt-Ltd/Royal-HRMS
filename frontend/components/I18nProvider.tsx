"use client";

import { Fragment, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { I18nContext, type I18n } from "@/hooks/useI18n";
import { DEFAULT_LANGUAGE, directionOf, readStoredLanguage, storeLanguage, type LanguageCode } from "@/lib/i18n/languages";
import { loadMessages } from "@/lib/i18n/loadMessages";
import { setActiveLanguage } from "@/lib/i18n/tr";
import { translate } from "@/lib/i18n/translate";

/** Holds the chosen language for the whole app. The first render is English on the server and the client alike; the saved choice is read right after.
 *  Only the chosen language's wording is downloaded (lib/i18n/loadMessages.ts), and the screen switches once it has arrived, so a language
 *  never shows half-translated. */
export default function I18nProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<LanguageCode>(DEFAULT_LANGUAGE);
  // The language most recently asked for: if someone picks two in quick succession, only the last one is applied when its file arrives.
  const requested = useRef<LanguageCode>(DEFAULT_LANGUAGE);

  const applyLanguage = useCallback((next: LanguageCode) => {
    requested.current = next;
    void loadMessages(next).then(() => {
      if (requested.current === next) setLanguageState(next);
    });
  }, []);

  useEffect(() => {
    applyLanguage(readStoredLanguage());
  }, [applyLanguage]);

  // Screen readers and browser translation tools read the language; the direction flips the page for Urdu; the language also picks the
  // font (app/language-fonts.css).
  useEffect(() => {
    document.documentElement.lang = language;
    document.documentElement.dir = directionOf(language);
  }, [language]);

  const setLanguage = useCallback((next: LanguageCode) => {
    storeLanguage(next);
    applyLanguage(next);
  }, [applyLanguage]);

  const value = useMemo<I18n>(
    () => ({ language, setLanguage, t: (text, params) => translate(language, text, params) }),
    [language, setLanguage],
  );

  // Set during render, before the children render, so every tr(...) below already sees the new language.
  setActiveLanguage(language);

  // Changing the language remounts the app below (key), so that screens using the plain tr() function, which do not subscribe to this
  // context, are evaluated again. It happens only when the language changes. GETs still in flight are shared (see useFetch), so the
  // remount right after the first page load does not repeat requests.
  return <I18nContext.Provider value={value}><Fragment key={language}>{children}</Fragment></I18nContext.Provider>;
}
