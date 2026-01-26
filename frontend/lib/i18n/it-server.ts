/** "€1,234.50" as Italians write it: "1.234,50 €". */
const euros = (text: string) =>
  text.replace(/€(\d[\d,]*)(\.\d+)?/g, (_whole, whole: string, cents: string | undefined) => {
    const end = !cents || /^\.0+$/.test(cents) ? "" : cents.replace(".", ",");
    return `${whole.replaceAll(",", ".")}${end} €`;
  });

const number = (text: string) => text.replace(".", ",");
const TIMES: Record<string, string> = { day: "giorno", hour: "ora", breach: "violazione" };

type Look = (text: string) => string;
type Rule = [RegExp, (look: Look, ...found: string[]) => string];

/** One part of what a rule asks for, such as "last 3 years". */
const PARTS: Rule[] = [
  [/^€[\d,.]+$/, (_look, amount) => euros(amount!)],
  [/^(€[\d,.]+) to (€[\d,.]+)$/, (_look, _whole, low, high) => `da ${euros(low!)} a ${euros(high!)}`],
  [/^depending on the lot$/, () => "a seconda del lotto"],
  [/^last (\d+) years$/, (_look, _whole, years) => `ultimi ${years} anni`],
  [/^best (\d+) of the last (\d+) years$/, (_look, _whole, best, of) => `migliori ${best} degli ultimi ${of} anni`],
  [/^at least (\d+) contract\(s\)$/, (_look, _whole, count) => `almeno ${count} contratti`],
  [
    /^([\d.]+)% of the value stated in the clause$/,
    (_look, _w, share) => `${number(share!)}% del valore indicato nella clausola`,
  ],
  [
    /^([\d.]+) times the value stated in the clause$/,
    (_look, _w, times) => `${number(times!)} volte il valore indicato nella clausola`,
  ],
];

/** Whole texts that hold a name, an amount or a list. */
const RULES: Rule[] = [
  [/^(\S+) per (day|hour|breach)$/, (_look, _w, value, unit) => `${penalty(value!)} per ogni ${TIMES[unit!]}`],
  [/^(\S+) per (\d+) minutes$/, (_look, _w, value, minutes) => `${penalty(value!)} ogni ${minutes} minuti`],
  [
    /^(\S+) in total\. Read the text: many buyers can end the contract at this level\.$/,
    (_look, _w, value) =>
      `${number(value!)} in totale. Leggi il testo: molti enti possono risolvere il contratto a questo livello.`,
  ],
  [/^Check the registration: (.+)$/, (look, _w, title) => `Verificare l'iscrizione: ${look(title!)}`],
  [/^Get the certificate (.+)$/, (look, _w, title) => `Ottenere la certificazione ${look(title!)}`],
  [/^Get the insurance: (.+)$/, (look, _w, title) => `Ottenere l'assicurazione: ${look(title!)}`],
  [/^Check the qualification (.+)$/, (look, _w, title) => `Verificare la qualificazione ${look(title!)}`],
  [/^(\d+) points$/, (_look, _w, count) => `${count} punti`],
  [
    /^(\d+) points for quality, (\d+) for price$/,
    (_look, _w, quality, price) => `${quality} punti per la qualità, ${price} per il prezzo`,
  ],
  [/^(\d+) tasks$/, (_look, _w, count) => `${count} attività`],

  [
    /^Check the turnover rule: (.+)\.$/,
    (look, _w, rules) => `Verifica la regola sul fatturato: ${each(rules!, look)}.`,
  ],
  [
    /^Check these rules: (.+?)\.((?: (?:Required but not in the profile|Declared certifications|Expired certifications): [^.]+\.)*)$/,
    (look, _w, rules, rest) =>
      `Verifica queste regole: ${each(rules!, (rule) => titled(rule, look))}.${certificates(rest!)}`,
  ],
  [
    /^(Eligibility clauses found; [^.]+\.)( Declared certifications: .+\.)$/,
    (look, _w, text, rest) => look(text!) + certificates(rest!),
  ],
  [
    /^Minimum (€[\d,.]*\d); profile best three years = (€[\d,.]*\d)\.$/,
    (_look, _w, low, own) => `Minimo ${euros(low!)}; i tuoi tre anni migliori = ${euros(own!)}.`,
  ],
  [
    /^Enough for some lots only: minimums (€[\d,.]*\d) to (€[\d,.]*\d); profile best three years = (€[\d,.]*\d)\. A joint bid may be possible\.$/,
    (_look, _w, low, high, own) =>
      `Sufficiente solo per alcuni lotti: minimi da ${euros(low!)} a ${euros(high!)}; i tuoi tre anni migliori = ${euros(own!)}. Potrebbe essere possibile partecipare in raggruppamento.`,
  ],
  [
    /^May not qualify alone: minimum (€[\d,.]*\d); profile best three years = (€[\d,.]*\d)\. A joint bid may be possible\.$/,
    (_look, _w, low, own) =>
      `Da solo potresti non avere il requisito: minimo ${euros(low!)}; i tuoi tre anni migliori = ${euros(own!)}. Potrebbe essere possibile partecipare in raggruppamento.`,
  ],
  [
    /^Conflicting turnover minimums found \((.+)\); check the cited clauses\.$/,
    (_look, _w, amounts) => `Trovati fatturati minimi diversi (${euros(amounts!)}); verifica le clausole citate.`,
  ],
  [
    /^Minimum (€[\d,.]*\d) excluding VAT found, but the profile needs five valid turnover years before publication\.$/,
    (_look, _w, low) =>
      `Trovato un minimo di ${euros(low!)} IVA esclusa, ma servono cinque anni di fatturato validi prima della pubblicazione.`,
  ],
  [
    /^Minimum (€[\d,.]*\d) excluding VAT; profile best three = (.+)\. Source: (.+)\.$/,
    (_look, _w, low, sum, source) =>
      `Minimo ${euros(low!)} IVA esclusa; i tuoi tre anni migliori = ${euros(sum!)}. Fonte: ${source}.`,
  ],
  [
    /^The notice names no region \((.+)\); check where the work is\.$/,
    (_look, _w, place) => `L'avviso non indica una regione (${place}); verifica dove si svolge il lavoro.`,
  ],
  [
    /^Could not confirm region aliases (.+) in notice place data \((.+)\)\.$/,
    (_look, _w, regions, place) =>
      `Non è stato possibile confrontare ${regions} con il luogo indicato nell'avviso (${place}).`,
  ],

  [
    /^(.+) did not finish\. The next update tries again\.$/,
    (look, _w, step) => `${look(step!)}: non completato. Il prossimo aggiornamento riprova.`,
  ],
  [
    /^(.+) could not be opened, so it was not kept\. Try saving it as a PDF\.$/,
    (_look, _w, name) => `Non è stato possibile aprire ${name}, quindi non è stato salvato. Prova a salvarlo come PDF.`,
  ],
  [/^(.+) could not be read\.$/, (_look, _w, name) => `Non è stato possibile leggere ${name}.`],
  [
    /^(.+): no text found on (\d+) of (\d+) pages\.$/,
    (_look, _w, name, empty, all) => `${name}: nessun testo trovato in ${empty} pagine su ${all}.`,
  ],
  [
    /^(.+): this kind of file is not supported\.$/,
    (_look, _w, name) => `${name}: questo tipo di file non è supportato.`,
  ],
  [/^(.+) is larger than 100 MB\.$/, (_look, _w, name) => `${name} supera i 100 MB.`],
  [/^(.+) is empty\.$/, (_look, _w, name) => `${name} è vuoto.`],
  [/^Nothing to save in (.+)\.$/, (_look, _w, name) => `Niente da salvare in ${name}.`],
  [
    /^(.+) was left out because its name does not say what it is\. Add it on its own if you need it\.$/,
    (_look, _w, name) =>
      `${name} è stato escluso perché il nome non dice di cosa si tratta. Aggiungilo da solo se ti serve.`,
  ],
  [
    /^(.+) is not a complete PDF\. The website may have sent an error page instead\.$/,
    (_look, _w, name) => `${name} non è un PDF completo. Forse il sito ha inviato una pagina di errore.`,
  ],
  [/^(.+): unsupported format$/, (_look, _w, name) => `${name}: formato non supportato`],
  [
    /^Give the search a name of 1 to (\d+) characters\.$/,
    (_look, _w, most) => `Dai alla ricerca un nome da 1 a ${most} caratteri.`,
  ],
  [/^You can save up to (\d+) searches\.$/, (_look, _w, most) => `Puoi salvare fino a ${most} ricerche.`],
  [/^You can save up to (\d+) companies\.$/, (_look, _w, most) => `Puoi salvare fino a ${most} aziende.`],
  [
    /^Describe the task in 1 to (\d+) characters\.$/,
    (_look, _w, most) => `Descrivi l'attività in 1-${most} caratteri.`,
  ],
  [
    /^A checklist can have up to (\d+) tasks\.$/,
    (_look, _w, most) => `Una lista di controllo può avere fino a ${most} attività.`,
  ],
  [
    /^Notes can have up to ([\d,]+) characters\.$/,
    (_look, _w, most) => `Le note possono avere fino a ${most!.replaceAll(",", ".")} caratteri.`,
  ],
  [
    /^A note can have up to ([\d,]+) characters\.$/,
    (_look, _w, most) => `Una nota può avere fino a ${most!.replaceAll(",", ".")} caratteri.`,
  ],
];

const penalty = (value: string) => (value.startsWith("€") ? euros(value) : number(value));

/** Translate each entry of a list that is separated by semicolons. */
const each = (list: string, look: Look) => list.split("; ").map(look).join("; ");

/** "Minimum turnover (€1,000.00, last 3 years)". The name can hold brackets of its own. */
function titled(text: string, look: Look): string {
  if (look(text) !== text) return look(text);
  const at = [...text.matchAll(/ \(/g)].map((match) => match.index);
  const cut = at.find((index) => look(text.slice(0, index)) !== text.slice(0, index)) ?? at[0];
  if (cut === undefined || !text.endsWith(")")) return text;
  return `${look(text.slice(0, cut))} (${look(text.slice(cut + 2, -1))})`;
}

const certificates = (text: string) =>
  text
    .replace("Required but not in the profile:", "Richieste ma non presenti nella tua azienda:")
    .replace("Declared certifications:", "Certificazioni dichiarate:")
    .replace("Expired certifications:", "Certificazioni scadute:");

function apply(rules: Rule[], text: string, look: Look): string | null {
  for (const [pattern, write] of rules) {
    const found = pattern.exec(text);
    if (found) return write(look, ...found);
  }
  return null;
}

/** "€1,000.00, best 3 of the last 5 years". Only when every part of it is known. */
function parts(text: string, look: Look): string | null {
  const done = text.split(", ").map((part) => {
    const known = look(part);
    return known === part ? apply(PARTS, part, look) : known;
  });
  return done.includes(null) ? null : done.join(", ");
}

/** An entry of the history: "Penalty: 1‰ per day (a note of a person)". The note stays as it is. */
function entry(text: string, look: Look): string | null {
  const [, title, rest] = /^([^:]+): (.+)$/s.exec(text) ?? [];
  if (!title || !rest || (look(title) === title && !/^(ISO|SA|UNI|SOA|OG|OS)\b/.test(title))) return null;
  if (look(rest) !== rest) return `${look(title)}: ${look(rest)}`;
  const [, value, note] = /^(.+?)( \(.+\))$/s.exec(rest) ?? [];
  return `${look(title)}: ${value ? look(value) + note : rest}`;
}

/** Translate a text of the Python server that has something inside it, or return null. */
export function fromServer(text: string, look: Look): string | null {
  if (text.length < 4 || text.length > 5000) return null;
  // Single words and dates are names or numbers. They stay as they are.
  if (!/[ €]/.test(text)) return null;
  return (
    apply(RULES, text, look) ??
    apply(PARTS, text, look) ??
    (text.includes(", ") ? parts(text, look) : null) ??
    entry(text, look)
  );
}
