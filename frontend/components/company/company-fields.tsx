"use client";

import { type CompanyForm, parseAmount, showAmount, turnoverYears } from "@/lib/company";
import type { Catalogue } from "@/lib/types";

interface Props {
  form: CompanyForm;
  catalogue: Catalogue;
  today: string;
  onChange: (form: CompanyForm) => void;
}

export function CompanyFields({ form, catalogue, today, onChange }: Props) {
  const set = (change: Partial<CompanyForm>) => onChange({ ...form, ...change });
  const setYear = (year: string, text: string) => set({ turnover: { ...form.turnover, [year]: text } });
  const years = turnoverYears(today, form);
  const entered = Object.values(form.turnover).filter((text) => text.trim()).length;

  return (
    <>
      <div className="form-row">
        <label className="field-label" htmlFor="company-name">
          Company name
        </label>
        <input
          id="company-name"
          type="text"
          maxLength={120}
          autoComplete="organization"
          value={form.name}
          onChange={(event) => set({ name: event.target.value })}
        />
      </div>

      <Picks
        legend="What work do you do?"
        options={catalogue.services}
        chosen={form.services}
        onChange={(services) => set({ services })}
      />

      <div className="form-row">
        <label className="field-label" htmlFor="company-words">
          Other words to look for in titles
        </label>
        <input
          id="company-words"
          type="text"
          autoComplete="off"
          placeholder="e.g. serramenti, ascensori"
          aria-describedby="company-words-hint"
          value={form.words}
          onChange={(event) => set({ words: event.target.value })}
        />
        <p id="company-words-hint" className="hint">
          Use Italian words, separated by commas.
        </p>
      </div>

      <Fold title="Regions" value={describe(form.regions, "All of Italy")}>
        <p className="hint">Tick none to search all of Italy.</p>
        <Picks
          legend="Regions"
          hideLegend
          options={catalogue.regions.map((name) => ({ name }))}
          chosen={form.regions}
          onChange={(regions) => set({ regions })}
        />
      </Fold>

      <Fold
        title="Yearly turnover"
        value={entered ? `${entered} ${entered === 1 ? "year" : "years"} entered` : "Not entered"}
      >
        <p className="hint">Euros without VAT. Some buyers add up your best three of the last five years.</p>
        {years.map((year) => (
          <div key={year} className="amount-row">
            <label htmlFor={`turnover-${year}`}>{year}</label>
            <input
              id={`turnover-${year}`}
              type="text"
              inputMode="decimal"
              autoComplete="off"
              placeholder="€"
              value={form.turnover[year] ?? ""}
              onChange={(event) => setYear(year, event.target.value)}
              onBlur={(event) => {
                const amount = parseAmount(event.target.value);
                if (amount !== null) setYear(year, showAmount(amount));
              }}
            />
          </div>
        ))}
      </Fold>

      <Fold title="Certificates" value={describe(form.certificates, "None entered")}>
        <Picks
          legend="Certificates"
          hideLegend
          options={catalogue.certificates}
          chosen={form.certificates}
          onChange={(certificates) => set({ certificates })}
        />
      </Fold>

      <Fold title="Extra CPV codes" value={form.cpv.trim() || "None"}>
        <label className="sr-only" htmlFor="company-cpv">
          Extra CPV codes
        </label>
        <input
          id="company-cpv"
          type="text"
          autoComplete="off"
          placeholder="e.g. 4542, 50750000"
          value={form.cpv}
          onChange={(event) => set({ cpv: event.target.value })}
        />
        <p className="hint">The EU&apos;s codes for kinds of work. The work you ticked already adds its own.</p>
      </Fold>
    </>
  );
}

function describe(values: string[], none: string): string {
  if (!values.length) return none;
  return values.length > 2 ? `${values.length} chosen` : values.join(", ");
}

function Fold({ title, value, children }: { title: string; value: string; children: React.ReactNode }) {
  return (
    <details className="form-section">
      <summary>
        {title} <span className="section-value">{value}</span>
      </summary>
      <div className="fold-body">{children}</div>
    </details>
  );
}

interface PicksProps {
  legend: string;
  hideLegend?: boolean;
  options: { name: string; about?: string }[];
  chosen: string[];
  onChange: (chosen: string[]) => void;
}

function Picks({ legend, hideLegend, options, chosen, onChange }: PicksProps) {
  // A loaded file can hold values that are not in our list; show them too.
  const extra = chosen.filter((name) => !options.some((option) => option.name === name)).map((name) => ({ name }));
  const all: PicksProps["options"] = [...options, ...extra];
  return (
    <fieldset>
      <legend className={hideLegend ? "sr-only" : "field-label"}>{legend}</legend>
      <div className="picks">
        {all.map(({ name, about }) => (
          <label key={name} className="pick">
            <input
              type="checkbox"
              value={name}
              checked={chosen.includes(name)}
              onChange={(event) =>
                onChange(event.target.checked ? [...chosen, name] : chosen.filter((other) => other !== name))
              }
            />
            <span>
              {name}
              {about && <small> {about}</small>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
