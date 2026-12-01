"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { Suspense } from "react";

import { Logo } from "@/components/shell";
import { Button, Card, ErrorBanner, Field, Input } from "@/components/ui";
import { errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";

function Inner() {
  const { login } = useAuth();
  const router = useRouter();
  const sp = useSearchParams();
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try { await login(email, password); router.replace(sp.get("next") || "/dashboard"); }
    catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-[calc(100vh-160px)] items-center justify-center px-4 py-10">
      <Card className="w-full max-w-sm p-6">
        <Logo />
        <h1 className="mt-5 text-xl font-semibold">Sign in</h1>
        <form className="mt-4 space-y-3" onSubmit={submit}>
          {error && <ErrorBanner message={error} />}
          <Field label="Email"><Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <Field label="Password"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <Button type="submit" className="w-full" loading={busy}>Sign in</Button>
        </form>
        <p className="mt-4 text-center text-sm text-muted-foreground">New here? <Link href="/signup" className="link">Create a free account</Link></p>
      </Card>
    </div>
  );
}

export default function LoginPage() {
  return <Suspense><Inner /></Suspense>;
}
