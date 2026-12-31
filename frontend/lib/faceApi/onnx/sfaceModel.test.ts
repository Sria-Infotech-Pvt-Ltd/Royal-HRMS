// The second recognition model in public/models/sface must stay the exact file the stored references come from.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { modelFileUrl, parseManifest } from "./manifest";

const FOLDER = join(process.cwd(), "public", "models", "sface");

describe("public/models/sface", () => {
  const manifest = parseManifest(JSON.parse(readFileSync(join(FOLDER, "manifest.json"), "utf8")));

  it("has a valid manifest for the version the backend is told to expect", () => {
    expect(manifest).toMatchObject({ version: "sface-2021dec", licence: "Apache-2.0", task: "recognition", crop: "arcface_112" });
    expect(modelFileUrl("/models/sface/manifest.json", manifest)).toBe("/models/sface/sface.onnx");
  });

  it("is the unchanged OpenCV Zoo file", () => {
    const hash = createHash("sha256").update(readFileSync(join(FOLDER, manifest.file))).digest("hex");
    expect(hash).toBe("0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79");
  });
});
