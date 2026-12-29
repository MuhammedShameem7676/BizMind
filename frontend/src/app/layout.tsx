import type { Metadata } from "next";
import "./globals.css";
import { AppProvider } from "@/components/AppProvider";

export const metadata: Metadata = {
  title: "BizMind AI — Universal Business Intelligence Platform",
  description:
    "AI-powered universal business intelligence for MSMEs. Upload any Excel or CSV dataset for automated profiling, ML forecasting, anomaly detection, and grounded insights.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <AppProvider>{children}</AppProvider>
      </body>
    </html>
  );
}
