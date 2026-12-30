"use client";

import { LoaderCircle, Search, SlidersHorizontal } from "lucide-react";
import Form from "next/form";
import { useState } from "react";
import { useFormStatus } from "react-dom";
import Link from "next/link";

import { useT } from "#i18n";
import type { Filters } from "@/lib/filters";
import { formatDate } from "@/lib/format";
import { CLOSES, KINDS, VALUES } from "@/lib/ranges";
import { REGIONS } from "@/lib/titles";

interface Props {
  filters: Filters;
  companies: { id: number; name: string }[];
  /** How many filters are on. */
  active: number;
}

const REGION_LIST = Object.entries(REGIONS).sort(([, a], [, b]) => a.localeCompare(b, "it"));

const submit = (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
  event.currentTarget.form?.requestSubmit();

function Pick({
  label,
  name,
  value,
  options,
}: {
  label: string;
  name: string;
  value: string;
  options: [string, string][];
}) {
  return (
    <label className="pick-field" data-name={name}>
      <span>{label}</span>
      <select name={name} defaultValue={value} onChange={submit}>
        {options.map(([key, text]) => (
          <option key={key} value={key}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Turns while the new list is on its way. */
function SearchButton() {
  const t = useT();
  const { pending } = useFormStatus();
  return (
    <button type="submit" className="button primary" data-pending={pending}>
      {pending ? <LoaderCircle aria-hidden="true" data-spin="true" /> : <Search aria-hidden="true" />}
      {t("Search")}
    </button>
  );
}

/** The filters of the tender list. Sending the form only changes the address. */
export function FilterForm({ filters: now, companies, active }: Props) {
  const t = useT();
  // On a phone only the search, the region and the order show at first.
  const [open, setOpen] = useState(active > 0);
  return (
    <Form action="/tenders" className="search-bar panel" data-open={open} role="search" scroll={false}>
      <label className="sr-only" htmlFor="q">
        {t("Search tenders")}
      </label>
      {now.cards && <input type="hidden" name="view" value="cards" />}
      <input
        id="q"
        name="q"
        type="search"
        defaultValue={now.q}
        maxLength={200}
        placeholder={t("Search title, buyer, CIG, CPV or place")}
      />
      <SearchButton />
      <button type="button" className="button more-filters" aria-expanded={open} onClick={() => setOpen(!open)}>
        <SlidersHorizontal aria-hidden="true" />
        {open ? t("Fewer filters") : t("More filters")}
        {active > 0 && t(" ({0} on)", active)}
      </button>
      <div className="filter-picks">
        <Pick
          label={t("Region")}
          name="region"
          value={now.region}
          options={[["", t("All of Italy")], ...REGION_LIST, ["none", t("Not stated")]]}
        />
        <Pick
          label={t("Value")}
          name="value"
          value={now.value}
          options={[
            ["", t("Any value")],
            ...Object.entries(VALUES).map(([key, { name }]): [string, string] => [key, t(name)]),
          ]}
        />
        <Pick
          label={t("Kind")}
          name="kind"
          value={now.kind}
          options={[
            ["", t("All kinds")],
            ...Object.entries(KINDS).map(([key, name]): [string, string] => [key, t(name)]),
          ]}
        />
        <Pick
          label={t("Closes")}
          name="closes"
          value={now.closes}
          options={[
            ["", t("Any time")],
            ...Object.entries(CLOSES).map(([key, name]): [string, string] => [key, t(name)]),
            ...(now.closes && !CLOSES[now.closes] ? [[now.closes, formatDate(t, now.closes)] as [string, string]] : []),
          ]}
        />
        <Pick
          label={t("From")}
          name="source"
          value={now.source}
          options={[
            ["", t("TED and ANAC")],
            ["ted", t("Only TED")],
            ["anac", t("Only ANAC")],
          ]}
        />
        {companies.length > 1 && (
          <Pick
            label={t("Fit for")}
            name="company"
            value={String(now.company ?? "")}
            options={companies.map(({ id, name }, index): [string, string] => [index ? String(id) : "", name])}
          />
        )}
        <Pick
          label={t("Sort by")}
          name="sort"
          value={now.sort}
          options={[
            ["deadline", t("Closest deadline")],
            ...(companies.length ? [["fit", t("Best fit")] as [string, string]] : []),
            ["value", t("Highest value")],
            ["published", t("Newest")],
          ]}
        />
      </div>
      <div className="filters">
        {companies.length > 0 && (
          <label className="checkbox">
            <input type="checkbox" name="fits" value="1" defaultChecked={now.fits} onChange={submit} />
            <span>{t("Fits my company")}</span>
          </label>
        )}
        <label className="checkbox">
          <input type="checkbox" name="docs" value="1" defaultChecked={now.docs} onChange={submit} />
          <span>{t("With buyer documents")}</span>
        </label>
        <label className="checkbox">
          <input type="checkbox" name="days" value={now.days || 7} defaultChecked={now.days > 0} onChange={submit} />
          <span>{now.days === 1 ? t("Added today") : t("Added in the last {0} days", now.days || 7)}</span>
        </label>
        <label className="checkbox">
          <input type="checkbox" name="closed" value="1" defaultChecked={now.closed} onChange={submit} />
          <span>{t("Include closed")}</span>
        </label>
        <label className="checkbox">
          <input type="checkbox" name="hidden" value="1" defaultChecked={now.hidden} onChange={submit} />
          <span>{t("Only hidden ones")}</span>
        </label>
        {!companies.length && (
          <Link href="/company" className="filter-links">
            {t("Save your company to see which tenders fit")}
          </Link>
        )}
      </div>
    </Form>
  );
}
