"use client";

import { useEffect, useState } from "react";
import { Bell, BellOff } from "lucide-react";

/** "VAPID public key" (base64url) -> the bytes PushManager.subscribe wants. */
export function keyBytes(base64url: string): Uint8Array {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

type State = "loading" | "unsupported" | "denied" | "off" | "on" | "busy";

/**
 * Turn push notifications on or off for this browser (each phone or laptop subscribes
 * separately). Needs the installed app or a browser that supports Web Push; on iPhone, Safari
 * allows it only for the app added to the home screen.
 */
export function PushToggle({ vapidKey }: { vapidKey: string | null }) {
  const [state, setState] = useState<State>("loading");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!vapidKey || !("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      setState("unsupported");
      return;
    }
    if (Notification.permission === "denied") {
      setState("denied");
      return;
    }
    navigator.serviceWorker.ready
      .then((reg) => reg.pushManager.getSubscription())
      .then((sub) => setState(sub ? "on" : "off"))
      .catch(() => setState("unsupported"));
  }, [vapidKey]);

  async function turnOn() {
    setState("busy");
    setError(null);
    try {
      const permission = await Notification.requestPermission();
      if (permission !== "granted") {
        setState(permission === "denied" ? "denied" : "off");
        return;
      }
      const reg = await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(vapidKey!) as BufferSource });
      const res = await fetch("/api/push", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(sub.toJSON()) });
      if (!res.ok) throw new Error(`server answered ${res.status}`);
      setState("on");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setState("off");
    }
  }

  async function turnOff() {
    setState("busy");
    const reg = await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.getSubscription();
    if (sub) {
      await fetch("/api/push", { method: "DELETE", headers: { "content-type": "application/json" }, body: JSON.stringify({ endpoint: sub.endpoint }) });
      await sub.unsubscribe();
    }
    setState("off");
  }

  if (state === "unsupported")
    return (
      <p className="text-sm text-slate-500">
        {vapidKey
          ? "This browser can't receive notifications. On iPhone, add TransitIQ to your home screen first, then open it from there."
          : "Push notifications aren't set up on this server yet (VAPID keys)."}
      </p>
    );
  if (state === "denied")
    return <p className="text-sm text-amber-800">Notifications are blocked for this site. Allow them in your browser settings, then reload.</p>;
  return (
    <div className="space-y-1">
      {state === "on" ? (
        <button type="button" className="btn-secondary" onClick={turnOff}>
          <BellOff size={16} /> Turn off on this device
        </button>
      ) : (
        <button type="button" className="btn" onClick={turnOn} disabled={state !== "off"}>
          <Bell size={16} /> {state === "busy" ? "Turning on…" : "Turn on notifications on this device"}
        </button>
      )}
      {state === "on" && <p className="text-sm text-emerald-700">This device will get notifications.</p>}
      {error && <p className="text-sm text-amber-800">Couldn&rsquo;t turn on: {error}</p>}
    </div>
  );
}
