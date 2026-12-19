import type { Metadata } from "next";
import "../globals.css";

export const metadata: Metadata = {
  title: "Freefall: drive your Mac by voice",
  icons: { icon: "/icon.svg" },
  description: "Freefall drives your Mac by voice. It starts before you finish the sentence, and what it hears stays on your Mac.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        <link rel="preload" href="/fonts/recursive-mono.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/anton.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
      </head>
      <body>{children}</body>
    </html>
  );
}
