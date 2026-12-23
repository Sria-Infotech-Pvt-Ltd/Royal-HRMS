// Pure helpers for the Smart Geo Rules screen: grouping, what a draft means, and what is sent to the server.
import type {
  SmartGeoRule, SmartGeoRuleChanges, SmartGeoRuleDraft, SmartGeoRuleGroup, SmartGeoRuleValue,
} from "@/types/smartGeoRules";

const FIRST_GROUP = "Push reminders";
const WHOLE_NUMBER = /^-?\d+$/;
const LONG_TEXT_SHOWN = 40;

/** Rules in the server's order, grouped by their group name; the Push reminders group always comes first. */
export function groupRules(rules: SmartGeoRule[]): SmartGeoRuleGroup[] {
  const groups: SmartGeoRuleGroup[] = [];
  for (const rule of rules) {
    const existing = groups.find(item => item.group === rule.group);
    if (existing) existing.rules.push(rule);
    else groups.push({ group: rule.group, rules: [rule] });
  }
  return [...groups.filter(item => item.group === FIRST_GROUP), ...groups.filter(item => item.group !== FIRST_GROUP)];
}

/** A rule value in the form the editor holds it: a switch stays a boolean, everything else is text. */
export function editorForm(value: SmartGeoRuleValue): boolean | string {
  if (typeof value === "boolean") return value;
  return Array.isArray(value) ? value.join(", ") : String(value);
}

function isEditable(rule: SmartGeoRule): boolean {
  return rule.kind !== "statuses";
}

/** What the editor shows now: the draft, or the saved value; a draft of null shows the default. */
export function currentEditorValue(rule: SmartGeoRule, draft: SmartGeoRuleDraft | undefined): boolean | string {
  if (draft === undefined) return editorForm(rule.value);
  return draft === null ? editorForm(rule.default) : draft;
}

function normalised(rule: SmartGeoRule, value: boolean | string): boolean | string {
  return typeof value === "string" && rule.kind !== "pem" ? value.trim() : value;
}

/** Does this draft change anything? A reset only counts when a value has been saved for the rule. */
export function isRealChange(rule: SmartGeoRule, draft: SmartGeoRuleDraft | undefined): boolean {
  if (draft === undefined || !isEditable(rule)) return false;
  if (draft === null) return rule.isChanged;
  return normalised(rule, draft) !== normalised(rule, editorForm(rule.value));
}

/** Text for showing a value to a person (a switch reads Switched on/off; empty text reads as given by `empty`). */
export function displayValue(rule: SmartGeoRule, value: SmartGeoRuleValue, words: { on: string; off: string; empty: string }): string {
  if (typeof value === "boolean") return value ? words.on : words.off;
  const text = editorForm(value);
  if (typeof text === "string" && text.trim() === "") return words.empty;
  const shown = String(text);
  return rule.kind === "pem" && shown.length > LONG_TEXT_SHOWN ? `${shown.slice(0, LONG_TEXT_SHOWN)}…` : shown;
}

/** The value to send for one draft, or null as "back to the default". A whole-number rule with something else typed is invalid. */
export function toWire(rule: SmartGeoRule, draft: SmartGeoRuleDraft): { isValid: true; value: boolean | number | string | null } | { isValid: false } {
  if (draft === null || typeof draft === "boolean") return { isValid: true, value: draft };
  if (rule.kind === "int") {
    const text = draft.trim();
    return WHOLE_NUMBER.test(text) ? { isValid: true, value: Number(text) } : { isValid: false };
  }
  return { isValid: true, value: rule.kind === "pem" ? draft : draft.trim() };
}

/** The drafts of one group that really change something, as a save body; null when a whole-number rule holds text that is not a number. */
export function buildChanges(rules: SmartGeoRule[], drafts: Record<string, SmartGeoRuleDraft>): SmartGeoRuleChanges | null {
  const changes: SmartGeoRuleChanges = {};
  for (const rule of rules) {
    const draft = drafts[rule.name];
    if (!isRealChange(rule, draft)) continue;
    const wire = toWire(rule, draft);
    if (!wire.isValid) return null;
    changes[rule.name] = wire.value;
  }
  return changes;
}
