/**
 * The one standard for how a person's name is saved: Title Case, single spaces.
 * This mirrors backend/core/names.py rule for rule (the server is what actually saves the name); it only lets a form show
 * "will be saved as" before the person presses Save. Keep both in step, and keep lib/cleanPersonName.test.ts in step with
 * backend/core/tests_names.py.
 */
const PARTICLES = new Set(["bin", "bint", "van", "von", "der", "den", "de", "del", "della", "di", "da", "du", "la", "le", "al", "el", "ibn", "binti"])
const ROMAN_SUFFIXES = new Set(["ii", "iii", "iv", "vi", "vii", "viii"])
const APOSTROPHES = ["'", "\u2019"]

const capitalise = (piece: string): string => piece.slice(0, 1).toUpperCase() + piece.slice(1).toLowerCase()

function apostropheWord(word: string): string {
  const mark = APOSTROPHES.find(candidate => word.includes(candidate))
  return mark ? word.split(mark).map(capitalise).join(mark) : capitalise(word)
}

function plainWord(word: string): string {
  const lowered = word.toLowerCase()
  if (lowered.length > 3 && lowered.startsWith("mc") && /\p{L}/u.test(lowered[2] ?? "")) return `Mc${capitalise(lowered.slice(2))}`
  return apostropheWord(word)
}

function oneWord(word: string, isFirst: boolean): string {
  const stripped = word.replace(/\.+$/, "")
  if (stripped.length === 1 && /\p{L}/u.test(stripped)) return word.toUpperCase()
  if (word.includes("-")) return word.split("-").map(plainWord).join("-")
  if (!isFirst && PARTICLES.has(stripped.toLowerCase())) return word.toLowerCase()
  if (!isFirst && ROMAN_SUFFIXES.has(stripped.toLowerCase())) return word.toUpperCase()
  return plainWord(word)
}

/** The name in the standard format: trimmed, single spaces, each word in Title Case. */
export function cleanPersonName(name: string): string {
  const spaced = (name ?? "").replace(/(?<=[\p{L}])\.(?=[\p{L}])/gu, ". ")
  return spaced.split(/\s+/).filter(Boolean).map((word, index) => oneWord(word, index === 0)).join(" ")
}
