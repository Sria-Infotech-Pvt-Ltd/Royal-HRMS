import { describe, expect, it } from "vitest";
import { ManifestError, modelFileUrl, parseManifest } from "./manifest";

const VALID = {
  id: "sface-int8", version: "sface-2021dec-int8", licence: "Apache-2.0", file: "model.onnx", task: "recognition",
  input: { width: 112, height: 112, order: "RGB", mean: [127.5, 127.5, 127.5], std: [128, 128, 128] }, crop: "arcface_112",
};

describe("parseManifest", () => {
  it("accepts a well-formed manifest and fills the defaults", () => {
    const manifest = parseManifest(VALID);
    expect(manifest.cropScale).toBe(1);
    expect(manifest.realClassIndex).toBe(1);
    expect(manifest.input.width).toBe(112);
  });

  it("refuses anything that could point the browser elsewhere or break the tensor", () => {
    const bad: unknown[] = [
      null, "x", { ...VALID, task: "other" }, { ...VALID, crop: "full" },
      { ...VALID, file: "../secret.onnx" }, { ...VALID, file: "https://evil.example/model.onnx" }, { ...VALID, file: "model.bin" },
      { ...VALID, id: "a b" }, { ...VALID, input: { ...VALID.input, width: 8 } }, { ...VALID, input: { ...VALID.input, order: "RGBA" } },
      { ...VALID, input: { ...VALID.input, std: [1, 0, 1] } }, { ...VALID, input: { ...VALID.input, mean: [1, 2] } },
      { ...VALID, cropScale: 9 }, { ...VALID, realClassIndex: -1 }, { ...VALID, licence: "" },
    ];
    for (const json of bad) expect(() => parseManifest(json), JSON.stringify(json)).toThrow(ManifestError);
  });
});

describe("modelFileUrl", () => {
  it("is always next to the manifest", () => {
    expect(modelFileUrl("/models/face-v2/manifest.json", parseManifest(VALID))).toBe("/models/face-v2/model.onnx");
  });
});
