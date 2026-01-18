import type { Metadata } from "next";
import Link from "next/link";
import localFont from "next/font/local";
import { Suspense } from "react";

import { Header } from "@/components/layout/header";
import { RememberPage } from "@/components/layout/remember-page";

import "./globals.css";

// Both under the SIL Open Font License, see fonts/OFL.txt.
const inter = localFont({ src: "./fonts/inter.woff2", weight: "100 900", variable: "--font-sans" });
const mono = localFont({ src: "./fonts/roboto-mono.woff2", weight: "400", variable: "--font-mono" });

export const metadata: Metadata = {
  title: { default: "Italian public tenders | Tender AI", template: "%s | Tender AI" },
  description: "Find Italian public tenders that fit your company and read the buyer's rules with their sources.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${mono.variable}`}>
      <body>
        <a href="#main" className="skip-link">
          Skip to content
        </a>
        <Header />
        <Suspense>
          <RememberPage />
        </Suspense>
        <main id="main">{children}</main>
        <footer className="footer">
          <p>A drafting aid, not legal advice. Always check the buyer&apos;s documents before you bid.</p>
          <p>
            <Link href="/labels">Check the accuracy labels</Link>
          </p>
        </footer>
      </body>
    </html>
  );
}
