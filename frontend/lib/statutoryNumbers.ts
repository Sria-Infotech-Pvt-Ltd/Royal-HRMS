// How each statutory and bank number is typed and when it is complete. The server checks the same rules (services_statutory_rules.py).

import type { NumberRule } from "@/components/documents/SecretNumberField";

const digits = (raw: string): string => raw.replace(/\D/g, "");
const lettersAndDigits = (raw: string): string => raw.toUpperCase().replace(/[^A-Z0-9]/g, "");

export type NumberField = "pan_number" | "aadhaar_number" | "passport_number" | "uan_number" | "account_number";

export const NUMBER_RULES: Record<NumberField, NumberRule> = {
  pan_number: { clean: lettersAndDigits, isComplete: value => /^[A-Z]{5}\d{4}[A-Z]$/.test(value), maxLength: 10, placeholder: "ABCDE1234F" },
  aadhaar_number: { clean: digits, isComplete: value => value.length === 12, maxLength: 12, placeholder: "123456789012" },
  passport_number: { clean: lettersAndDigits, isComplete: value => /^[A-Z0-9]{6,9}$/.test(value), maxLength: 9 },
  uan_number: { clean: digits, isComplete: value => value.length === 12, maxLength: 12 },
  account_number: { clean: digits, isComplete: value => value.length >= 9 && value.length <= 18, maxLength: 18 },
};
