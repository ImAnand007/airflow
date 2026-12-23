import type { Metadata } from "next";
import "../globals.css";

export const metadata: Metadata = {
  title: "Airflow: manejá tu Mac con la voz",
  icons: { icon: "/icon.svg" },
  description: "Airflow maneja tu Mac con la voz. Puede actuar antes de que termines la frase, el audio del micrófono se transcribe en tu Mac y el planificador en la nube es opcional.",
  openGraph: {
    title: "Airflow: manejá tu Mac con la voz",
    description: "Vos hablás. Tu computadora lo hace. Un agente de voz de código abierto para la Mac, que puede empezar antes de que termines la frase.",
    images: [{ url: "/share.png", width: 1200, height: 630, alt: "Airflow. Una nube naranja en un cielo celeste, con la frase en inglés: You speak. Your computer does." }],
    locale: "es_AR",
    type: "website",
  },
  twitter: { card: "summary_large_image" },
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
