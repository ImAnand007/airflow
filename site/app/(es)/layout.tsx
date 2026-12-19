import type { Metadata } from "next";
import "../globals.css";

export const metadata: Metadata = {
  title: "Freefall: manejá tu Mac con la voz",
  icons: { icon: "/icon.svg" },
  description: "Freefall maneja tu Mac con la voz. Arranca antes de que termines la frase, y lo que escucha se queda en tu Mac.",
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
