import type { Kind } from "./types";

/** Contract values to choose from, as [from, below] in euros. */
export const VALUES: Record<string, { name: string; from?: number; below?: number }> = {
  small: { name: "Under €150,000", below: 150_000 },
  medium: { name: "€150,000 to €1 million", from: 150_000, below: 1_000_000 },
  large: { name: "€1 to 5 million", from: 1_000_000, below: 5_000_000 },
  huge: { name: "€5 million and more", from: 5_000_000 },
};

/** The three kinds of public contracts. */
export const KINDS: Record<Kind, string> = { works: "Works", services: "Services", supplies: "Supplies" };

/** How soon a tender closes, as a filter. */
export const CLOSES: Record<string, string> = { today: "Today", week: "Next 7 days", month: "Next 30 days" };
