import type { Metadata } from "next";
import Link from "next/link";
import localFont from "next/font/local";
import { cookies } from "next/headers";
import { Suspense } from "react";

import { Header } from "@/components/layout/header";
import { RememberPage } from "@/components/layout/remember-page";
import { SavedMessage } from "@/components/ui/saved-message";
import { LangProvider } from "@/lib/i18n/client";
import { getT } from "@/lib/i18n/server";
import { readTheme, THEME_COOKIE } from "@/lib/theme";

import "./globals.css";

// Both under the SIL Open Font License, see fonts/OFL.txt.
const inter = localFont({ src: "./fonts/inter.woff2", weight: "100 900", variable: "--font-sans" });
const mono = localFont({ src: "./fonts/roboto-mono.woff2", weight: "400", variable: "--font-mono" });

export async function generateMetadata(): Promise<Metadata> {
  const t = await getT();
  return {
    title: { default: `${t("Italian public tenders")} | Tender AI`, template: "%s | Tender AI" },
    description: t("Find Italian public tenders that fit your company and read the buyer's rules with their sources."),
  };
}

/** The frame of every page: language, colors, top bar and footer. */
export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const t = await getT();
  const theme = readTheme((await cookies()).get(THEME_COOKIE)?.value);
  return (
    <html lang={t.lang} data-theme={theme} className={`${inter.variable} ${mono.variable}`}>
      <body>
        <LangProvider lang={t.lang}>
          <a href="#main" className="skip-link">
            {t("Skip to content")}
          </a>
          <Header theme={theme} />
          <Suspense>
            <RememberPage />
          </Suspense>
          <main id="main">{children}</main>
          <SavedMessage />
          <footer className="footer">
            <p>{t("A drafting aid, not legal advice. Always check the buyer's documents before you bid.")}</p>
            {/* Only for the people who maintain the accuracy test. The pages work without the link too. */}
            {process.env.TENDER_SHOW_LABELS === "1" && (
              <p>
                <Link href="/labels">{t("Check the accuracy labels")}</Link>
              </p>
            )}
          </footer>
        </LangProvider>
      </body>
    </html>
  );
}
