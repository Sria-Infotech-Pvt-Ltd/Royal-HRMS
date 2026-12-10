// Every language's wording at once, registered with translate(). Only tests use this (to check that all twelve languages cover the same
// texts); the app loads one language at a time through loadMessages.ts, so nothing in the app may import this file.

import type { LanguageCode } from "./languages";
import { HINDI } from "./messages/hi";
import { TELUGU } from "./messages/te";
import { BENGALI } from "./messages/bn";
import { MARATHI } from "./messages/mr";
import { TAMIL } from "./messages/ta";
import { GUJARATI } from "./messages/gu";
import { URDU } from "./messages/ur";
import { KANNADA } from "./messages/kn";
import { ODIA } from "./messages/or";
import { MALAYALAM } from "./messages/ml";
import { PUNJABI } from "./messages/pa";
import { ASSAMESE } from "./messages/as";
import { registerMessages, type Messages } from "./translate";

export const MESSAGES: Readonly<Record<Exclude<LanguageCode, "en">, Messages>> = {
  hi: HINDI, te: TELUGU, bn: BENGALI, mr: MARATHI, ta: TAMIL, gu: GUJARATI, ur: URDU, kn: KANNADA, or: ODIA, ml: MALAYALAM, pa: PUNJABI, as: ASSAMESE,
};

for (const [code, messages] of Object.entries(MESSAGES)) registerMessages(code as LanguageCode, messages); // the keys are exactly the language codes
