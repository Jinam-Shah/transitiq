"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { currentUserId } from "@/lib/auth";
import { addCommute, commuteSchema, deleteAllCommutes, deleteCommute } from "@/lib/commutes";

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
