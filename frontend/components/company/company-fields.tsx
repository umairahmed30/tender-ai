"use client";

import { Plus } from "lucide-react";

import { useT } from "#i18n";
import { AddCertificate, CertificateRecord, ContractRecord } from "@/components/company/records";
import { countOf } from "@/lib/format";
import { type CompanyForm, EMPTY_CONTRACT, parseAmount, showAmount, turnoverYears } from "@/lib/company";
import type { T } from "@/lib/i18n/translate";
import type { Catalogue } from "@/lib/types";

interface Props {
  form: CompanyForm;
  catalogue: Catalogue;
  today: string;
  onChange: (form: CompanyForm) => void;
}

/** All fields of a company. It keeps nothing itself: every change goes to `onChange`. */
export function CompanyFields({ form, catalogue, today, onChange }: Props) {
  const t = useT();
  const set = (change: Partial<CompanyForm>) => onChange({ ...form, ...change });
  const setYear = (year: string, text: string) => set({ turnover: { ...form.turnover, [year]: text } });
  const years = turnoverYears(today, form);
  const entered = Object.values(form.turnover).filter((text) => text.trim()).length;

  return (
    <>
      <div className="form-row">
        <label className="field-label" htmlFor="company-name">
          {t("Company name")}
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
        legend={t("What work do you do?")}
        options={catalogue.services}
        chosen={form.services}
        onChange={(services) => set({ services })}
      />

      <div className="form-row">
        <label className="field-label" htmlFor="company-words">
          {t("Other words to look for in titles")}
        </label>
        <input
          id="company-words"
          type="text"
          autoComplete="off"
          placeholder={t("e.g. serramenti, ascensori")}
          aria-describedby="company-words-hint"
          value={form.words}
          onChange={(event) => set({ words: event.target.value })}
        />
        <p id="company-words-hint" className="hint">
          {t("Use Italian words, separated by commas.")}
        </p>
      </div>

      <Fold title={t("Regions")} value={describe(t, form.regions, t("All of Italy"))}>
        <p className="hint">{t("Tick none to search all of Italy.")}</p>
        <Picks
          legend={t("Regions")}
          hideLegend
          options={catalogue.regions.map((name) => ({ name }))}
          chosen={form.regions}
          onChange={(regions) => set({ regions })}
        />
      </Fold>

      <Fold
        title={t("Yearly turnover")}
        value={entered ? t("{0} entered", countOf(t, entered, "year")) : t("Not entered")}
      >
        <p className="hint">{t("Euros without VAT. Some buyers add up your best three of the last five years.")}</p>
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
                if (amount !== null) setYear(year, showAmount(t, amount));
              }}
            />
          </div>
        ))}
      </Fold>

      <Fold title={t("Certificates")} value={describe(t, form.certificates, t("None entered"))}>
        <Picks
          legend={t("Certificates")}
          hideLegend
          options={catalogue.certificates}
          chosen={form.certificates}
          onChange={(certificates) => set({ certificates })}
        />
        <AddCertificate
          onAdd={(name) => !form.certificates.includes(name) && set({ certificates: [...form.certificates, name] })}
        />
        {form.certificates.length > 0 && (
          <p className="hint">
            {t("A certificate is only compared with a tender when its last day and the work it covers are filled in.")}
          </p>
        )}
        {form.certificates.map((name) => (
          <CertificateRecord
            key={name}
            name={name}
            until={form.certificateDates[name] ?? ""}
            details={form.certificateDetails[name]}
            onUntil={(day) => set({ certificateDates: { ...form.certificateDates, [name]: day } })}
            onChange={(details) => set({ certificateDetails: { ...form.certificateDetails, [name]: details } })}
            onRemove={() => set({ certificates: form.certificates.filter((other) => other !== name) })}
          />
        ))}
      </Fold>

      <Fold
        title={t("Past contracts")}
        value={form.contracts.length ? t("{0} entered", form.contracts.length) : t("None entered")}
      >
        <p className="hint">{t("Buyers often ask for similar work in the last years. Euros without VAT.")}</p>
        {form.contracts.map((row, index) => (
          <ContractRecord
            key={index}
            catalogue={catalogue}
            row={row}
            number={index + 1}
            onChange={(next) => set({ contracts: form.contracts.map((old, at) => (at === index ? next : old)) })}
            onRemove={() => set({ contracts: form.contracts.filter((_, at) => at !== index) })}
          />
        ))}
        <button
          type="button"
          className="button"
          onClick={() => set({ contracts: [...form.contracts, EMPTY_CONTRACT] })}
        >
          <Plus aria-hidden="true" />
          {t("Add a contract")}
        </button>
      </Fold>

      <Fold title={t("Extra CPV codes")} value={form.cpv.trim() || t("None")}>
        <label className="sr-only" htmlFor="company-cpv">
          {t("Extra CPV codes")}
        </label>
        <input
          id="company-cpv"
          type="text"
          autoComplete="off"
          placeholder={t("e.g. {0}", "4542, 50750000")}
          value={form.cpv}
          onChange={(event) => set({ cpv: event.target.value })}
        />
        <p className="hint">{t("The EU's codes for kinds of work. The work you ticked already adds its own.")}</p>
      </Fold>
    </>
  );
}

function describe(t: T, values: string[], none: string): string {
  if (!values.length) return none;
  return values.length > 2 ? t("{0} chosen", values.length) : values.join(", ");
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
  const t = useT();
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
              {t(name)}
              {about && <small> {t(about)}</small>}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
