import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "VoxIoT — Personal Voice Assistant Mission Control",
  description:
    "Low-Latency Full-Duplex Edge-to-Cloud Personal Voice Assistant Dashboard for ESP32 & Laptop Bridge",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-surface-950 text-slate-100 antialiased">
        {children}
      </body>
    </html>
  );
}
