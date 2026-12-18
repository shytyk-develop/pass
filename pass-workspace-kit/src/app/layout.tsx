import type { Metadata } from "next";
import { Golos_Text, JetBrains_Mono } from "next/font/google";
import "./globals.css";

// Both cover Cyrillic: requests are written in Russian too.
const sans = Golos_Text({ subsets: ["latin", "cyrillic"], variable: "--font-golos" });
const mono = JetBrains_Mono({ subsets: ["latin", "cyrillic"], variable: "--font-jetbrains" });

export const metadata: Metadata = {
  title: "Pass agent workspace",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      {/* browser extensions add attributes to html/body before hydration */}
      <body suppressHydrationWarning>{children}</body>
    </html>
  );
}
