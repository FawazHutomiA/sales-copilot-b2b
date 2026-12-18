import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Tom Niaga",
  description: "Sales copilot AI untuk distributor B2B",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="id">
      <body className="text-ink antialiased">{children}</body>
    </html>
  );
}
