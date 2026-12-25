"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Accessibility, BarChart3, Bus, Home, Map, MapPin, MessageCircleQuestionMark, Route, Star } from "lucide-react";
import { Logo } from "@/components/Logo";

const MAIN = [
  { href: "/", label: "Home", icon: Home },
  { href: "/plan", label: "Plan", icon: Route },
  { href: "/map", label: "Map", icon: Map },
  { href: "/commutes", label: "My trips", icon: Star },
  { href: "/lines", label: "Lines", icon: BarChart3 },
] as const;
const MORE = [
  { href: "/buses", label: "Buses", icon: Bus },
  { href: "/stations", label: "Stations", icon: MapPin },
  { href: "/accessibility", label: "Elevators", icon: Accessibility },
  { href: "/ask", label: "Ask", icon: MessageCircleQuestionMark },
] as const;

function active(path: string, href: string) {
  return href === "/" ? path === "/" : path === href || path.startsWith(href + "/");
}

/** Top bar on wide screens; a thumb-reachable tab bar on phones (and in the installed app). */
export function AppNav({ user }: { user: string | null }) {
  const path = usePathname() ?? "/";
  return (
    <>
      <header className="sticky top-0 z-[1100] border-b border-slate-200/70 bg-white/85 backdrop-blur">
        <nav className="mx-auto flex h-14 max-w-6xl items-center gap-1 px-4">
          <Link href="/" className="mr-4 no-underline hover:no-underline" aria-label="TransitIQ home">
            <Logo />
          </Link>
          <div className="hidden items-center gap-1 md:flex">
            {[...MAIN.slice(1), ...MORE].map(({ href, label }) => (
              <Link
                key={href}
                href={href}
                className={`rounded-lg px-3 py-1.5 text-sm font-medium no-underline hover:no-underline ${
                  active(path, href) ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {label}
              </Link>
            ))}
          </div>
          <div className="ml-auto flex items-center gap-2 text-sm">
            <Link href="/buses" className="btn-ghost md:hidden" aria-label="Buses">
              <Bus size={18} />
            </Link>
            <Link href="/stations" className="btn-ghost md:hidden" aria-label="Stations">
              <MapPin size={18} />
            </Link>
            <Link href="/accessibility" className="btn-ghost md:hidden" aria-label="Elevator outages">
              <Accessibility size={18} />
            </Link>
            <Link href="/ask" className="btn-ghost md:hidden" aria-label="Ask TransitIQ">
              <MessageCircleQuestionMark size={18} />
            </Link>
            {user ? (
              <span className="hidden text-slate-500 sm:inline">
                {user} · <a href="/api/auth/signout">Sign out</a>
              </span>
            ) : (
              <a href="/api/auth/signin" className="btn-secondary whitespace-nowrap py-1.5">
                Sign in
              </a>
            )}
          </div>
        </nav>
      </header>
      <nav
        className="fixed inset-x-0 bottom-0 z-[1100] border-t border-slate-200 bg-white/95 backdrop-blur md:hidden"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
        aria-label="Main"
      >
        <div className="grid grid-cols-5">
          {MAIN.map(({ href, label, icon: Icon }) => {
            const on = active(path, href);
            return (
              <Link
                key={href}
                href={href}
                className={`flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium no-underline hover:no-underline ${
                  on ? "text-brand-600" : "text-slate-500"
                }`}
                aria-current={on ? "page" : undefined}
              >
                <Icon size={22} strokeWidth={on ? 2.4 : 1.8} />
                {label}
              </Link>
            );
          })}
        </div>
      </nav>
    </>
  );
}
