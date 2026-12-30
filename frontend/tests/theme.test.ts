import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { readTheme } from "@/lib/theme";

const css = readFileSync(join(import.meta.dirname, "../app/globals.css"), "utf8");

/** The colors of one block, by name. */
function colors(start: string): Record<string, string> {
  const block = css.slice(css.indexOf(start)).split("}")[0]!;
  return Object.fromEntries([...block.matchAll(/--([\w-]+): (#[0-9a-f]{6});/g)].map(([, name, hex]) => [name, hex]));
}

function contrast(one: string, other: string): number {
  const light = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((at) => {
      const part = parseInt(hex.slice(at, at + 2), 16) / 255;
      return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
  };
  const [high, low] = [light(one), light(other)].sort((a, b) => b - a);
  return (high! + 0.05) / (low! + 0.05);
}

const light = colors(":root {");
const dark = { ...light, ...colors(':root[data-theme="dark"]') };

describe("light and dark mode", () => {
  it("starts light, and only a known choice changes it", () => {
    expect([undefined, "", "blue", "light"].map(readTheme)).toEqual(["light", "light", "light", "light"]);
    expect(readTheme("dark")).toBe("dark");
  });

  it.each([
    ["light", light],
    ["dark", dark],
  ])("has readable words in %s mode", (_name, set) => {
    const pairs = [
      ...["page", "bar", "card", "paper"].flatMap((back) =>
        ["ink", "muted", "faint", "accent", "red"].map((ink) => [ink, back]),
      ),
      ["green", "green-tint"],
      ["accent", "accent-tint"],
      ["red", "red-tint"],
      ["amber", "amber-tint"],
      ["ink", "selected"],
      ["muted", "strip"],
      ["gold-ink", "gold"],
      ["header", "gold"],
      ["header-ink", "header"],
      ["paper-white", "primary"],
      ["paper-white", "red-fill"],
      ["sheet-ink", "sheet"],
    ];
    const weak = pairs.filter(
      ([ink, back]) => contrast({ ...set, "paper-white": "#ffffff" }[ink!]!, set[back!]!) < 4.5,
    );
    expect(weak).toEqual([]);
  });
});
