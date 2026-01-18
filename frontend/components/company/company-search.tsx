"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, useTransition } from "react";

import { CompanyFields } from "@/components/company/company-fields";
import { MatchResults } from "@/components/company/match-results";
import { Problem } from "@/components/ui/problem";
import { EMPTY_FORM, fromProfile, toProfile } from "@/lib/company";
import { updateCompany, useCompany } from "@/lib/company-store";
import { call, post } from "@/lib/post";
import type { Catalogue, Company, Decision, MatchResponse } from "@/lib/types";

const DECISIONS: Decision[] = ["shortlist", "review", "outside_region", "ineligible", "expired"];

interface Props {
  catalogue: Catalogue;
  companies: Company[];
  today: string;
}

export function CompanySearch({ catalogue, companies, today }: Props) {
  const router = useRouter();
  const { form, savedId, found } = useCompany();
  const saved = companies.find((company) => company.id === savedId);
  const [saving, startSaving] = useTransition();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const results = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);

  async function search(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    try {
      const profile = toProfile(form, catalogue);
      setBusy(true);
      const data = await post<MatchResponse>("/api/match", { profile, decisions: DECISIONS, limit: 0 });
      const decision = data.summary.shortlist || !data.summary.review ? "shortlist" : "review";
      updateCompany({ found: { data, decision, count: 20 } });
      // Results can be below the form on a phone, or above the screen after a long list.
      const top = results.current?.getBoundingClientRect().top ?? 0;
      if (top < 0 || top > window.innerHeight * 0.6) results.current?.scrollIntoView({ block: "start" });
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function choose(id: number | null) {
    setError("");
    const company = companies.find((item) => item.id === id);
    updateCompany({
      form: company ? fromProfile(company.profile, catalogue) : EMPTY_FORM,
      savedId: company?.id ?? null,
      found: null,
    });
  }

  function saveCompany() {
    setError("");
    startSaving(async () => {
      try {
        const company = await call<Company>(saved ? `/api/companies/${saved.id}` : "/api/companies", {
          method: saved ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ profile: toProfile(form, catalogue) }),
        });
        updateCompany({ form: fromProfile(company.profile, catalogue), savedId: company.id });
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  function removeCompany(company: Company) {
    setError("");
    startSaving(async () => {
      try {
        await call(`/api/companies/${company.id}`, { method: "DELETE" });
        // The form stays filled in, so a mistake can be undone by saving again.
        updateCompany({ savedId: null });
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  function saveFile() {
    setError("");
    try {
      const text = `${JSON.stringify(toProfile(form, catalogue), null, 2)}\n`;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
      link.download = "company.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  async function open(event: React.ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget;
    const file = input.files?.[0];
    setError("");
    if (!file) return;
    try {
      updateCompany({ form: fromProfile(JSON.parse(await file.text()), catalogue), savedId: null, found: null });
    } catch {
      setError("This is not a company file.");
    }
    input.value = "";
  }

  let unchanged = false;
  try {
    unchanged = Boolean(saved) && JSON.stringify(toProfile(form, catalogue)) === JSON.stringify(saved?.profile);
  } catch {
    // The form is not complete yet.
  }

  return (
    <div className="match-layout">
      <form className="match-form panel" onSubmit={search} noValidate>
        <div className="form-body">
          <h1>My company</h1>
          <p className="muted">Tell us what you do and we search the saved tenders.</p>
          {companies.length > 0 && (
            <div className="form-row">
              <label className="field-label" htmlFor="saved-company">
                Saved companies
              </label>
              <select
                id="saved-company"
                value={saved?.id ?? ""}
                disabled={saving}
                onChange={(event) => choose(Number(event.target.value) || null)}
              >
                <option value="">New company</option>
                {companies.map((company) => (
                  <option key={company.id} value={company.id}>
                    {company.name}
                  </option>
                ))}
              </select>
            </div>
          )}
          <CompanyFields
            form={form}
            catalogue={catalogue}
            today={today}
            onChange={(next) => updateCompany({ form: next })}
          />
          <div className="button-row">
            <button type="button" className="button" onClick={saveFile}>
              Save to a file
            </button>
            <button type="button" className="button" onClick={() => picker.current?.click()}>
              Load a file
            </button>
            <button type="button" className="button" onClick={() => choose(null)}>
              Clear
            </button>
            {saved && (
              <button type="button" className="button danger" disabled={saving} onClick={() => removeCompany(saved)}>
                Delete company
              </button>
            )}
            <input
              ref={picker}
              type="file"
              accept=".json,application/json"
              aria-label="Company file"
              hidden
              onChange={open}
            />
          </div>
        </div>
        <div className="form-actions">
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div className="action-row">
            <button type="submit" className="button primary" disabled={busy}>
              {busy ? "Searching…" : "Find tenders"}
            </button>
            <button type="button" className="button" disabled={saving || unchanged} onClick={saveCompany}>
              {saving ? "Saving…" : unchanged ? "Saved" : saved ? "Save changes" : "Save company"}
            </button>
          </div>
          <p className="hint">
            {saved
              ? "Each update lists what is new for it under “What's new”."
              : "Save it to see what each update finds for it."}
          </p>
        </div>
      </form>

      <div ref={results} className="match-results" aria-busy={busy}>
        {found ? (
          <MatchResults {...found} onChange={(change) => updateCompany({ found: { ...found, ...change } })} />
        ) : (
          <Problem title="Find tenders for your company">
            Tick the work you do and press “Find tenders”. The rest is optional and makes the results sharper.
          </Problem>
        )}
      </div>
    </div>
  );
}
