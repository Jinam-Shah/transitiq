import type { Metadata, Viewport } from "next";
import { getServerSession } from "next-auth";
import { AppNav } from "@/components/AppNav";
import { InstallPrompt, ServiceWorker } from "@/components/Pwa";
import { authOptions } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "TransitIQ: Boston transit, measured", template: "%s · TransitIQ" },
  description:
    "When to leave for the T, from a year of real MBTA trips: transfers, Green Line branches, live line status, elevator outages and ghost trips.",
  applicationName: "TransitIQ",
  appleWebApp: { capable: true, title: "TransitIQ", statusBarStyle: "default" },
  icons: { icon: "/icons/icon-192.png", apple: "/icons/apple-touch-icon.png" },
};

export const viewport: Viewport = {
  themeColor: "#1e1b4b",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const session = await getServerSession(authOptions);
  return (
    <html lang="en">
      <body className="min-h-screen pb-20 md:pb-0">
        <AppNav user={session ? (session.user?.name ?? "Signed in") : null} />
        <main className="mx-auto max-w-6xl px-4 py-6 sm:py-8">{children}</main>
        <InstallPrompt />
        <ServiceWorker />
        <footer className="mx-auto max-w-6xl px-4 pb-10 pt-4 text-xs leading-relaxed text-slate-500">
          Transit data: <a href="https://www.mbta.com/developers">MBTA</a> (Massachusetts Bay
          Transportation Authority), used under the MBTA developer license; TransitIQ is not
          affiliated with or endorsed by the MBTA. Weather:{" "}
          <a href="https://open-meteo.com">Open-Meteo</a> (CC BY 4.0). Maps ©{" "}
          <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors.
        </footer>
      </body>
    </html>
  );
}
