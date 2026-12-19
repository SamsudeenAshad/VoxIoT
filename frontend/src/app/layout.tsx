import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "VoxIoT Console",
  description: "Edge-to-Cloud Personal Voice Assistant Console for ESP32 & Host Audio Bridge",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-chassis-950 font-sans text-zinc-200 selection:bg-signal/25 selection:text-zinc-50">
        {children}
      </body>
    </html>
  );
}
