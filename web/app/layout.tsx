import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "TrustCircle — Scam intelligence",
  description: "Understand suspicious messages with community-powered scam intelligence.",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
