import type { Metadata } from "next";
import "./globals.css";
import { Fraunces, Manrope } from "next/font/google";
const display = Fraunces({ subsets: ["latin"], weight: ["600","700","900"], variable: "--font-display" });
const sans = Manrope({ subsets: ["latin"], weight: ["400","500","600","700","800"], variable: "--font-sans" });

export const metadata: Metadata = {
  title: "Musk AI — Personal AI",
  description: "An AI that learns how you think, remembers what matters and understands how you communicate.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en" className={`${display.variable} ${sans.variable}`}><body>{children}</body></html>;
}
