'use client';

import React, { Suspense, useEffect, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useForm, type UseFormRegisterReturn } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { API_BASE_URL, ApiError } from '@/lib/api-client';

const loginSchema = z.object({
  email: z.string().email('Enter a valid work email.'),
  password: z.string().min(6, 'Password must be at least 6 characters.'),
});

const registerSchema = z.object({
  fullName: z.string().min(2, 'Enter your full name.'),
  email: z.string().email('Enter a valid work email.'),
  password: z.string().min(8, 'Use at least 8 characters.'),
});

const recoverSchema = z.object({
  email: z.string().email('Enter a valid work email.'),
});

const devLoginSchema = z.object({
  email: z.string().email('Enter a valid email address.'),
  fullName: z.string().optional(),
});

type Tab = 'signin' | 'register' | 'recover';

function Field({
  id,
  label,
  type = 'text',
  autoComplete,
  placeholder,
  error,
  registration,
}: {
  id: string;
  label: string;
  type?: string;
  autoComplete?: string;
  placeholder?: string;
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
        type={type}
        autoComplete={autoComplete}
        placeholder={placeholder}
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        className={`min-h-12 w-full rounded-xl border bg-surface px-4 py-3 text-base text-espresso placeholder:text-text-muted/70 focus:outline-2 focus:outline-offset-1 ${
          error
            ? 'border-paprika focus:outline-paprika'
            : 'border-border focus:border-paprika focus:outline-paprika/40'
        }`}
        {...registration}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="mt-2 text-sm font-medium text-paprika">
          {error}
        </p>
      )}
    </div>
  );
}

function SubmitButton({
  children,
  disabled,
  loading,
}: {
  children: React.ReactNode;
  disabled?: boolean;
  loading?: boolean;
}) {
  return (
    <button
      type="submit"
      disabled={disabled || loading}
      className="inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-paprika px-6 py-3 text-sm font-semibold text-white transition hover:bg-paprika-dark focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:cursor-not-allowed disabled:opacity-50"
    >
      {loading && (
        <span
          aria-hidden
          className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white"
        />
      )}
      {children}
    </button>
  );
}


function GoogleMark() {
  return (
    <svg aria-hidden viewBox="0 0 48 48" className="h-5 w-5 shrink-0">
      <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 8 3l5.7-5.7C34.3 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.6-.4-3.9z"/>
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 8 3l5.7-5.7C34.3 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/>
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/>
      <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C36.9 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z"/>
    </svg>
  );
}

function GoogleButton({ onClick, loading, disabled }: { onClick: () => void; loading?: boolean; disabled?: boolean }) {
  return (
    <>
      <div className="flex items-center gap-3" aria-hidden>
        <span className="h-px flex-1 bg-border" />
        <span className="text-xs font-semibold uppercase tracking-[0.14em] text-text-muted">or</span>
        <span className="h-px flex-1 bg-border" />
      </div>
      <button
        type="button"
        onClick={onClick}
        disabled={loading || disabled}
        className="inline-flex min-h-12 w-full items-center justify-center gap-3 rounded-full border border-espresso/30 bg-surface px-6 py-3 text-sm font-semibold transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso disabled:cursor-not-allowed disabled:opacity-50"
      >
        <GoogleMark />
        {loading ? 'Redirecting to Google…' : 'Continue with Google'}
      </button>
    </>
  );
}

function LoginPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const {
    authMode,
    accessToken,
    user,
    isChef,
    ready,
    authError,
    clearAuthError,
    devLogin,
    liveLogin,
    liveSignUp,
    recoverPassword,
  } = useAuth();
  const { notify } = useToast();
  const requestedTab = searchParams.get('tab');
  const [tab, setTab] = useState<Tab>(
    requestedTab === 'register' || requestedTab === 'recover' ? requestedTab : 'signin'
  );
  const [googleLoading, setGoogleLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [agreedToTerms, setAgreedToTerms] = useState(false);

  const loginForm = useForm<z.infer<typeof loginSchema>>({
    resolver: zodResolver(loginSchema),
  });
  const registerForm = useForm<z.infer<typeof registerSchema>>({
    resolver: zodResolver(registerSchema),
  });
  const recoverForm = useForm<z.infer<typeof recoverSchema>>({
    resolver: zodResolver(recoverSchema),
  });
  const devForm = useForm<z.infer<typeof devLoginSchema>>({
    resolver: zodResolver(devLoginSchema),
    defaultValues: { email: 'owner@cafestories.local', fullName: 'Cafe Stories Owner' },
  });

  const isDev = authMode?.mode === 'development';

  // Already signed in (including a just-completed Google OAuth return,
  // whose hash tokens AuthProvider consumes): go to the workspace.
  useEffect(() => {
    if (ready && accessToken && user) {
      router.replace(isChef ? '/chef' : '/dashboard');
    }
  }, [ready, accessToken, user, isChef, router]);


  const switchTab = (next: Tab) => {
    setTab(next);
    setErrorMsg(null);
    setInfoMsg(null);
    clearAuthError();
  };

  const handleDevLogin = async (values: z.infer<typeof devLoginSchema>) => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await devLogin(values.email, values.fullName);
      notify('success', 'Signed in (Development Mode)');
      router.push('/dashboard');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Development sign-in failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleLiveLogin = async (values: z.infer<typeof loginSchema>) => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await liveLogin(values.email, values.password);
      notify('success', 'Signed in');
      router.push('/dashboard');
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Incorrect email or password. Please try again.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (values: z.infer<typeof registerSchema>) => {
    setErrorMsg(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      const result = await liveSignUp(values.email, values.password, values.fullName);
      if (result.hasSession) {
        notify('success', 'Account created — welcome to Palate');
        router.push('/dashboard/restaurants');
        return;
      }
      // Sign up first, then sign in: verify email, land on Sign in prefilled.
      loginForm.setValue('email', values.email);
      setTab('signin');
      setInfoMsg(
        'Account created. Check your inbox to verify your email, then sign in below.'
      );
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Registration failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRecover = async (values: z.infer<typeof recoverSchema>) => {
    setErrorMsg(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      await recoverPassword(values.email);
      setInfoMsg('Password recovery instructions sent if an account exists.');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Recovery request failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleGoogleOAuth = async () => {
    setErrorMsg(null);
    setInfoMsg(null);
    // Only block when the backend has actually told us Google is not ready;
    // while auth mode is still loading, let the request decide (no
    // "(Not Configured)" flash).
    if (authMode && !authMode.google_oauth_ready && !isDev) {
      setErrorMsg(
        'Google sign-in is not available yet. Please sign in with your email and password.'
      );
      return;
    }
    setGoogleLoading(true);
    try {
      // Return to /login: AuthProvider consumes the hash tokens there and
      // this page then routes to /dashboard.
      const redirectTo = `${window.location.origin}/login`;
      const resp = await fetch(
        `${API_BASE_URL}/api/v1/auth/google-url?redirect_to=${encodeURIComponent(redirectTo)}`
      );
      if (!resp.ok) throw new Error(`google-url ${resp.status}`);
      const data = await resp.json();
      if (!data?.url) throw new Error('google-url missing url');
      window.location.href = data.url;
    } catch {
      setGoogleLoading(false);
      setErrorMsg(
        'Google sign-in could not start. Please try again, or sign in with your email and password.'
      );
    }
  };

  const headings: Record<Tab, { title: string; sub: string }> = {
    signin: { title: 'Welcome back', sub: 'Sign in to your restaurant workspace.' },
    register: { title: 'Add your restaurant', sub: 'Create your owner account to get started.' },
    recover: { title: 'Reset your password', sub: 'We’ll email you a recovery link.' },
  };

  return (
    <main className="grid min-h-screen bg-porcelain font-sans text-espresso lg:h-screen lg:grid-cols-2 lg:overflow-hidden">
      {/* Brand panel — hidden on mobile, per Figma 03c/02b */}
      <section className="relative hidden overflow-hidden lg:sticky lg:top-0 lg:block lg:h-screen" aria-hidden>
        <Image
          src="/images/interior1.jpg"
          alt=""
          fill
          priority
          className="object-cover"
          sizes="50vw"
        />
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

          <h1 className="mt-10 min-h-20 font-display text-4xl font-semibold leading-10 sm:min-h-10">{headings[tab].title}</h1>
          <p className="mt-2 min-h-14 leading-7 text-text-muted sm:min-h-7">{headings[tab].sub}</p>
          <p className="mt-1 text-xs font-semibold uppercase tracking-[0.18em] text-text-muted/80">
            Palate Restaurant Portal
          </p>

          <div
            role="tablist"
            aria-label="Authentication options"
            className="mt-8 grid grid-cols-3 rounded-full border border-border bg-oat/60 p-1"
          >
            {(
              [
                ['signin', 'Sign in'],
                ['register', 'Register'],
                ['recover', 'Recover'],
              ] as [Tab, string][]
            ).map(([value, label]) => (
              <button
                key={value}
                role="tab"
                aria-selected={tab === value}
                onClick={() => switchTab(value)}
                className={`min-h-11 rounded-full px-3 py-2 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-espresso ${
                  tab === value
                    ? 'bg-surface text-espresso shadow-sm'
                    : 'text-text-muted hover:text-espresso'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {isDev && (
            <div className="mt-6 rounded-card border border-marigold/60 bg-marigold/15 p-4 text-sm leading-6">
              <p className="font-bold">Development Auth Fixture</p>
              <p className="text-text-muted">
                Live Supabase Auth is not configured. Use Development Sign-In below for local
                testing.
              </p>
            </div>
          )}

          {(errorMsg || authError) && (
            <div
              role="alert"
              className="mt-6 rounded-card border border-paprika/50 bg-paprika/10 p-4 text-sm font-medium leading-6 text-paprika-dark"
            >
              {errorMsg || authError}
            </div>
          )}
          {infoMsg && (
            <div
              role="status"
              className="mt-6 rounded-card border border-herb/50 bg-herb/10 p-4 text-sm font-medium leading-6 text-herb"
            >
              {infoMsg}
            </div>
          )}

          {isDev && (
            <form
              onSubmit={devForm.handleSubmit(handleDevLogin)}
              className="mt-6 space-y-4 rounded-card border border-border bg-surface p-5"
            >
              <Field
                id="dev-email"
                label="Development Email"
                type="email"
                autoComplete="email"
                error={devForm.formState.errors.email?.message}
                registration={devForm.register('email')}
              />
              <Field
                id="dev-fullname"
                label="Display Name"
                autoComplete="name"
                registration={devForm.register('fullName')}
              />
              <SubmitButton loading={submitting}>
                {submitting ? 'Signing in…' : 'Sign in (Development Mode)'}
              </SubmitButton>
            </form>
          )}

          {tab === 'signin' && (
            <form onSubmit={loginForm.handleSubmit(handleLiveLogin)} className="mt-6 space-y-4">
              <Field
                id="login-email"
                label="Work email"
                type="email"
                autoComplete="email"
                placeholder="you@restaurant.in"
                error={loginForm.formState.errors.email?.message}
                registration={loginForm.register('email')}
              />
              <Field
                id="login-password"
                label="Password"
                type="password"
                autoComplete="current-password"
                placeholder="Your password"
                error={loginForm.formState.errors.password?.message}
                registration={loginForm.register('password')}
              />
              <div className="text-right">
                <button
                  type="button"
                  onClick={() => switchTab('recover')}
                  className="text-sm font-semibold text-paprika hover:text-paprika-dark"
                >
                  Forgot password?
                </button>
              </div>
              <SubmitButton disabled={isDev} loading={submitting}>
                {submitting ? 'Signing in…' : 'Sign in'}
              </SubmitButton>
              <GoogleButton onClick={handleGoogleOAuth} loading={googleLoading} />
              <p className="pt-2 text-center text-sm text-text-muted">
                New to Palate?{' '}
                <button
                  type="button"
                  onClick={() => switchTab('register')}
                  className="font-semibold text-paprika hover:text-paprika-dark"
                >
                  Add your restaurant
                </button>
              </p>
            </form>
          )}

          {tab === 'register' && (
            <form onSubmit={registerForm.handleSubmit(handleRegister)} className="mt-6 space-y-4">
              <Field
                id="reg-name"
                label="Full name"
                autoComplete="name"
                placeholder="Your name"
                error={registerForm.formState.errors.fullName?.message}
                registration={registerForm.register('fullName')}
              />
              <Field
                id="reg-email"
                label="Work email"
                type="email"
                autoComplete="email"
                placeholder="you@restaurant.in"
                error={registerForm.formState.errors.email?.message}
                registration={registerForm.register('email')}
              />
              <Field
                id="reg-password"
                label="Password"
                type="password"
                autoComplete="new-password"
                placeholder="At least 8 characters"
                error={registerForm.formState.errors.password?.message}
                registration={registerForm.register('password')}
              />
              <div>
                <label
                  htmlFor="reg-terms"
                  className="flex cursor-pointer items-start gap-3 text-sm leading-6 text-espresso"
                >
                  <input
                    id="reg-terms"
                    type="checkbox"
                    checked={agreedToTerms}
                    onChange={(e) => setAgreedToTerms(e.target.checked)}
                    aria-describedby="reg-terms-hint"
                    className="mt-1 h-4 w-4 shrink-0 accent-paprika"
                  />
                  <span>
                    I agree to the{' '}
                    <Link
                      href="/terms"
                      target="_blank"
                      className="font-semibold text-paprika hover:text-paprika-dark"
                    >
                      Terms
                    </Link>{' '}
                    and{' '}
                    <Link
                      href="/privacy"
                      target="_blank"
                      className="font-semibold text-paprika hover:text-paprika-dark"
                    >
                      Privacy Policy
                    </Link>
                    .
                  </span>
                </label>
                <p
                  id="reg-terms-hint"
                  aria-hidden={agreedToTerms}
                  className={`mt-2 min-h-8 pl-7 text-xs leading-4 text-text-muted ${
                    agreedToTerms ? 'invisible' : ''
                  }`}
                >
                  Please agree to continue — this covers email and Google sign-up.
                </p>
              </div>
              <SubmitButton disabled={isDev || !agreedToTerms} loading={submitting}>
                {submitting ? 'Creating account…' : 'Create account'}
              </SubmitButton>
              <GoogleButton onClick={handleGoogleOAuth} loading={googleLoading} disabled={!agreedToTerms} />
              <p className="pt-2 text-center text-sm text-text-muted">
                Already have an account?{' '}
                <button
                  type="button"
                  onClick={() => switchTab('signin')}
                  className="font-semibold text-paprika hover:text-paprika-dark"
                >
                  Sign in
                </button>
              </p>
            </form>
          )}

          {tab === 'recover' && (
            <form onSubmit={recoverForm.handleSubmit(handleRecover)} className="mt-6 space-y-4">
              <Field
                id="rec-email"
                label="Account email"
                type="email"
                autoComplete="email"
                placeholder="you@restaurant.in"
                error={recoverForm.formState.errors.email?.message}
                registration={recoverForm.register('email')}
              />
              <SubmitButton disabled={isDev} loading={submitting}>
                {submitting ? 'Sending…' : 'Send recovery email'}
              </SubmitButton>
              <p className="pt-2 text-center text-sm text-text-muted">
                Remembered it?{' '}
                <button
                  type="button"
                  onClick={() => switchTab('signin')}
                  className="font-semibold text-paprika hover:text-paprika-dark"
                >
                  Back to sign in
                </button>
              </p>
            </form>
          )}
          <p className="mt-10 text-center text-xs text-text-muted">
            Kitchen Manager?{' '}
            <Link href="/chef/login" className="font-semibold text-paprika hover:text-paprika-dark">
              Kitchen Manager sign in
            </Link>
            <span className="mx-2 text-border" aria-hidden>
              ·
            </span>
            <Link href="/privacy" className="font-medium hover:text-paprika">
              Privacy Policy
            </Link>
            <span className="mx-2 text-border" aria-hidden>
              ·
            </span>
            <Link href="/help" className="font-medium hover:text-paprika">
              Help Center
            </Link>
          </p>
        </div>
      </section>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginPageInner />
    </Suspense>
  );
}
