import { describe, expect, it } from "vitest";

import { sourceOf } from "@/lib/source";

describe("sourceOf", () => {
  it("tells TED numbers from Italian codes", () => {
    expect(sourceOf("881158-2026")).toBe("ted");
    expect(sourceOf("BE7A69D232")).toBe("anac");
    // A code can hold digits only, and a tender without one gets its own name.
    expect(sourceOf("9876543210")).toBe("anac");
    expect(sourceOf("ANAC-5cbc83bf")).toBe("anac");
  });
});
