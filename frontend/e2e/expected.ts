// Expected slip figures, worked out here from the rules (NOT read from the engine). April 2026 has 30 days; the divisor is fixed 26,
// so an employed day is worth 26/30 of a payment day and each unpaid day takes one whole day off. Base 30,000 unless noted:
// BASIC = 50% of base (prorated), HRA = 40% of BASIC, SPECIAL = 30% of base (prorated), PF = round(12% of BASIC up to 15,000).

export const DAYS_IN_MONTH = 30;
export const DIVISOR = 26;
export interface Expected { payment_days: number; basic: number; hra: number; special: number; pf: number; gross: number; net: number }

const cents = (value: number): number => Math.round(value * 100) / 100;
const fourPlaces = (value: number): number => Math.round(value * 10000) / 10000;

/** One or more assignments: [base, employed days, unpaid days]. HRA and PF use the COMBINED basic, as the owner decided. */
export function expectedFor(parts: { base: number; employedDays: number; unpaidDays: number }[]): Expected {
  let paymentDays = 0, basic = 0, special = 0;
  for (const part of parts) {
    const days = Math.max(0, fourPlaces((DIVISOR * part.employedDays) / DAYS_IN_MONTH) - part.unpaidDays);
    paymentDays += days;
    basic += (part.base * 0.5 * days) / DIVISOR;
    special += (part.base * 0.3 * days) / DIVISOR;
  }
  const hra = basic * 0.4;
  const pf = Math.round(Math.min(basic, 15000) * 0.12);
  const gross = basic + hra + special;
  return { payment_days: cents(paymentDays), basic: cents(basic), hra: cents(hra), special: cents(special), pf, gross: cents(gross), net: cents(gross - pf) };
}

/** The scenario employees of `e2e_payroll_data`, April 2026. */
export const APRIL: Record<string, { what: string; expected: Expected }> = {
  E2E001: { what: "full month", expected: expectedFor([{ base: 30000, employedDays: 30, unpaidDays: 0 }]) },
  E2E002: { what: "joined on the 16th (15 days)", expected: expectedFor([{ base: 30000, employedDays: 15, unpaidDays: 0 }]) },
  E2E003: { what: "last working day the 10th (10 days)", expected: expectedFor([{ base: 30000, employedDays: 10, unpaidDays: 0 }]) },
  E2E004: { what: "2 days leave without pay", expected: expectedFor([{ base: 30000, employedDays: 30, unpaidDays: 2 }]) },
  E2E005: { what: "two half days leave without pay", expected: expectedFor([{ base: 30000, employedDays: 30, unpaidDays: 1 }]) },
  E2E006: { what: "whole month leave without pay", expected: expectedFor([{ base: 30000, employedDays: 30, unpaidDays: 30 }]) },
  E2E007: { what: "salary revised on the 20th (19 + 11 days)", expected: expectedFor([
    { base: 30000, employedDays: 19, unpaidDays: 0 }, { base: 36000, employedDays: 11, unpaidDays: 0 }]) },
  E2E008: { what: "full month (additional salary tests)", expected: expectedFor([{ base: 30000, employedDays: 30, unpaidDays: 0 }]) },
};
export const NO_ASSIGNMENT = "E2E009";
export const APRIL_START = "2026-04-01";
export const APRIL_END = "2026-04-30";

/** Slip amounts are stored to 2 decimals from days kept to 4 decimals, so compare within a few paise. */
export const TOLERANCE = 0.05;
export const close = (actual: string | number, wanted: number): boolean => Math.abs(Number(actual) - wanted) <= TOLERANCE;
