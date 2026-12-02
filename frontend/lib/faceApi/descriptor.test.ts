import { describe, expect, it } from "vitest";
import { DESCRIPTOR_LENGTH, isValidDescriptor } from "./descriptor";

const valid = () => Array.from({ length: DESCRIPTOR_LENGTH }, (_, i) => i / 1000 - 0.05);

describe("isValidDescriptor", () => {
  it("accepts exactly 128 finite numbers, as an array or a Float32Array", () => {
    expect(isValidDescriptor(valid())).toBe(true);
    expect(isValidDescriptor(Float32Array.from(valid()))).toBe(true);
  });

  it("rejects a missing, short or long vector", () => {
    expect(isValidDescriptor(null)).toBe(false);
    expect(isValidDescriptor(undefined)).toBe(false);
    expect(isValidDescriptor([])).toBe(false);
    expect(isValidDescriptor(valid().slice(1))).toBe(false);
    expect(isValidDescriptor([...valid(), 0])).toBe(false);
  });

  it("rejects NaN, Infinity and non-numbers anywhere in the vector", () => {
    for (const bad of [Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
      const vector = valid();
      vector[64] = bad;
      expect(isValidDescriptor(vector)).toBe(false);
    }
    const mixed = valid() as unknown[];   // deliberately the wrong element type, to prove the runtime check
    mixed[0] = "0.1";
    expect(isValidDescriptor(mixed as number[])).toBe(false);
  });
});
