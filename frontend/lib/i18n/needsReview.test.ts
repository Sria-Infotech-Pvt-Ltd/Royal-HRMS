import { describe, expect, it } from "vitest";
import { LANGUAGE_ENGLISH_NAMES } from "./languages";
import { NEEDS_REVIEW } from "./needsReview";
import "./allMessages";
import { translate } from "./translate";
import type { LanguageCode } from "./languages";

describe("translations marked as needing review", () => {
  it("every listed text has a wording in every language (the list only names real texts)", () => {
    const codes = Object.keys(LANGUAGE_ENGLISH_NAMES).filter(code => code !== "en") as LanguageCode[];
    const missing: string[] = [];
    for (const [screen, entry] of Object.entries(NEEDS_REVIEW)) {
      for (const text of entry.texts) {
        for (const code of codes) {
          if (translate(code, text) === text) missing.push(`${screen} / ${code}: ${text}`);
        }
      }
    }
    expect(missing).toEqual([]);
  });
});
