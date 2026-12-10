// Looks up the wording for a piece of English text. The English text itself is the key, so a screen reads naturally in the code and
// anything not yet translated simply stays in English instead of showing a code like "nav.leave".
//
//   t("Sign in")                                  -> "साइन इन करें" in Hindi
//   t("Sign in to your {brand} account", { brand: "AIRA" })   -> {brand} is filled in after translating
//
// Only the language the person chose is downloaded (see loadMessages.ts), not all twelve: each is about 1 MB of source. A language whose
// wording is not loaded yet reads in English until it arrives. Tests that need every language import ./allMessages instead.

import type { LanguageCode } from "./languages";

export type Messages = Readonly<Record<string, string>>;
export type TranslateParams = Readonly<Record<string, string | number>>;

const loaded = new Map<LanguageCode, Messages>();

/** Makes a language's wording available to translate(). Called by loadMessages() when its file has arrived. */
export function registerMessages(language: LanguageCode, messages: Messages): void {
  loaded.set(language, messages);
}

export function hasMessages(language: LanguageCode): boolean {
  return language === "en" || loaded.has(language);
}

export function fillParams(text: string, params?: TranslateParams): string {
  if (!params) return text;
  return text.replace(/\{(\w+)\}/g, (placeholder, name: string) => (name in params ? String(params[name]) : placeholder));
}

export function translate(language: LanguageCode, text: string, params?: TranslateParams): string {
  const wording = language === "en" ? text : loaded.get(language)?.[text] ?? text;
  return fillParams(wording, params);
}
