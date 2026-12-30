"use client";

import { LoaderCircle } from "lucide-react";
import { useRouter } from "next/navigation";
import { useRef, useState, useTransition } from "react";

import { useT } from "#i18n";
import { CompanyFields } from "@/components/company/company-fields";
import { MatchResults } from "@/components/company/match-results";
import { Problem } from "@/components/ui/problem";
import { EMPTY_FORM, fromProfile, missingParts, toProfile } from "@/lib/company";
import { updateCompany, useCompany } from "@/lib/company-store";
import { announce } from "@/lib/announce";
import { call, post } from "@/lib/post";
import type { Catalogue, Company, Decision, MatchResponse } from "@/lib/types";

const DECISIONS: Decision[] = ["shortlist", "review", "outside_region", "ineligible", "expired"];

interface Props {
  catalogue: Catalogue;
  companies: Company[];
  today: string;
}

/** The company form with its buttons, and the results beside it. */
export function CompanySearch({ catalogue, companies, today }: Props) {
  const t = useT();
  const router = useRouter();
  const { form, savedId, found } = useCompany();
  const saved = companies.find((company) => company.id === savedId);
  const [busy, start] = useTransition();
  const [step, setStep] = useState<"save" | "search" | null>(null);
  const [error, setError] = useState("");
  const missing = missingParts(t, form);
  const results = useRef<HTMLDivElement>(null);
  const picker = useRef<HTMLInputElement>(null);

  let unchanged = false;
  try {
    unchanged = Boolean(saved) && JSON.stringify(toProfile(t, form, catalogue)) === JSON.stringify(saved?.profile);
  } catch {
    // The form is not complete yet.
  }

  /** Save the company when it is new or changed, then look for its tenders. */
  function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    start(async () => {
      try {
        const profile = toProfile(t, form, catalogue);
        if (!unchanged) await store();
        setStep("search");
        const data = await post<MatchResponse>("/api/match", { profile, decisions: DECISIONS, limit: 0 });
        const decision = data.summary.shortlist || !data.summary.review ? "shortlist" : "review";
        updateCompany({ found: { data, decision, count: 20 } });
        // Results can be below the form on a phone, or above the screen after a long list.
        const top = results.current?.getBoundingClientRect().top ?? 0;
        if (top < 0 || top > window.innerHeight * 0.6) results.current?.scrollIntoView({ block: "start" });
      } catch (problem) {
        setError((problem as Error).message);
      } finally {
        setStep(null);
      }
    });
  }

  async function store() {
    setStep("save");
    const company = await call<Company>(saved ? `/api/companies/${saved.id}` : "/api/companies", {
      method: saved ? "PUT" : "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile: toProfile(t, form, catalogue) }),
    });
    updateCompany({ form: fromProfile(t, company.profile, catalogue), savedId: company.id });
    announce(t("{0} is saved", company.name));
    router.refresh();
  }

  function choose(id: number | null) {
    setError("");
    const company = companies.find((item) => item.id === id);
    updateCompany({
      form: company ? fromProfile(t, company.profile, catalogue) : EMPTY_FORM,
      savedId: company?.id ?? null,
      found: null,
    });
  }

  function saveCompany() {
    setError("");
    start(async () => {
      try {
        await store();
      } catch (problem) {
        setError((problem as Error).message);
      } finally {
        setStep(null);
      }
    });
  }

  function removeCompany(company: Company) {
    setError("");
    start(async () => {
      try {
        await call(`/api/companies/${company.id}`, { method: "DELETE" });
        // The form stays filled in, so a mistake can be undone by saving again.
        updateCompany({ savedId: null });
        announce(t("{0} is deleted. The form is still filled in", company.name));
        router.refresh();
      } catch (problem) {
        setError((problem as Error).message);
      }
    });
  }

  function saveFile() {
    setError("");
    try {
      const text = `${JSON.stringify(toProfile(t, form, catalogue), null, 2)}\n`;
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
      updateCompany({ form: fromProfile(t, JSON.parse(await file.text()), catalogue), savedId: null, found: null });
    } catch {
      setError(t("This is not a company file."));
    }
    input.value = "";
  }

  return (
    <div className="match-layout">
      <form className="match-form panel" onSubmit={submit} noValidate>
        <div className="form-body">
          <h1>{t("My company")}</h1>
          <p className="muted">{t("Tell us what you do and we search the saved tenders.")}</p>
          {companies.length > 0 && (
            <div className="form-row">
              <label className="field-label" htmlFor="saved-company">
                {t("Saved companies")}
              </label>
              <select
                id="saved-company"
                value={saved?.id ?? ""}
                disabled={busy}
                onChange={(event) => choose(Number(event.target.value) || null)}
              >
                <option value="">{t("New company")}</option>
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
              {t("Save to a file")}
            </button>
            <button type="button" className="button" onClick={() => picker.current?.click()}>
              {t("Load a file")}
            </button>
            <button type="button" className="button" onClick={() => choose(null)}>
              {t("Clear")}
            </button>
            {saved && (
              <button type="button" className="button danger" disabled={busy} onClick={() => removeCompany(saved)}>
                {t("Delete company")}
              </button>
            )}
            <input
              ref={picker}
              type="file"
              accept=".json,application/json"
              aria-label={t("Company file")}
              hidden
              onChange={open}
            />
          </div>
          <p className="hint">
            {saved && t("Each update lists what is new for it under “What's new”. ")}
            {t("Companies are kept only in the app's own database, on the computer where it runs.")}
          </p>
        </div>
        <div className="form-actions">
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <div className="action-row">
            <button type="submit" className="button primary" disabled={busy}>
              {step && <LoaderCircle aria-hidden="true" data-spin="true" />}
              {step === "save"
                ? t("Saving…")
                : step === "search"
                  ? t("Searching…")
                  : unchanged
                    ? t("Find tenders")
                    : t("Save & find tenders")}
            </button>
            <button type="button" className="button" disabled={busy || unchanged} onClick={saveCompany}>
              {unchanged ? t("Saved") : t("Only save")}
            </button>
          </div>
          {missing.length > 0 && (
            <p className="hint">
              <strong>{t("Still empty:")}</strong>{" "}
              {t("{0}. Filling them in makes the matching and the requirement checks more useful.", missing.join(", "))}
            </p>
          )}
        </div>
      </form>

      <div ref={results} className="match-results" aria-busy={busy}>
        {found ? (
          <MatchResults {...found} onChange={(change) => updateCompany({ found: { ...found, ...change } })} />
        ) : (
          <Problem title={t("Find tenders for your company")}>
            {t(
              "Tick the work you do and press “Save & find tenders”. The rest is optional and makes the results sharper.",
            )}
          </Problem>
        )}
      </div>
    </div>
  );
}
