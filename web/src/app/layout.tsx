import type { Metadata, Viewport } from "next";
import { Inter } from "next/font/google";

import { Shell } from "@/components/shell";
import { ToastProvider } from "@/components/ui";
import { AuthProvider } from "@/lib/auth";

import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });

export const metadata: Metadata = {
  title: { default: "Tenderlens — Tender intelligence", template: "%s · Tenderlens" },
  description: "Search Indian government tenders, analyse tender documents with AI, and study bid results, competitors and buyers.",
  icons: { icon: "/icon.svg" },
};

export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#12305C" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN" className={inter.variable} suppressHydrationWarning>
      <body>
        <AuthProvider>
          <ToastProvider>
            <Shell>{children}</Shell>
          </ToastProvider>
        </AuthProvider>
      </body>
    </html>
  );
}
