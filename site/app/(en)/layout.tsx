import type { Metadata } from "next";
import "../globals.css";

export const metadata: Metadata = {
  title: "Airflow: drive your Mac by voice",
  icons: { icon: "/icon.svg" },
  description: "Airflow drives your Mac by voice. It can start acting before you finish the sentence, microphone audio is transcribed on your Mac, and cloud planning is optional.",
  openGraph: {
    title: "Airflow: drive your Mac by voice",
    description: "You speak. Your computer does. An open-source voice agent for the Mac that can start before you finish the sentence.",
    images: [{ url: "/share.png", width: 1200, height: 630, alt: "Airflow. You speak. Your computer does. An orange cloud in a blue sky." }],
    locale: "en_US",
    type: "website",
  },
  twitter: { card: "summary_large_image" },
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
