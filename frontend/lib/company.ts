import type { Catalogue, Profile } from "./types";

export interface CompanyForm {
  name: string;
  services: string[];
  words: string;
  cpv: string;
  regions: string[];
  certificates: string[];
  turnover: Record<string, string>;
}

export const EMPTY_FORM: CompanyForm = {
  name: "",
  services: [],
  words: "",
  cpv: "",
  regions: [],
  certificates: [],
  turnover: {},
};

const isMap = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isList = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

export function splitWords(text: string): string[] {
  const words = new Map<string, string>();
  for (const part of text.split(/[,;\n]/)) {
    const word = part.trim().replace(/\s+/g, " ");
    if (word && !words.has(word.toLowerCase())) words.set(word.toLowerCase(), word);
  }
  return [...words.values()];
}

/** Read "1.200.000", "1,200,000", "€ 250 000" or "1.200,50". Returns null when it is not an amount. */
export function parseAmount(text: string): number | null {
  const clean = text.replace(/[€\s\u00a0'’]|EUR/gi, "");
  const grouped = /^\d{1,3}([.,])\d{3}(?:\1\d{3})*(?:(?!\1)[.,](\d{1,2}))?$/.exec(clean);
  if (grouped) {
    const cents = grouped[2];
    const whole = cents ? clean.slice(0, -cents.length - 1) : clean;
    return Number(`${whole.replace(/[.,]/g, "")}.${cents ?? 0}`);
  }
  const plain = /^(\d{1,15})(?:[.,](\d{1,2}))?$/.exec(clean);
  return plain ? Number(`${plain[1]}.${plain[2] ?? 0}`) : null;
}

export function showAmount(amount: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(amount);
}

/** The last six years. Buyers look at five, and tenders published last year may still be open. */
export function turnoverYears(today: string, form: CompanyForm): string[] {
  const year = Number(today.slice(0, 4));
  const recent = [1, 2, 3, 4, 5, 6].map((back) => String(year - back));
  const saved = Object.keys(form.turnover).filter((key) => /^\d{4}$/.test(key));
  return [...new Set([...recent, ...saved])].sort().reverse();
}

/** Turn the form into the profile that the API and the command line use. */
export function toProfile(form: CompanyForm, catalogue: Catalogue): Profile {
  const services: Record<string, string[]> = {};
  const cpv: string[] = [];
  for (const service of catalogue.services) {
    if (!form.services.includes(service.name)) continue;
    services[service.name] = service.phrases;
    cpv.push(...service.cpv);
  }
  const words = splitWords(form.words);
  if (words.length) services["Your words"] = words;
  if (!Object.keys(services).length) {
    throw new Error("Tick at least one kind of work, or type a word that appears in tender titles.");
  }
  for (const code of splitWords(form.cpv)) {
    if (!/^\d{2,8}(-\d)?$/.test(code)) {
      throw new Error(`“${code}” is not a CPV code. Use 2 to 8 digits, such as 9091.`);
    }
    cpv.push(code);
  }
  const turnover: Record<string, number> = {};
  for (const [year, text] of Object.entries(form.turnover)) {
    if (!text.trim()) continue;
    const amount = parseAmount(text);
    if (amount === null) throw new Error(`The turnover for ${year} is not an amount. Write it like 1,200,000.`);
    turnover[year] = amount;
  }
  return {
    name: form.name.trim().replace(/\s+/g, " ") || "My company",
    services,
    ...(cpv.length && { cpv_prefixes: [...new Set(cpv)] }),
    ...(form.regions.length && { regions: form.regions }),
    ...(form.certificates.length && { certifications: form.certificates }),
    ...(Object.keys(turnover).length && { annual_turnover_eur_ex_vat: turnover }),
  };
}

/** Read a saved profile back. Anything the form has no box for goes into the free-text fields. */
export function fromProfile(profile: unknown, catalogue: Catalogue): CompanyForm {
  if (!isMap(profile) || !isMap(profile.services) || !Object.values(profile.services).every(isList)) {
    throw new Error("This is not a company file.");
  }
  const saved = profile.services as Record<string, string[]>;
  const ticked = catalogue.services.filter((service) => Object.hasOwn(saved, service.name));
  const phrases = new Set(ticked.flatMap((service) => service.phrases));
  const cpv = new Set(ticked.flatMap((service) => service.cpv));
  const list = (value: unknown) => (isList(value) ? value : []);
  const amounts = isMap(profile.annual_turnover_eur_ex_vat) ? profile.annual_turnover_eur_ex_vat : {};
  const extra = Object.values(saved)
    .flat()
    .filter((word) => !phrases.has(word));
  return {
    name: typeof profile.name === "string" ? profile.name : "",
    services: ticked.map((service) => service.name),
    words: splitWords(extra.join(",")).join(", "),
    cpv: list(profile.cpv_prefixes)
      .filter((code) => !cpv.has(code))
      .join(", "),
    regions: list(profile.regions),
    certificates: list(profile.certifications),
    turnover: Object.fromEntries(
      Object.entries(amounts).flatMap(([year, amount]) =>
        typeof amount === "number" ? [[year, showAmount(amount)]] : [],
      ),
    ),
  };
}

/** Check a form read from browser storage, which may be old or damaged. */
export function savedForm(text: string | null): CompanyForm {
  let value: unknown;
  try {
    value = JSON.parse(text ?? "null");
  } catch {
    return EMPTY_FORM;
  }
  if (!isMap(value)) return EMPTY_FORM;
  const word = (item: unknown) => (typeof item === "string" ? item : "");
  const list = (item: unknown) => (isList(item) ? item : []);
  const turnover = isMap(value.turnover) ? value.turnover : {};
  return {
    name: word(value.name),
    services: list(value.services),
    words: word(value.words),
    cpv: word(value.cpv),
    regions: list(value.regions),
    certificates: list(value.certificates),
    turnover: Object.fromEntries(Object.entries(turnover).map(([year, amount]) => [year, word(amount)])),
  };
}
