"use client";

import { Plus, X } from "lucide-react";
import { useState } from "react";

import { useT } from "#i18n";
import { type CertificateRow, type ContractRow, EMPTY_CERTIFICATE, ROLES } from "@/lib/company";
import type { Catalogue } from "@/lib/types";

interface FieldProps {
  label: string;
  value: string;
  onChange: (value: string) => void;
  hint?: string;
  type?: "text" | "date";
  maxLength?: number;
  numeric?: boolean;
  disabled?: boolean;
}

function Field({ label, value, onChange, hint, type = "text", maxLength = 300, numeric, disabled }: FieldProps) {
  return (
    <label className="record-field">
      <span>{label}</span>
      <input
        type={type}
        autoComplete="off"
        placeholder={hint}
        inputMode={numeric ? "decimal" : undefined}
        maxLength={type === "date" ? undefined : maxLength}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

interface CertificateProps {
  name: string;
  until: string;
  details?: CertificateRow;
  onUntil: (day: string) => void;
  onChange: (details: CertificateRow) => void;
  onRemove: () => void;
}

/** One certificate: its last day, and what else a buyer may look at. */
export function CertificateRecord({ name, until, details, onUntil, onChange, onRemove }: CertificateProps) {
  const t = useT();
  const row = details ?? EMPTY_CERTIFICATE;
  const set = (key: keyof CertificateRow) => (value: string) => onChange({ ...row, [key]: value });
  return (
    <div className="record" role="group" aria-label={name}>
      <div className="record-head">
        <strong>{name}</strong>
        <button type="button" className="icon-button" aria-label={t("Remove {0}", name)} onClick={onRemove}>
          <X aria-hidden="true" />
        </button>
      </div>
      <div className="record-grid">
        <Field label={t("Valid until")} type="date" value={until} onChange={onUntil} />
        <Field
          label={t("Work it covers")}
          hint={t("e.g. {0}", "servizi di pulizia")}
          value={row.scope}
          onChange={set("scope")}
        />
      </div>
      <details className="record-more">
        <summary>{t("More details")}</summary>
        <div className="record-grid">
          <Field label={t("Issued by")} value={row.issuer} onChange={set("issuer")} />
          <Field label={t("Number")} value={row.number} onChange={set("number")} />
          <Field label={t("Issued on")} type="date" value={row.issued} onChange={set("issued")} />
          <Field label={t("Name of the file")} hint="iso-9001.pdf" value={row.file} onChange={set("file")} />
        </div>
      </details>
    </div>
  );
}

/** For certificates that are not in our list, such as a works qualification. */
export function AddCertificate({ onAdd }: { onAdd: (name: string) => void }) {
  const t = useT();
  const [name, setName] = useState("");
  function add() {
    const clean = name.trim().replace(/\s+/g, " ");
    if (clean) onAdd(clean);
    setName("");
  }
  return (
    <div className="record-add">
      <input
        type="text"
        autoComplete="off"
        aria-label={t("Another certificate")}
        placeholder={t("Another one, e.g. {0}", "SOA OG1 class III")}
        maxLength={120}
        value={name}
        onChange={(event) => setName(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          add();
        }}
      />
      <button type="button" className="button" disabled={!name.trim()} onClick={add}>
        <Plus aria-hidden="true" />
        {t("Add")}
      </button>
    </div>
  );
}

interface ContractProps {
  row: ContractRow;
  number: number;
  catalogue: Catalogue;
  onChange: (row: ContractRow) => void;
  onRemove: () => void;
}

/** One past contract. Without a kind of work and dates, it can only be left to a person. */
export function ContractRecord({ row, number, catalogue, onChange, onRemove }: ContractProps) {
  const t = useT();
  const set = (key: keyof ContractRow) => (value: string) => onChange({ ...row, [key]: value });
  const kinds = catalogue.services.map((service) => service.name);
  const kind = row.services[0] ?? "";
  return (
    <div className="record" role="group" aria-label={t("Contract {0}", number)}>
      <div className="record-head">
        <Field label={t("Title")} value={row.title} maxLength={200} onChange={set("title")} />
        <button type="button" className="icon-button" aria-label={t("Remove contract {0}", number)} onClick={onRemove}>
          <X aria-hidden="true" />
        </button>
      </div>
      <div className="record-grid">
        <Field label={t("Value in €")} numeric value={row.amount} onChange={set("amount")} />
        <Field
          label={t("Year it ended")}
          numeric
          maxLength={4}
          value={row.end ? row.end.slice(0, 4) : row.ended}
          disabled={Boolean(row.end)}
          onChange={set("ended")}
        />
        <label className="record-field wide">
          <span>{t("Kind of work")}</span>
          <select
            value={kind}
            onChange={(event) => onChange({ ...row, services: event.target.value ? [event.target.value] : [] })}
          >
            <option value="">{t("Not chosen")}</option>
            {[...new Set([...kinds, ...row.services])].map((name) => (
              <option key={name} value={name}>
                {t(name)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <details className="record-more">
        <summary>{t("More details")}</summary>
        <div className="record-grid">
          <Field label={t("First day")} type="date" value={row.start} onChange={set("start")} />
          <Field label={t("Last day")} type="date" value={row.end} onChange={set("end")} />
          <Field label={t("Buyer")} value={row.buyer} onChange={set("buyer")} />
          <label className="record-field">
            <span>{t("Your role")}</span>
            <select value={row.role} onChange={(event) => set("role")(event.target.value)}>
              <option value="">{t("Not chosen")}</option>
              {Object.entries(ROLES).map(([key, name]) => (
                <option key={key} value={key}>
                  {t(name)}
                </option>
              ))}
            </select>
          </label>
          <Field label={t("CPV codes")} hint="90911200" value={row.cpv} onChange={set("cpv")} />
          <Field label={t("Name of the file")} hint="contratto.pdf" value={row.file} onChange={set("file")} />
        </div>
        <p className="hint">{t("In a group or as a subcontractor, enter only the value of your own part.")}</p>
      </details>
    </div>
  );
}
