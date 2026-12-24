"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { currentUserId } from "@/lib/auth";
import { addCommute, commuteSchema, deleteAllCommutes, deleteCommute, setTripGuard } from "@/lib/commutes";
import { saveSettings, sendTest, settingsSchema } from "@/lib/guard";

async function requireUser(): Promise<string> {
  const uid = await currentUserId();
  if (!uid) redirect("/api/auth/signin?callbackUrl=/commutes");
  return uid;
}

export async function saveCommute(form: FormData) {
  const uid = await requireUser();
  const parsed = commuteSchema.safeParse({
    label: form.get("label"),
    origin: form.get("origin"),
    destination: form.get("destination"),
    arrive_by: form.get("arrive_by"),
    days: form.getAll("days"),
    walk_to_minutes: form.get("walk_to_minutes") || 0,
    walk_from_minutes: form.get("walk_from_minutes") || 0,
    confidence: form.get("confidence") || 0.9,
  });
  if (!parsed.success) redirect("/commutes?error=invalid");
  if (parsed.data.origin === parsed.data.destination) redirect("/commutes?error=same-station");
  try {
    await addCommute(uid, parsed.data);
  } catch {
    redirect("/commutes?error=full");
  }
  revalidatePath("/commutes");
  redirect("/commutes");
}

export async function removeCommute(form: FormData) {
  const uid = await requireUser();
  await deleteCommute(uid, String(form.get("id")));
  revalidatePath("/commutes");
}

export async function removeAllCommutes() {
  const uid = await requireUser();
  await deleteAllCommutes(uid);
  revalidatePath("/commutes");
}

export async function toggleTripGuard(form: FormData) {
  const uid = await requireUser();
  await setTripGuard(uid, String(form.get("id")), form.get("on") === "true");
  revalidatePath("/commutes");
}

export async function saveGuardSettings(form: FormData) {
  const uid = await requireUser();
  const parsed = settingsSchema.safeParse({
    email: String(form.get("email") ?? ""),
    email_weekly: form.get("email_weekly") === "on",
    email_alerts: form.get("email_alerts") === "on",
    push_alerts: form.get("push_alerts") === "on",
    quiet_start: form.get("quiet_start"),
    quiet_end: form.get("quiet_end"),
  });
  if (!parsed.success) redirect("/commutes?error=guard#guard");
  if ((parsed.data.email_weekly || parsed.data.email_alerts) && !parsed.data.email) redirect("/commutes?error=guard-email#guard");
  await saveSettings(uid, parsed.data);
  revalidatePath("/commutes");
  redirect("/commutes?saved=guard#guard");
}

export async function sendGuardTest() {
  const uid = await requireUser();
  const result = await sendTest(uid);
  const summary = Object.entries(result)
    .map(([k, v]) => `${k}: ${v}`)
    .join("; ");
  redirect(`/commutes?test=${encodeURIComponent(summary)}#guard`);
}
