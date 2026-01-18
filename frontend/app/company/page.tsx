import type { Metadata } from "next";

import { CompanySearch } from "@/components/company/company-search";
import { Problem } from "@/components/ui/problem";
import { attempt, getCatalogue, getCompanies } from "@/lib/api";
import { romeNow } from "@/lib/format";

export const metadata: Metadata = { title: "My company" };

export default async function CompanyPage() {
  const [catalogue, companies] = await Promise.all([attempt(getCatalogue()), attempt(getCompanies())]);
  if ("error" in catalogue) return <Problem title="The form is not available">{catalogue.error.message}</Problem>;
  if ("error" in companies) return <Problem title="The form is not available">{companies.error.message}</Problem>;
  return <CompanySearch catalogue={catalogue.data} companies={companies.data} today={romeNow().slice(0, 10)} />;
}
