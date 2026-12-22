/**
 * Sign-in with NextAuth (Auth.js for Next.js), JWT sessions, no user table (D-034).
 *
 * GitHub: free; set GITHUB_ID / GITHUB_SECRET from a GitHub OAuth app.
 * Demo:   a single demo account, only when DEMO_LOGIN_PASSWORD is set (local use and the
 *         Phase 12 demo). Off by default.
 * The user id saved with commutes is provider-qualified ("github:123", "demo:demo").
 */
import { timingSafeEqual } from "node:crypto";
import type { NextAuthOptions } from "next-auth";
import { getServerSession } from "next-auth";
import CredentialsProvider from "next-auth/providers/credentials";
import GitHubProvider from "next-auth/providers/github";

export function demoPasswordOk(given: string | undefined, expected = process.env.DEMO_LOGIN_PASSWORD) {
  if (!expected || !given) return false;
  const a = Buffer.from(given);
  const b = Buffer.from(expected);
  return a.length === b.length && timingSafeEqual(a, b);
}

function providers() {
  const list: NextAuthOptions["providers"] = [];
  if (process.env.GITHUB_ID && process.env.GITHUB_SECRET) {
    list.push(GitHubProvider({ clientId: process.env.GITHUB_ID, clientSecret: process.env.GITHUB_SECRET }));
  }
  if (process.env.DEMO_LOGIN_PASSWORD) {
    list.push(
      CredentialsProvider({
        id: "demo",
        name: "Demo account",
        credentials: { password: { label: "Demo password", type: "password" } },
        async authorize(credentials) {
          return demoPasswordOk(credentials?.password)
            ? { id: "demo", name: "Demo rider", email: null }
            : null;
        },
      }),
    );
  }
  return list;
}

export const authOptions: NextAuthOptions = {
  session: { strategy: "jwt" },
  providers: providers(),
  callbacks: {
    async jwt({ token, account }) {
      if (account) token.uid = `${account.provider}:${account.providerAccountId ?? token.sub}`;
      return token;
    },
    async session({ session, token }) {
      (session as { uid?: string }).uid = token.uid as string | undefined;
      return session;
    },
  },
};

export async function currentUserId(): Promise<string | null> {
  const session = await getServerSession(authOptions);
  return (session as { uid?: string } | null)?.uid ?? null;
}
