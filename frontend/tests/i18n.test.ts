import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import ts from "typescript";
import { describe, expect, it } from "vitest";

import { countOf, formatCount, formatDate, formatMoney, leftText } from "@/lib/format";
import { IT } from "@/lib/i18n/it";
import { LABEL_NOTES } from "@/lib/i18n/it-labels";
import { browserLang, TRANSLATORS } from "@/lib/i18n/translate";
import { reasons } from "@/lib/reasons";

const { en, it: italian } = TRANSLATORS;
const ROOT = join(import.meta.dirname, "..");
const API = join(ROOT, "../backend/tender_ai");

const files = (folder: string, ending: RegExp): string[] =>
  readdirSync(folder, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory()
      ? files(join(folder, entry.name), ending)
      : ending.test(entry.name)
        ? [join(folder, entry.name)]
        : [],
  );

/** Every text that a call can start with: "a", or both sides of `x ? "a" : "b"`. */
function texts(node: ts.Expression): string[] {
  if (ts.isStringLiteralLike(node)) return [node.text];
  if (ts.isParenthesizedExpression(node)) return texts(node.expression);
  if (ts.isConditionalExpression(node)) return [...texts(node.whenTrue), ...texts(node.whenFalse)];
  return [];
}

/** The texts given to the translator, and the ones that stand outside it. */
function scan(file: string) {
  const translated: string[] = [];
  const loose: string[] = [];
  const kind = file.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS;
  function visit(node: ts.Node): void {
    if (ts.isImportDeclaration(node) || ts.isTypeNode(node)) return;
    if (ts.isCallExpression(node)) {
      const name = node.expression.getText();
      const [first, second, third] = node.arguments;
      if (/^(t|pageTitle|pageT\(\)|\(await getT\(\)\))$/.test(name) && first) translated.push(...texts(first));
      else if (name === "rich" && second) translated.push(...texts(second));
      else if (name === "countOf" && third) {
        translated.push(...texts(third).flatMap((word) => [`{0} ${word}`, `{0} ${word}s`]));
      } else return ts.forEachChild(node, visit);
      return node.arguments.filter((item) => !texts(item).length).forEach(visit);
    }
    if (ts.isJsxText(node) && /[A-Za-z]{2}/.test(node.text)) loose.push(node.text.trim());
    if (ts.isStringLiteralLike(node) && /^[A-Z€].*[a-z]{2}/.test(node.text)) loose.push(node.text);
    ts.forEachChild(node, visit);
  }
  visit(ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true, kind));
  return { translated, loose };
}

const pages = ["app", "components", "lib"]
  .flatMap((folder) => files(join(ROOT, folder), /\.tsx?$/))
  .filter((file) => !file.includes("i18n"))
  .map((file) => ({ file, ...scan(file) }));

// Names for the browser and other programs, and the names of Italian regions.
const NOT_TEXT = /^(Content-|X-|Cache-Control|Escape|Enter|Europe\/Rome|PRODID|Untitled notice$)/;

describe("the Italian version", () => {
  it("has every text of the pages", () => {
    const used = [...new Set(pages.flatMap(({ translated }) => translated))].filter(Boolean);
    expect(used.length).toBeGreaterThan(500);
    expect(used.filter((text) => !Object.hasOwn(IT, text))).toEqual([]);
  });

  it("has no text that was left out of the translation", () => {
    const loose = pages
      .filter(({ file }) => !file.endsWith("titles.ts"))
      .flatMap((page) => page.loose)
      .filter((text) => !NOT_TEXT.test(text) && !Object.hasOwn(IT, text));
    expect(loose).toEqual([]);
  });

  it("keeps the places for names, dates and amounts", () => {
    const places = (text: string) => [...new Set(text.match(/\{\d\}/g) ?? [])].sort();
    const wrong = Object.entries(IT).filter(([text, other]) => `${places(text)}` !== `${places(other)}`);
    expect(wrong).toEqual([]);
    expect(Object.values(IT).filter((text) => !text.trim())).toEqual([]);
  });

  it("has the messages of the Python server", () => {
    const messages = [join(API, "api"), join(API, "services")]
      .flatMap((folder) => files(folder, /\.py$/))
      .filter((file) => !file.endsWith("backup.py") && !file.endsWith("coverage.py"))
      .flatMap((file) => [
        ...readFileSync(file, "utf8").matchAll(/(?:detail=|raise (?:Value|Lookup)Error\()(f?)"((?:[^"\\]|\\.)+)"/g),
      ])
      .map(([, formatted, text]) => (formatted ? text!.replace(/\{[^}]+\}/g, "7") : text!))
      .filter((text) => /[a-z] /.test(text) && !text.startsWith("Send this request as"));
    expect(messages.length).toBeGreaterThan(30);
    expect(messages.filter((text) => italian(text) === text)).toEqual([]);
  });

  it("has the reasons of the company checks and the errors in company data", () => {
    const read = (file: string) => readFileSync(join(API, "matching", file), "utf8");
    const checks = read("requirement_checks.py");
    const reasons = [...checks.slice(0, checks.indexOf("CLASSES =")).matchAll(/^(?:NOTICE = | {4}"\w+": )"([^"]+)"/gm)];
    const errors = [...read("records.py").matchAll(/ValueError\(f?"([^"]+)"/g)];
    const found = [...reasons, ...errors].map(([, text]) => text!.replace("{MAX_TEXT}", "300"));
    expect(found.length).toBeGreaterThan(35);
    expect(found.filter((text) => !Object.hasOwn(IT, text))).toEqual([]);
  });

  it("has the lines of the bid check", () => {
    const code = readFileSync(join(API, "services/readiness.py"), "utf8");
    const reasons = [...code.slice(0, code.indexOf("STEPS =")).matchAll(/^ {4}"\w+": "(.+)",$/gm)].map(
      (found) => found[1]!,
    );
    const list = readFileSync(join(API, "extraction/checklist.py"), "utf8");
    const documents = [...list.slice(0, list.indexOf("DOCS = {label")).matchAll(/^ {4}"([^"]+)": r"/gm)];
    const found = [...reasons, ...documents.map(([, name]) => name!)];
    expect(found.length).toBeGreaterThan(40);
    expect(found.filter((text) => !Object.hasOwn(IT, text))).toEqual([]);
  });

  it("has the notes of the label files", () => {
    const cases = files(join(API, "../benchmarks/labels"), /\.json$/).flatMap(
      (file) => JSON.parse(readFileSync(file, "utf8")) as { unclear?: Record<string, string>; notes?: string }[],
    );
    const notes = cases.flatMap(({ unclear, notes: text }) => [
      ...Object.values(unclear ?? {}),
      ...(text ? [text] : []),
    ]);
    expect(notes.length).toBeGreaterThan(20);
    expect(notes.filter((text) => !LABEL_NOTES[text])).toEqual([]);
  });

  it("has the kinds of work, steps and tasks of the server", () => {
    const catalogue = JSON.parse(readFileSync(join(API, "api/catalogue.json"), "utf8"));
    const update = readFileSync(join(API, "services/daily_update.py"), "utf8");
    const tasks = readFileSync(join(API, "services/tasks.py"), "utf8");
    const names = [
      ...catalogue.services.map((item: { name: string }) => item.name),
      ...catalogue.certificates.map((item: { about: string }) => item.about),
      ...[...update.matchAll(/\bstep\(\s*"([^"]+)"/g)].map((found) => found[1]),
      ...[...tasks.matchAll(/"step:\w+", "([^"]+)"/g)].map((found) => found[1]),
    ];
    expect(names.length).toBeGreaterThan(50);
    expect(names.filter((name) => italian(name) === name)).toEqual([]);
  });
});

describe("texts of the server with something inside", () => {
  it.each([
    ["€1,234.50, best 3 of the last 5 years", "1.234,50 €, migliori 3 degli ultimi 5 anni"],
    [
      "€1,000.00 to €2,500.00, depending on the lot, average per year",
      "da 1.000 € a 2.500 €, a seconda del lotto, media annua",
    ],
    [
      "1.5 times the value stated in the clause, last 3 years",
      "1,5 volte il valore indicato nella clausola, ultimi 3 anni",
    ],
    ["0.5‰ per day", "0,5‰ per ogni giorno"],
    ["70 points for quality, 30 for price", "70 punti per la qualità, 30 per il prezzo"],
    ["42 points", "42 punti"],
    ["€250 per 15 minutes", "250 € ogni 15 minuti"],
    ["Penalty: 1‰ per day (see art. 12)", "Penale: 1‰ per ogni giorno (see art. 12)"],
    ["ISO 9001: Required to bid", "ISO 9001: Richiesta per partecipare"],
    ["Get the certificate ISO 14001", "Ottenere la certificazione ISO 14001"],
    [
      "Checking deadlines did not finish. The next update tries again.",
      "Controllo delle scadenze: non completato. Il prossimo aggiornamento riprova.",
    ],
    ["offerta.pdf: this kind of file is not supported.", "offerta.pdf: questo tipo di file non è supportato."],
  ])("%s", (text, expected) => {
    expect(italian(text)).toBe(expected);
  });

  it("translates a list of rules and leaves the names of files and certificates", () => {
    const text =
      "Check these rules: Similar past contracts (€500,000.00, last 3 years); Business register (Camera di Commercio). " +
      "Required but not in the profile: ISO 9001.";
    expect(italian(text)).toBe(
      "Verifica queste regole: Servizi o forniture analoghi (500.000 €, ultimi 3 anni); " +
        "Registro delle imprese (Camera di Commercio). Richieste ma non presenti nella tua azienda: ISO 9001.",
    );
  });

  it("leaves everything else as it is", () => {
    for (const text of [
      "Chiamare Marco, poi Anna",
      "Servizio di pulizia: lotto 2",
      "Disciplinare.pdf",
      "2027-01-11 12:00",
      "",
    ]) {
      expect(italian(text)).toBe(text);
      expect(en(text)).toBe(text);
    }
  });
});

describe("dates, amounts and counts", () => {
  it("are written the Italian way", () => {
    expect(formatDate(italian, "2027-01-11 12:00")).toBe("11 gen 2027, 12:00");
    expect(formatMoney(italian, 1234567.5, "EUR", 2).replace(/\s/g, " ")).toBe("1.234.567,50 €");
    expect(formatCount(italian, 1612)).toBe("1.612");
    expect(countOf(italian, 1, "new tender")).toBe("1 nuova gara");
    expect(countOf(italian, 1200, "new tender")).toBe("1.200 nuove gare");
    expect(leftText(italian, 1)).toBe("1 giorno rimasto");
  });

  it("stay the same in English", () => {
    expect(formatDate(en, "2027-01-11 12:00")).toBe("11 Jan 2027, 12:00");
    expect(formatMoney(en, 1234, "EUR")).toBe("€1,234");
  });
});

describe("the reasons of a match", () => {
  it("say in Italian where the work is and what was found", () => {
    const signal = (name: string, status: "pass" | "fail", detail: string, evidence: string[] = []) => ({
      name,
      status,
      detail,
      evidence,
    });
    const found = reasons(italian, {
      signals: [
        signal("services", "pass", "", ["Cleaning — pulizia"]),
        signal("region", "fail", "Notice place (Lazio, ITI4) is outside profile regions (Lombardia)."),
      ],
      documents: 0,
    } as unknown as Parameters<typeof reasons>[1]);
    expect(found.map(({ text }) => text).slice(0, 2)).toEqual([
      "La tua attività: Pulizie (pulizia)",
      "Luogo di esecuzione: Lazio, fuori dalle tue regioni (Lombardia)",
    ]);
  });
});

describe("the first language", () => {
  it("is the one of the browser when the app has it", () => {
    expect(browserLang("it-IT,it;q=0.9,en;q=0.8")).toBe("it");
    expect(browserLang("de-DE,de;q=0.9,it;q=0.5")).toBe("it");
    expect(browserLang("ur-PK,en;q=0.8")).toBe("en");
    expect(browserLang(null)).toBe("en");
  });
});
