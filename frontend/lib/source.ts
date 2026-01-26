/** The two official registers that notices come from. */
export const SOURCES = { ted: "TED", anac: "ANAC" } as const;
export type Source = keyof typeof SOURCES;

/** TED numbers its notices "881158-2026". A tender from ANAC goes by its Italian code (CIG). */
export function sourceOf(id: string): Source {
  return /^\d+-\d{4}$/.test(id) ? "ted" : "anac";
}
