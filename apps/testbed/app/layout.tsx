import type { Metadata } from "next";
import type { ReactNode } from "react";
import { SiteNav } from "./SiteNav";
import "./globals.css";

export const metadata: Metadata = {
  title: "Fencepost testbed",
  description: "A site with the Fencepost middleware installed that shows every step of a decision live.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="stylesheet" href="/assets/site.css" />
        <script src="/assets/app.js" defer />
      </head>
      <body>
        <SiteNav />
        {children}
      </body>
    </html>
  );
}
