import { expect, it } from "vitest";

import { fileName, findQuote } from "@/lib/quote";

it("finds a quotation across line breaks", () => {
  expect(findQuote("Art. 5\nuna penale  pari\nal 10% (dieci).", "una penale pari al 10% (dieci)")).toEqual([
    "Art. 5\n",
    "una penale  pari\nal 10% (dieci)",
    ".",
  ]);
  expect(findQuote("Art. 5", "penale")).toBeNull();
  expect(findQuote("Art. 5", "  ")).toBeNull();
});

it("takes the file name from a path", () => {
  expect(fileName("/data/docs/1-2026/a b.pdf")).toBe("a b.pdf");
  expect(fileName("a.pdf")).toBe("a.pdf");
});
