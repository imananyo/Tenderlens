"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import * as React from "react";

import { Logo } from "@/components/shell";
import { Button, Card, ErrorBanner, Field, Input } from "@/components/ui";
import { errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";

export default function SignupPage() {
  const { signup } = useAuth();
  const router = useRouter();
  const [form, setForm] = React.useState({ full_name: "", company_name: "", email: "", password: "" });
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try { await signup(form); router.replace("/settings?tab=company&welcome=1"); }
    catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  };
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));
  return (
    <div className="flex min-h-[calc(100vh-160px)] items-center justify-center px-4 py-10">
      <Card className="w-full max-w-md p-6">
        <Logo />
        <h1 className="mt-5 text-xl font-semibold">Create your free account</h1>
        <p className="mt-1 text-sm text-muted-foreground">Search, alerts and 2 AI analyses a month. No card needed.</p>
        <form className="mt-4 space-y-3" onSubmit={submit}>
          {error && <ErrorBanner message={error} />}
          <Field label="Your name"><Input required value={form.full_name} onChange={set("full_name")} autoComplete="name" /></Field>
          <Field label="Company"><Input value={form.company_name} onChange={set("company_name")} autoComplete="organization" /></Field>
          <Field label="Work email"><Input type="email" required value={form.email} onChange={set("email")} autoComplete="email" /></Field>
          <Field label="Password" hint="At least 8 characters with letters and numbers."><Input type="password" required minLength={8} value={form.password} onChange={set("password")} autoComplete="new-password" /></Field>
          <Button type="submit" className="w-full" loading={busy}>Create account</Button>
        </form>
        <p className="mt-4 text-center text-sm text-muted-foreground">Already registered? <Link href="/login" className="link">Sign in</Link></p>
      </Card>
    </div>
  );
}
