"use client";

import { Search } from "lucide-react";
import Form from "next/form";

export interface FilterValues {
  q: string;
  closed: boolean;
  docs: boolean;
  days: number;
  sort: string;
  source: string;
  cards: boolean;
}

export function Filters({ q, closed, docs, days, sort, source, cards }: FilterValues) {
  const submit = (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    event.currentTarget.form?.requestSubmit();
  return (
    <Form action="/" className="search-bar panel" role="search" scroll={false}>
      <label className="sr-only" htmlFor="q">
        Search tenders
      </label>
      {cards && <input type="hidden" name="view" value="cards" />}
      <input
        id="q"
        name="q"
        type="search"
        defaultValue={q}
        maxLength={200}
        placeholder="Search title, buyer, CIG, CPV or place"
      />
      <button type="submit" className="button primary">
        <Search aria-hidden="true" />
        Search
      </button>
      <div className="filters">
        <label className="checkbox">
          <input type="checkbox" name="docs" value="1" defaultChecked={docs} onChange={submit} />
          <span>With buyer documents</span>
        </label>
        <label className="checkbox">
          <input type="checkbox" name="days" value={days || 7} defaultChecked={days > 0} onChange={submit} />
          <span>{days === 1 ? "Added today" : `Added in the last ${days || 7} days`}</span>
        </label>
        <label className="checkbox">
          <input type="checkbox" name="closed" value="1" defaultChecked={closed} onChange={submit} />
          <span>Include closed</span>
        </label>
        <label className="pick-field first">
          <span>From</span>
          <select name="source" defaultValue={source} onChange={submit}>
            <option value="">TED and ANAC</option>
            <option value="ted">Only TED</option>
            <option value="anac">Only ANAC</option>
          </select>
        </label>
        <label className="pick-field">
          <span>Sort by</span>
          <select name="sort" defaultValue={sort} onChange={submit}>
            <option value="deadline">Closest deadline</option>
            <option value="value">Highest value</option>
            <option value="published">Newest</option>
          </select>
        </label>
      </div>
    </Form>
  );
}
