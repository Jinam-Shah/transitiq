import type { Metadata } from "next";
import Link from "next/link";
import { getServerSession } from "next-auth";
import { authOptions } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = {
  title: "TransitIQ: Boston transit, measured",
  description:
    "When the MBTA actually comes: leave-by times you can trust, ghost trips, bunching and elevator outages.",
};

const NAV = [
  ["/plan", "Leave-By Planner"],
  ["/commutes", "My commutes"],
  ["/lines", "Lines"],
  ["/stations", "Stations"],
  ["/map", "Live map"],
  ["/accessibility", "Accessibility"],
  ["/ghost-trips", "Ghost trips"],
] as const;

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  const session = await getServerSession(authOptions);
  return (
    <html lang="en">
      <body className="min-h-screen">
        <header className="border-b border-slate-200 bg-white">
          <nav className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 text-sm">
            <Link href="/" className="mr-2 text-lg font-bold text-slate-900 no-underline">
              TransitIQ
            </Link>
            {NAV.map(([href, label]) => (
              <Link key={href} href={href} className="text-slate-700">
                {label}
              </Link>
            ))}
            <span className="ml-auto">
              {session ? (
                <span className="text-slate-600">
                  {session.user?.name ?? "Signed in"} ·{" "}
                  <a href="/api/auth/signout">Sign out</a>
                </span>
              ) : (
                <a href="/api/auth/signin">Sign in</a>
              )}
            </span>
          </nav>
        </header>
        <main className="mx-auto max-w-6xl px-4 py-8">{children}</main>
        <footer className="mx-auto max-w-6xl px-4 pb-10 pt-4 text-xs text-slate-500">
          Transit data: <a href="https://www.mbta.com/developers">MBTA</a> (Massachusetts Bay
          Transportation Authority), used under the MBTA developer license; TransitIQ is not
          affiliated with or endorsed by the MBTA. Weather:{" "}
          <a href="https://open-meteo.com">Open-Meteo</a> (CC BY 4.0). Map ©{" "}
          <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors.
        </footer>
      </body>
    </html>
  );
}
