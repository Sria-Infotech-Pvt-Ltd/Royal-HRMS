// Smart Geo rules (Settings -> Smart Geo Rules). Shapes match backend apps/auto_attendance/services/rules.py (rules_view) and
// views/push_views.py (AdminPushView).

export type SmartGeoRuleKind = "bool" | "int" | "text" | "choice" | "timezone" | "statuses" | "digests" | "pem";

export type SmartGeoRuleValue = boolean | number | string | string[];

export interface SmartGeoRule {
  name: string;
  group: string;
  label: string;
  kind: SmartGeoRuleKind;
  value: SmartGeoRuleValue;
  default: SmartGeoRuleValue;
  /** A value has been saved for this rule (it is not simply following the default). */
  isChanged: boolean;
  /** Smallest number, or shortest text; only for whole-number and text rules. */
  min: number | null;
  max: number | null;
  /** The allowed values of a choice rule. */
  choices: string[] | null;
}

export interface SmartGeoRuleList {
  rules: SmartGeoRule[];
}

/** What an administrator is typing for one rule: a switch, the text of a field, or null for "back to the default". */
export type SmartGeoRuleDraft = boolean | string | null;

/** The body sent to save: a new value per rule name, or null to return that rule to its default. */
export type SmartGeoRuleChanges = Record<string, boolean | number | string | null>;

export interface SmartGeoPushStatus {
  configured: boolean;
  enabled: boolean;
}

export interface SmartGeoRuleGroup {
  group: string;
  rules: SmartGeoRule[];
}

export interface SmartGeoRuleChange {
  rule: SmartGeoRule;
  oldText: string;
  newText: string;
}
