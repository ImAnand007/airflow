import type { Metadata } from "next";
import "../globals.css";

export const metadata: Metadata = {
  title: "Freefall: manejá tu Mac con la voz",
  icons: { icon: "/icon.svg" },
  description: "Freefall maneja tu Mac con la voz. Puede actuar antes de que termines la frase, el audio del micrófono se transcribe en tu Mac y el planificador en la nube es opcional.",
};

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <head>
        <link rel="preload" href="/fonts/recursive-mono.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
        <link rel="preload" href="/fonts/anton.woff2" as="font" type="font/woff2" crossOrigin="anonymous" />
      </head>
      <body>{children}</body>
    </html>
  );
}
