// Downloads one language's wording when it is needed, instead of shipping all twelve with every page. The dynamic imports below become
// separate files that the browser fetches only for the language the person picked (and caches after that).

import type { LanguageCode } from "./languages";
import { hasMessages, registerMessages, type Messages } from "./translate";

const LOADERS: Readonly<Record<Exclude<LanguageCode, "en">, () => Promise<Messages>>> = {
  hi: () => import("./messages/hi").then(module => module.HINDI),
  te: () => import("./messages/te").then(module => module.TELUGU),
  bn: () => import("./messages/bn").then(module => module.BENGALI),
  mr: () => import("./messages/mr").then(module => module.MARATHI),
  ta: () => import("./messages/ta").then(module => module.TAMIL),
  gu: () => import("./messages/gu").then(module => module.GUJARATI),
  ur: () => import("./messages/ur").then(module => module.URDU),
  kn: () => import("./messages/kn").then(module => module.KANNADA),
  or: () => import("./messages/or").then(module => module.ODIA),
  ml: () => import("./messages/ml").then(module => module.MALAYALAM),
  pa: () => import("./messages/pa").then(module => module.PUNJABI),
  as: () => import("./messages/as").then(module => module.ASSAMESE),
};

const pending = new Map<LanguageCode, Promise<void>>();

/** Resolves once `language` can be translated. English needs nothing; a language already loaded resolves at once; a failed download resolves
 *  too (the screen then simply stays in English) rather than blocking the app. */
export function loadMessages(language: LanguageCode): Promise<void> {
  if (hasMessages(language) || language === "en") return Promise.resolve();
  const existing = pending.get(language);
  if (existing) return existing;
  const request = LOADERS[language]()
    .then(messages => registerMessages(language, messages))
    .catch(() => undefined)
    .finally(() => pending.delete(language));
  pending.set(language, request);
  return request;
}
