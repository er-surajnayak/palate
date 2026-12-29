'use client';

import React, { useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useForm, type UseFormRegisterReturn } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { CheckCircle2, KeyRound, Link2Off } from 'lucide-react';
import { getSupabaseClient } from '@/lib/supabase';

// Landing page for Supabase auth email links.
// Recovery:  /reset-password#access_token=…&refresh_token=…&type=recovery
// Signup:    /reset-password#access_token=…&refresh_token=…&type=signup
// PKCE code: /reset-password?code=…
// Expired:   #error=access_denied&error_code=otp_expired&error_description=…
// AuthProvider deliberately does not consume the hash on this route.

const schema = z
  .object({
    password: z.string().min(8, 'Use at least 8 characters.'),
    confirm: z.string().min(8, 'Use at least 8 characters.'),
  })
  .refine((v) => v.password === v.confirm, {
    message: 'Passwords do not match.',
    path: ['confirm'],
  });

type State = 'checking' | 'ready' | 'confirmed' | 'invalid' | 'done';

function Field({
  id,
  label,
  error,
  registration,
}: {
  id: string;
  label: string;
  error?: string;
  registration: UseFormRegisterReturn;
}) {
  return (
    <div>
      <label htmlFor={id} className="mb-2 block text-sm font-semibold text-espresso">
        {label}
      </label>
      <input
        id={id}
        type="password"
        autoComplete="new-password"
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        className={`min-h-12 w-full rounded-xl border bg-surface px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:outline-2 focus:outline-offset-1 ${
          error ? 'border-paprika focus:outline-paprika' : 'border-border focus:outline-espresso'
        }`}
        {...registration}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-1.5 text-sm font-medium text-paprika-dark">
          {error}
        </p>
      )}
    </div>
  );
}

export default function ResetPasswordPage() {
  const router = useRouter();
  const [state, setState] = useState<State>('checking');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const form = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });

  useEffect(() => {
    let active = true;
    (async () => {
      // Read the hash before creating the Supabase client (its
      // detectSessionInUrl would otherwise consume/clean it first).
      const hash = new URLSearchParams(window.location.hash.slice(1));
      const query = new URLSearchParams(window.location.search);
      const type = hash.get('type') || query.get('type');
      const access = hash.get('access_token');
      const refresh = hash.get('refresh_token');
      const code = query.get('code');
      const linkError = hash.get('error_description') || hash.get('error');

      const supabase = getSupabaseClient();
      if (!supabase || linkError || (!access && !code)) {
        if (active) setState('invalid');
        return;
      }
      try {
        const { error } = code
          ? await supabase.auth.exchangeCodeForSession(code)
          : await supabase.auth.setSession({
              access_token: access as string,
              refresh_token: refresh ?? '',
            });
        if (error) throw error;
      } catch {
        if (active) setState('invalid');
        return;
      }
      // Tokens are now in the Supabase session; keep them out of the URL.
      window.history.replaceState(null, '', window.location.pathname);
      if (!active) return;
      setState(type === 'signup' ? 'confirmed' : 'ready');
    })();
    return () => {
      active = false;
    };
  }, []);

  const onSubmit = async (values: z.infer<typeof schema>) => {
    const supabase = getSupabaseClient();
    if (!supabase) {
      setState('invalid');
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
    const { error } = await supabase.auth.updateUser({ password: values.password });
    setSubmitting(false);
    if (error) {
      setErrorMsg(
        /expired|invalid|session/i.test(error.message)
          ? 'This recovery link has expired. Request a new one and try again.'
          : 'Could not update your password. Please try again.'
      );
      return;
    }
    await supabase.auth.signOut().catch(() => undefined);
    setState('done');
    setTimeout(() => router.replace('/login?tab=signin'), 1600);
  };

  const headings: Record<State, { title: string; sub: string }> = {
    checking: { title: 'Checking your link', sub: 'One moment while we verify this recovery link.' },
    ready: { title: 'Set a new password', sub: 'Choose a new password for your Palate account.' },
    confirmed: { title: 'Email confirmed', sub: 'Your account is verified. Sign in to add your restaurant.' },
    invalid: {
      title: 'This link has expired',
      sub: 'Recovery links are single-use and time-limited. Request a fresh one.',
    },
    done: { title: 'Password updated', sub: 'Sign in with your new password.' },
  };

  return (
    <main className="grid min-h-screen bg-porcelain font-sans text-espresso lg:h-screen lg:grid-cols-2 lg:overflow-hidden">
      <section className="relative hidden overflow-hidden lg:sticky lg:top-0 lg:block lg:h-screen" aria-hidden>
        <Image src="/images/interior1.jpg" alt="" fill priority className="object-cover" sizes="50vw" />
        <div className="absolute inset-0 bg-gradient-to-t from-espresso/85 via-espresso/25 to-transparent" />
        <div className="absolute inset-x-0 bottom-0 p-12 text-porcelain">
          <p className="font-display text-5xl font-semibold leading-tight">
            Your guests just talk.
            <br />
            Palate takes the order.
          </p>
          <p className="mt-4 max-w-md leading-7 text-porcelain/80">
            Conversational QR ordering for restaurants — guests say what they want, the way they
            talk to an LLM.
          </p>
          <p className="mt-6 text-xs font-bold uppercase tracking-[0.22em] text-marigold">
            A NayakLabs product · @nayaklabs.si
          </p>
        </div>
      </section>

      <section className="flex justify-center px-5 py-10 sm:px-8 lg:h-screen lg:overflow-y-auto lg:py-14">
        <div className="w-full max-w-md md:max-w-lg">
          <Link href="/" className="inline-block leading-none">
            <span className="font-display text-4xl font-semibold">palate.</span>
            <span className="mt-1 block text-[10px] font-bold tracking-[0.22em] text-text-muted">
              A NAYAKLABS PRODUCT
            </span>
          </Link>

          <h1 className="mt-10 font-display text-4xl font-semibold leading-10">{headings[state].title}</h1>
          <p className="mt-2 leading-7 text-text-muted">{headings[state].sub}</p>
          <p className="mt-1 text-xs font-semibold uppercase tracking-[0.18em] text-text-muted/80">
            Palate Restaurant Portal
          </p>

          {errorMsg && (
            <div
              role="alert"
              className="mt-6 rounded-card border border-paprika/50 bg-paprika/10 p-4 text-sm font-medium leading-6 text-paprika-dark"
            >
              {errorMsg}
            </div>
          )}

          {state === 'checking' && (
            <p role="status" className="mt-8 text-sm font-medium text-text-muted">
              Verifying…
            </p>
          )}

          {state === 'ready' && (
            <form onSubmit={form.handleSubmit(onSubmit)} className="mt-8 space-y-4">
              <Field
                id="new-password"
                label="New password"
                error={form.formState.errors.password?.message}
                registration={form.register('password')}
              />
              <Field
                id="confirm-password"
                label="Confirm new password"
                error={form.formState.errors.confirm?.message}
                registration={form.register('confirm')}
              />
              <button
                type="submit"
                disabled={submitting}
                className="flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-paprika px-5 py-3 text-sm font-bold text-porcelain transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-espresso disabled:opacity-60"
              >
                <KeyRound className="h-4 w-4" aria-hidden />
                {submitting ? 'Updating…' : 'Update password'}
              </button>
            </form>
          )}

          {state === 'invalid' && (
            <div className="mt-8 space-y-4">
              <div className="flex items-start gap-3 rounded-card border border-border bg-surface p-4 text-sm leading-6 text-text-muted">
                <Link2Off className="mt-0.5 h-5 w-5 shrink-0 text-paprika" aria-hidden />
                <p>If you already used this link, your password may already be changed — try signing in.</p>
              </div>
              <Link
                href="/login?tab=recover"
                className="flex min-h-12 w-full items-center justify-center rounded-full bg-paprika px-5 py-3 text-sm font-bold text-porcelain transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-espresso"
              >
                Request a new recovery link
              </Link>
              <Link
                href="/login?tab=signin"
                className="block text-center text-sm font-semibold text-espresso underline-offset-4 hover:underline"
              >
                Back to sign in
              </Link>
            </div>
          )}

          {(state === 'done' || state === 'confirmed') && (
            <div className="mt-8 space-y-4">
              <div
                role="status"
                className="flex items-start gap-3 rounded-card border border-herb/50 bg-herb/10 p-4 text-sm font-medium leading-6 text-herb"
              >
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0" aria-hidden />
                <p>{state === 'done' ? 'Password updated. Taking you to sign in…' : 'Email confirmed.'}</p>
              </div>
              <Link
                href="/login?tab=signin"
                className="flex min-h-12 w-full items-center justify-center rounded-full bg-paprika px-5 py-3 text-sm font-bold text-porcelain transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-espresso"
              >
                Sign in
              </Link>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
