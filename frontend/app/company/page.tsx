import { CompanySearch } from "@/components/company/company-search";
import { LoadProblem } from "@/components/ui/load-problem";
import { attempt, getCatalogue, getCompanies } from "@/lib/api";
import { romeNow } from "@/lib/format";
import { getT, pageTitle } from "@/lib/i18n/server";

export const generateMetadata = pageTitle("My company");

/** The company form, and the tenders that fit. */
export default async function CompanyPage() {
  const t = await getT();
  const [catalogue, companies] = await Promise.all([attempt(getCatalogue()), attempt(getCompanies())]);
  if ("error" in catalogue)
    return <LoadProblem title={t("The form is not available")} message={catalogue.error.message} />;
  if ("error" in companies)
    return <LoadProblem title={t("The form is not available")} message={companies.error.message} />;
  return <CompanySearch catalogue={catalogue.data} companies={companies.data} today={romeNow().slice(0, 10)} />;
}
