'use client';

import React, { useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { ArrowLeft, ChefHat, Lock } from 'lucide-react';
import { useAuth } from '@/context/AuthContext';
import { ApiError } from '@/lib/api-client';

const kitchenLoginSchema = z.object({
  email: z.string().email('Enter a valid work email.'),
  password: z.string().min(1, 'Password is required.'),
});

export default function ChefLoginPage() {
  const router = useRouter();
  const { ready, user, isChef, chefLogin } = useAuth();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const form = useForm<z.infer<typeof kitchenLoginSchema>>({
    resolver: zodResolver(kitchenLoginSchema),
    defaultValues: { email: '', password: '' },
  });

  useEffect(() => {
    if (!ready) return;
    if (user && isChef) {
      router.replace('/chef');
    } else if (user && !isChef) {
      router.replace('/dashboard');
    }
  }, [ready, user, isChef, router]);

  const handleSubmit = async (values: z.infer<typeof kitchenLoginSchema>) => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await chefLogin(values.email, values.password);
      router.push('/chef');
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : 'Invalid Kitchen Manager email or password.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="grid min-h-screen bg-porcelain font-sans text-espresso lg:grid-cols-2">
      {/* Brand panel — hidden on mobile */}
      <section className="relative hidden overflow-hidden lg:block" aria-hidden>
        <Image
          src="/images/chef1.jpg"
          alt=""
          fill
          priority
          className="object-cover"
          sizes="50vw"
        />
        <div className="absolute inset-0 bg-gradient-to-t from-espresso/90 via-espresso/35 to-transparent" />
        <div className="absolute inset-x-0 bottom-0 p-12 text-porcelain">
          <div className="mb-4 inline-flex items-center gap-2 rounded-full border border-porcelain/25 bg-espresso/50 px-3.5 py-1.5 text-xs font-bold uppercase tracking-[0.16em] text-oat backdrop-blur">
            <ChefHat className="h-3.5 w-3.5" aria-hidden />
            Kitchen Display System
          </div>
          <p className="font-display text-5xl font-semibold leading-tight">
            Focused on the pass.
            <br />
            Every order, live.
          </p>
          <p className="mt-4 max-w-md leading-7 text-porcelain/80">
            Track incoming table orders, item modifications, and prep statuses in real time —
            built exclusively for your restaurant&apos;s kitchen team.
          </p>
        </div>
      </section>

      <section className="flex items-center justify-center px-5 py-10 sm:px-8">
        <div className="w-full max-w-md">
          <Link href="/" className="inline-block leading-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso">
            <span className="font-display text-4xl font-semibold tracking-tight text-espresso">
              palate.
            </span>
            <span className="mt-1 block text-[10px] font-bold uppercase tracking-[0.22em] text-text-muted">
              Kitchen Display
            </span>
          </Link>

          <div className="mt-8">
            <span className="inline-flex items-center gap-2 rounded-full border border-herb/30 bg-herb/10 px-3 py-1 text-xs font-bold uppercase tracking-[0.12em] text-herb">
              <ChefHat className="h-3.5 w-3.5" aria-hidden />
              Kitchen Manager
            </span>
          </div>

          <h1 className="mt-4 font-display text-4xl font-semibold tracking-tight text-espresso">
            Kitchen Manager sign in
          </h1>
          <p className="mt-2 text-sm leading-6 text-text-muted">
            Sign in with the email and password provided by your restaurant manager.
          </p>

          {errorMsg && (
            <div
              role="alert"
              className="mt-6 rounded-2xl border border-paprika/40 bg-paprika/10 p-4 text-sm font-medium leading-6 text-paprika-dark"
            >
              {errorMsg}
            </div>
          )}

          <form
            onSubmit={form.handleSubmit(handleSubmit)}
            className="mt-6 space-y-4 rounded-3xl border border-border bg-surface p-6 shadow-xs"
            noValidate
          >
            <div>
              <label
                htmlFor="chef-email"
                className="mb-2 block text-sm font-semibold text-espresso"
              >
                Work email
              </label>
              <input
                id="chef-email"
                type="email"
                autoComplete="username"
                placeholder="kitchen@restaurant.in"
                aria-invalid={!!form.formState.errors.email}
                aria-describedby={form.formState.errors.email ? 'chef-email-error' : undefined}
                className={`min-h-12 w-full rounded-xl border bg-porcelain px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:outline-2 focus:outline-offset-1 ${
                  form.formState.errors.email
                    ? 'border-paprika focus:outline-paprika'
                    : 'border-border focus:border-paprika focus:outline-paprika/40'
                }`}
                {...form.register('email')}
              />
              {form.formState.errors.email && (
                <p
                  id="chef-email-error"
                  role="alert"
                  className="mt-2 text-sm font-medium text-paprika"
                >
                  {form.formState.errors.email.message}
                </p>
              )}
            </div>

            <div>
              <label
                htmlFor="chef-password"
                className="mb-2 block text-sm font-semibold text-espresso"
              >
                Password
              </label>
              <input
                id="chef-password"
                type="password"
                autoComplete="current-password"
                placeholder="Enter your kitchen password"
                aria-invalid={!!form.formState.errors.password}
                aria-describedby={
                  form.formState.errors.password ? 'chef-password-error' : undefined
                }
                className={`min-h-12 w-full rounded-xl border bg-porcelain px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:outline-2 focus:outline-offset-1 ${
                  form.formState.errors.password
                    ? 'border-paprika focus:outline-paprika'
                    : 'border-border focus:border-paprika focus:outline-paprika/40'
                }`}
                {...form.register('password')}
              />
              {form.formState.errors.password && (
                <p
                  id="chef-password-error"
                  role="alert"
                  className="mt-2 text-sm font-medium text-paprika"
                >
                  {form.formState.errors.password.message}
                </p>
              )}
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-paprika px-6 py-3 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:cursor-not-allowed disabled:opacity-50"
            >
              {submitting ? (
                <span
                  aria-hidden
                  className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white"
                />
              ) : (
                <Lock className="h-4 w-4" aria-hidden />
              )}
              {submitting ? 'Signing in…' : 'Sign in to Kitchen'}
            </button>
          </form>

          <p className="mt-6 flex items-start gap-2 rounded-2xl border border-border bg-oat/50 px-4 py-3 text-xs leading-5 text-text-muted">
            <Lock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-text-muted" aria-hidden />
            <span>
              Kitchen Manager accounts are scoped strictly to your restaurant&apos;s live orders
              and never display prices, totals, or billing data.
            </span>
          </p>

          <div className="mt-8 border-t border-border pt-6 text-center">
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 text-sm font-semibold text-espresso/85 transition hover:text-paprika"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden />
              Restaurant owner or manager? Owner / Manager sign in
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}
