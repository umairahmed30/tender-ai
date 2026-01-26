import type { T } from "./i18n/translate";
import type { Catalogue, CertificateDetails, PastContract, Profile } from "./types";

export interface CompanyForm {
  name: string;
  services: string[];
  words: string;
  cpv: string;
  regions: string[];
  certificates: string[];
  turnover: Record<string, string>;
  /** The last day of each certificate, as "2027-06-30". Empty when it is not known. */
  certificateDates: Record<string, string>;
  certificateDetails: Record<string, CertificateRow>;
  contracts: ContractRow[];
}

/** What else is known about a certificate, as it is typed. */
export type CertificateRow = Required<CertificateDetails>;
export const EMPTY_CERTIFICATE: CertificateRow = { issuer: "", number: "", scope: "", issued: "", file: "" };

/** One past contract as it is typed. Only the title, the year and the amount must be there. */
export interface ContractRow {
  title: string;
  ended: string;
  amount: string;
  buyer: string;
  start: string;
  end: string;
  services: string[];
  cpv: string;
  role: string;
  file: string;
}

/** A new row of the form. Fields that stay empty are not saved. */
export const EMPTY_CONTRACT: ContractRow = {
  title: "",
  ended: "",
  amount: "",
  buyer: "",
  start: "",
  end: "",
  services: [],
  cpv: "",
  role: "",
  file: "",
};

/** What the company did in a past contract. The keys are the words of the Python server. */
export const ROLES: Record<string, string> = {
  sole: "Alone",
  lead: "Leader of a group",
  member: "Member of a group",
  subcontractor: "Subcontractor",
};

export const EMPTY_FORM: CompanyForm = {
  name: "",
  services: [],
  words: "",
  cpv: "",
  regions: [],
  certificates: [],
  turnover: {},
  certificateDates: {},
  certificateDetails: {},
  contracts: [],
};

const isMap = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const isList = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

/** Keep only the entries that are text. */
const texts = (value: unknown): Record<string, string> =>
  isMap(value)
    ? Object.fromEntries(
        Object.entries(value).filter((entry): entry is [string, string] => typeof entry[1] === "string"),
      )
    : {};

const word = (value: unknown) => (typeof value === "string" ? value : "");
const list = (value: unknown) => (isList(value) ? value : []);

/** Leave out what was not filled in. */
const filledIn = (row: object) =>
  Object.fromEntries(
    Object.entries(row).flatMap(([key, text]) => (word(text).trim() ? [[key, word(text).trim()]] : [])),
  );

const certificateRows = (value: unknown): Record<string, CertificateRow> =>
  isMap(value)
    ? Object.fromEntries(
        Object.entries(value)
          .filter(([, item]) => isMap(item))
          .map(([name, item]) => [name, { ...EMPTY_CERTIFICATE, ...texts(item) }]),
      )
    : {};

/** Split what was typed at commas, semicolons and lines, and leave out repeats. */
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

/** An amount as it stands in the form, without the euro sign. */
export function showAmount(t: T, amount: number): string {
  return new Intl.NumberFormat(t.lang === "en" ? "en-US" : t.locale, {
    useGrouping: "always",
    maximumFractionDigits: 2,
  }).format(amount);
}

/** The last six years. Buyers look at five, and tenders published last year may still be open. */
export function turnoverYears(today: string, form: CompanyForm): string[] {
  const year = Number(today.slice(0, 4));
  const recent = [1, 2, 3, 4, 5, 6].map((back) => String(year - back));
  const saved = Object.keys(form.turnover).filter((key) => /^\d{4}$/.test(key));
  return [...new Set([...recent, ...saved])].sort().reverse();
}

/** Turn the form into the profile that the API and the command line use. */
export function toProfile(t: T, form: CompanyForm, catalogue: Catalogue): Profile {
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
    throw new Error(t("Tick at least one kind of work, or type a word that appears in tender titles."));
  }
  for (const code of splitWords(form.cpv)) {
    if (!/^\d{2,8}(-\d)?$/.test(code)) {
      throw new Error(t("“{0}” is not a CPV code. Use 2 to 8 digits, such as 9091.", code));
    }
    cpv.push(code);
  }
  const turnover: Record<string, number> = {};
  for (const [year, text] of Object.entries(form.turnover)) {
    if (!text.trim()) continue;
    const amount = parseAmount(text);
    if (amount === null) throw new Error(t("The turnover for {0} is not an amount. Write it like 1,200,000.", year));
    turnover[year] = amount;
  }
  const dates = Object.fromEntries(
    form.certificates.flatMap((name) => {
      const day = form.certificateDates[name];
      return day ? [[name, day]] : [];
    }),
  );
  const details = Object.fromEntries(
    form.certificates.flatMap((name) => {
      const row = filledIn(form.certificateDetails[name] ?? {}) as CertificateDetails;
      const end = dates[name];
      if (row.issued && end && end < row.issued) throw new Error(t("{0} cannot end before it was issued.", name));
      return Object.keys(row).length ? [[name, row]] : [];
    }),
  );
  const contracts = form.contracts
    .filter((row) => Object.values(row).some((text) => text.length))
    .map((row) => readContract(t, row));
  return {
    name: form.name.trim().replace(/\s+/g, " ") || t("My company"),
    services,
    ...(cpv.length && { cpv_prefixes: [...new Set(cpv)] }),
    ...(form.regions.length && { regions: form.regions }),
    ...(form.certificates.length && { certifications: form.certificates }),
    ...(Object.keys(turnover).length && { annual_turnover_eur_ex_vat: turnover }),
    ...(Object.keys(dates).length && { certificate_expiry: dates }),
    ...(Object.keys(details).length && { certificate_details: details }),
    ...(contracts.length && { past_contracts: contracts }),
  };
}

function readContract(t: T, row: ContractRow): PastContract {
  const { amount, start, end } = row;
  const name = row.title.trim();
  const ended = end ? end.slice(0, 4) : row.ended;
  if (!name) throw new Error(t("Give each past contract a title, or remove it."));
  if (!/^(19[5-9]\d|20\d\d)$/.test(ended.trim()))
    throw new Error(t("Write the year when “{0}” ended, such as 2024.", name));
  const euros = parseAmount(amount);
  if (euros === null) throw new Error(t("The value of “{0}” is not an amount. Write it like 1,200,000.", name));
  if (start && (end || `${ended.trim()}-12-31`) < start)
    throw new Error(t("“{0}” cannot end before it started.", name));
  const cpv = splitWords(row.cpv);
  const wrong = cpv.find((code) => !/^\d{2,8}(-\d)?$/.test(code));
  if (wrong) throw new Error(t("“{0}” is not a CPV code. Use 2 to 8 digits, such as 9091.", wrong));
  const { buyer, role, file } = row;
  return {
    title: name,
    ended: Number(ended),
    amount_eur: euros,
    ...filledIn({ buyer, start, end, role, file }),
    ...(row.services.length && { services: row.services }),
    ...(cpv.length && { cpv }),
  };
}

const contractRow = (item: Record<string, unknown>): ContractRow => ({
  title: word(item.title),
  ended: word(item.ended),
  amount: word(item.amount),
  buyer: word(item.buyer),
  start: word(item.start),
  end: word(item.end),
  services: list(item.services),
  cpv: word(item.cpv),
  role: word(item.role),
  file: word(item.file),
});

/** Read a saved profile back. Anything the form has no box for goes into the free-text fields. */
export function fromProfile(t: T, profile: unknown, catalogue: Catalogue): CompanyForm {
  if (!isMap(profile) || !isMap(profile.services) || !Object.values(profile.services).every(isList)) {
    throw new Error(t("This is not a company file."));
  }
  const saved = profile.services as Record<string, string[]>;
  const ticked = catalogue.services.filter((service) => Object.hasOwn(saved, service.name));
  const phrases = new Set(ticked.flatMap((service) => service.phrases));
  const cpv = new Set(ticked.flatMap((service) => service.cpv));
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
    certificateDates: texts(profile.certificate_expiry),
    certificateDetails: certificateRows(profile.certificate_details),
    contracts: (Array.isArray(profile.past_contracts) ? profile.past_contracts : []).filter(isMap).map((item) => ({
      ...contractRow({ ...item, cpv: list(item.cpv).join(", ") }),
      ended: typeof item.ended === "number" ? String(item.ended) : "",
      amount: typeof item.amount_eur === "number" ? showAmount(t, item.amount_eur) : "",
    })),
    turnover: Object.fromEntries(
      Object.entries(amounts).flatMap(([year, amount]) =>
        typeof amount === "number" ? [[year, showAmount(t, amount)]] : [],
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
  const turnover = isMap(value.turnover) ? value.turnover : {};
  return {
    name: word(value.name),
    services: list(value.services),
    words: word(value.words),
    cpv: word(value.cpv),
    regions: list(value.regions),
    certificates: list(value.certificates),
    certificateDates: texts(value.certificateDates),
    certificateDetails: certificateRows(value.certificateDetails),
    contracts: (Array.isArray(value.contracts) ? value.contracts : []).filter(isMap).map(contractRow),
    turnover: Object.fromEntries(Object.entries(turnover).map(([year, amount]) => [year, word(amount)])),
  };
}

/** Which optional parts of the form are still empty. */
export function missingParts(t: T, form: CompanyForm): string[] {
  const filled = (values: string[]) => values.some((value) => value.trim());
  return [
    !form.regions.length && "regions (now all of Italy)",
    !filled(Object.values(form.turnover)) && "yearly turnover",
    !form.certificates.length && "certificates",
    !form.contracts.length && "past contracts",
    !filled([form.words, form.cpv]) && "extra words or CPV codes",
  ].flatMap((part) => (part ? [t(part)] : []));
}

const WARN_DAYS = 60;

/** Certificates that ran out, or will within two months. */
export function endingCertificates(profile: Profile, today: string): string[] {
  const limit = new Date(Date.parse(today) + WARN_DAYS * 86_400_000).toISOString().slice(0, 10);
  return (profile.certifications ?? []).filter((name) => (profile.certificate_expiry?.[name] ?? "9999") <= limit);
}
