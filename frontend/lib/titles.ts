import { countOf } from "./format";
import type { T } from "./i18n/translate";

// TED titles read "Italia – category – TITLE IN CAPITALS". These helpers make them readable.

const KEEP = new Set(
  (
    "ACN AIFA ANAC AO AOU APSS AQ ARO ASL ASM ASP ASST ATI ATO ATS AUSL BIM CAM CCNL CER CIG CONI CPV CSA CSE CSP CUC CUP DEC DGUE " +
    "DNSH DPI ECG EER EPC FESR FSE GNL GPL ICT INAIL INPS IRCCS IT IVA LED MEPA MEPS NATO NZEB PA PFTE PNC PNRR RAEE RCA RCO RCT " +
    "RMN RSA RSU RUP SAAS SAD SAI SDA SDAPA SOA SRR SUA TAC TNT TPL TUA UE UO UPS USA USL"
  ).split(" "),
);
const SMALL = new Set(
  "a ad al alla alle allo ai agli c con d da dal dalla dei degli del della delle dello di e ed gli i il in l la le lo nel nella o per presso su sul sulla un una".split(
    " ",
  ),
);
// Provincial capitals and regions, the places named most often in titles.
const PLACES = new Set(
  (
    "abruzzo agrigento alessandria ancona aosta arezzo asti avellino bari barletta basilicata belluno benevento bergamo biella " +
    "bologna bolzano brescia brindisi cagliari calabria caltanissetta campania campobasso caserta catania catanzaro chieti como " +
    "cosenza cremona crotone cuneo enna fermo ferrara firenze foggia forlì frosinone genova gorizia grosseto imperia isernia " +
    "italia lazio lecce lecco liguria livorno lodi lombardia lucca macerata mantova matera messina milano modena molise monza " +
    "napoli novara nuoro oristano padova palermo parma pavia perugia pesaro pescara piacenza piemonte pisa pistoia pordenone " +
    "potenza prato puglia ragusa ravenna rieti rimini roma rovigo salento salerno sardegna sassari savona sicilia siena siracusa " +
    "sondrio taranto teramo terni torino toscana trapani trento treviso trieste udine umbria urbino varese veneto venezia " +
    "verbania vercelli verona vicenza viterbo"
  ).split(" "),
);
// Legal shorthand without vowels that is normally written small: d.lgs., ss.mm.ii.
const LEGAL = new Set(["LGS", "SS", "MM", "SMI"]);
const WORD = /(?:\p{L}\.){2,}\p{L}?|\p{L}+/gu;
const ROMAN = /^(?=[IVX]{2,}$)X{0,3}(?:IX|IV|V?I{0,3})$/;
const PLACE = /\b(?:(?:comun[ei]|citt[àa]|provincia|municipio)\s+(?:di|del|della)|localit[àa]|frazione)\s+$/i;

const lower = (text: string) => text.toLocaleLowerCase("it");
const capital = (text: string) => text.charAt(0).toLocaleUpperCase("it") + lower(text.slice(1));

function shouts(text: string): boolean {
  const letters = text.match(/\p{L}/gu) ?? [];
  return letters.length > 8 && letters.filter((letter) => letter !== lower(letter)).length > letters.length * 0.6;
}

/** Abbreviations stay in capitals: known ones, dotted ones, Roman numerals and words without a vowel. */
function isShortForm(word: string): boolean {
  return (
    KEEP.has(word) ||
    /\.\p{L}/u.test(word) ||
    ROMAN.test(word) ||
    (word.length > 2 && !LEGAL.has(word) && !/[AEIOUYÀ-Ü]/.test(word))
  );
}

/** "Comune di PRIOLO GARGALLO" inside a normal sentence. */
function tidyPlaces(text: string): string {
  return text.replace(
    /\b((?:[Cc]omun[ei]|[Cc]itt[àa]|[Pp]rovincia) (?:di|del|della) )(\p{Lu}{3,}(?:[ '’]\p{Lu}{3,})*)(?!\p{L})/gu,
    (_whole, start: string, names: string) => start + names.replace(/\p{L}+/gu, capital),
  );
}

/** Write a title in capitals as a normal sentence. Names of the buyer and of places keep a capital letter. */
export function tidyTitle(text: string, buyer = ""): string {
  if (!shouts(text)) return tidyPlaces(text);
  const names = new Set(
    (lower(buyer).match(/\p{L}{4,}/gu) ?? []).filter(
      (word) =>
        !/^(?:comun|provinc|region|azienda|unione|servizi|centrale|ente|area|settore|ufficio|citt|acqu|ambient|societ|gestion|ospedal|universit|pubblic|sanitari|lavori|contratti|gare)/.test(
          word,
        ),
    ),
  );
  return text.replace(WORD, (word, at: number) => {
    const before = text.slice(0, at);
    // Codes such as M2C3 mix letters and digits.
    const code = /\d$/.test(before) || /\d/.test(text.charAt(at + word.length));
    if (code || isShortForm(word)) return word;
    if (!/[\p{L}\d]/u.test(before) || /[\p{L}\d]{3,}[.!?]\s+["“«]?$/u.test(before)) return capital(word);
    const small = lower(word);
    const isName = names.has(small) || PLACES.has(small) || (!SMALL.has(small) && PLACE.test(before));
    return isName ? capital(word) : small;
  });
}

/** Write a buyer's name in capitals as "Comune di Lucca". */
export function tidyName(text: string): string {
  if (!shouts(text)) return tidyPlaces(text);
  return text.replace(WORD, (word, at: number) => {
    if (isShortForm(word)) return word;
    return at > 0 && SMALL.has(lower(word)) ? lower(word) : capital(word);
  });
}

/** Split a TED title into its official category and the buyer's own title. */
export function splitTitle(title: string | null, buyer: string | null): { category: string; name: string } {
  const match = /^[^–]{2,30} – (.+?) – (.+)$/.exec(title ?? "");
  const [category, name] = match ? [match[1] ?? "", match[2] ?? ""] : ["", title ?? ""];
  return { category, name: tidyTitle(name.trim(), buyer ?? "") || "Untitled notice" };
}

/** The Italian regions by their NUTS code, the EU's code for places. */
export const REGIONS: Record<string, string> = {
  ITC1: "Piemonte",
  ITC2: "Valle d'Aosta",
  ITC3: "Liguria",
  ITC4: "Lombardia",
  ITF1: "Abruzzo",
  ITF2: "Molise",
  ITF3: "Campania",
  ITF4: "Puglia",
  ITF5: "Basilicata",
  ITF6: "Calabria",
  ITG1: "Sicilia",
  ITG2: "Sardegna",
  ITH1: "Alto Adige",
  ITH2: "Trentino",
  ITH3: "Veneto",
  ITH4: "Friuli-Venezia Giulia",
  ITH5: "Emilia-Romagna",
  ITI1: "Toscana",
  ITI2: "Umbria",
  ITI3: "Marche",
  ITI4: "Lazio",
};

/** Name the regions in a list of place codes, or return "" when none is given. */
export function regionNames(t: T, codes: string[]): string {
  const names = [...new Set(codes.flatMap((code) => REGIONS[code.slice(0, 4).toUpperCase()] ?? []))];
  return names.length > 2 ? countOf(t, names.length, "region") : names.join(", ");
}
