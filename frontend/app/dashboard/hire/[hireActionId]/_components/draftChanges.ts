// The fields of a save that differ from the draft the server last reported. Sending only these (never the whole form) means a second
// open copy of the same draft, or a stale window, cannot overwrite newer typing with its own empty boxes.

const canon = (value: unknown): string => (value === undefined || value === null || value === "" ? "" : JSON.stringify(value));

/** Settings that are not part of the draft blob: always sent when asked for. */
const ALWAYS_SENT = new Set(["employment_type", "position"]);
/** Re-sent while filled so the server's duplicate-email / duplicate-mobile warning always comes back. */
const RESENT_WHEN_FILLED = new Set(["email", "phone"]);

export function changedDraftFields(payload: Record<string, unknown>, known: Record<string, unknown>): Record<string, unknown> {
  const changed: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(payload)) {
    const isAlwaysSent = ALWAYS_SENT.has(key);
    const isResent = RESENT_WHEN_FILLED.has(key) && canon(value) !== "";
    if (isAlwaysSent || isResent || canon(value) !== canon(known[key])) changed[key] = value;
  }
  return changed;
}

const NUMBER_FIELDS = ["pan_number", "aadhaar_number", "passport_number", "uan_number", "account_number"] as const;

/** What the draft is known to hold after a save. The server answers with hidden numbers ("••••234F"), so a number that was just sent is
 *  remembered as sent: otherwise it would differ from the answer and be sent again with every autosave. */
export function knownAfterSave(returned: Record<string, unknown>, sent: Record<string, unknown>): Record<string, unknown> {
  const numbers = NUMBER_FIELDS.filter(field => field in sent).map(field => [field, sent[field]]);
  return { ...returned, ...Object.fromEntries(numbers) };
}

/** The hidden forms of the numbers on file, to put in place of typed ones once their step is left. */
export function hiddenNumbers(returned: Record<string, unknown>): Partial<Record<(typeof NUMBER_FIELDS)[number], string>> {
  return Object.fromEntries(NUMBER_FIELDS.filter(field => typeof returned[field] === "string" && returned[field] !== "").map(field => [field, returned[field]]));
}
