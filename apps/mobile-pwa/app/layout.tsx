import type { Metadata, Viewport } from "next";
import ServiceWorker from "@/components/ServiceWorker";
import "./globals.css";

export const metadata: Metadata = {
  title: "Jarvis",
  description: "Jarvis Hub — mobile client",
  // Metadata URLs are emitted as-is (basePath is NOT auto-prepended), so
  // every path below carries the /app prefix explicitly.
  manifest: "/app/manifest.json",
  icons: {
    icon: "/app/icon.svg",
    apple: "/app/apple-touch-icon.png",
  },
  // iOS: allow "Add to Home Screen" to open without Safari chrome.
  appleWebApp: { capable: true, statusBarStyle: "black-translucent", title: "Jarvis" },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  themeColor: "#0a0e14",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>
        <ServiceWorker />
        {children}
      </body>
    </html>
  );
}
