"use client";

import { useEffect, useState } from "react";
import { Download, Share, X } from "lucide-react";

/** Registers /sw.js (production only, so development always sees fresh code). */
export function ServiceWorker() {
  useEffect(() => {
    if (process.env.NODE_ENV !== "production" || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* the site works without it */
    });
  }, []);
  return null;
}

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };

const DISMISSED = "tiq-install-dismissed";

function wasDismissed(): boolean {
  try {
    return localStorage.getItem(DISMISSED) === "1";
  } catch {
    return false;
  }
}

/**
 * "Install TransitIQ": Chrome, Edge and Android fire beforeinstallprompt; Safari on iPhone
 * does not, so there we explain Share -> Add to Home Screen once.
 */
export function InstallPrompt() {
  const [event, setEvent] = useState<InstallEvent | null>(null);
  const [ios, setIos] = useState(false);
  const [hidden, setHidden] = useState(true);

  useEffect(() => {
    const standalone =
      window.matchMedia("(display-mode: standalone)").matches ||
      (navigator as Navigator & { standalone?: boolean }).standalone === true;
    if (standalone || wasDismissed()) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const showLater = () => {
      timer = setTimeout(() => setHidden(false), 25_000);
    };
    const onPrompt = (e: Event) => {
      e.preventDefault();
      setEvent(e as InstallEvent);
      showLater();
    };
    window.addEventListener("beforeinstallprompt", onPrompt);
    const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent) && !/crios|fxios/i.test(navigator.userAgent);
    if (isIos) {
      setIos(true);
      showLater();
    }
    return () => {
      window.removeEventListener("beforeinstallprompt", onPrompt);
      clearTimeout(timer);
    };
  }, []);

  if (hidden) return null;
  const dismiss = () => {
    setHidden(true);
    try {
      localStorage.setItem(DISMISSED, "1");
    } catch {
      /* private mode */
    }
  };
  return (
    <div className="fixed inset-x-3 bottom-20 z-[1200] mx-auto max-w-md rounded-2xl border border-slate-200 bg-white p-4 shadow-xl md:bottom-6">
      <button onClick={dismiss} className="absolute right-2 top-2 rounded-lg p-1 text-slate-400 hover:bg-slate-100" aria-label="Dismiss">
        <X size={18} />
      </button>
      <p className="font-semibold">Install TransitIQ</p>
      {ios ? (
        <p className="mt-1 text-sm text-slate-600">
          Tap <Share size={14} className="inline align-[-2px]" /> Share, then <b>Add to Home Screen</b>, for a
          full-screen app with your commutes one tap away.
        </p>
      ) : (
        <>
          <p className="mt-1 text-sm text-slate-600">Full screen, on your home screen, your commutes one tap away.</p>
          <button
            className="btn mt-3"
            onClick={async () => {
              if (!event) return;
              await event.prompt();
              await event.userChoice;
              setHidden(true);
            }}
          >
            <Download size={16} /> Install app
          </button>
        </>
      )}
    </div>
  );
}
