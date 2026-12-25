'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import {
  Button,
  Form,
  InlineNotification,
  Stack,
  Tab,
  TabList,
  TabPanel,
  TabPanels,
  Tabs,
  TextInput,
  Tile,
} from '@carbon/react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { API_BASE_URL, ApiError } from '@/lib/api-client';

const loginSchema = z.object({
  email: z.string().email('Enter a valid email address'),
  password: z.string().min(6, 'Password must be at least 6 characters'),
});

const registerSchema = z.object({
  fullName: z.string().min(2, 'Enter your full name'),
  email: z.string().email('Enter a valid email address'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
});

const recoverSchema = z.object({
  email: z.string().email('Enter a valid email address'),
});

const devLoginSchema = z.object({
  email: z.string().email('Enter a valid email address'),
  fullName: z.string().optional(),
});

export default function LoginPage() {
  const router = useRouter();
  const { authMode, devLogin, liveLogin, liveSignUp, recoverPassword } = useAuth();
  const { notify } = useToast();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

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
      setErrorMsg(err instanceof ApiError ? err.message : 'Sign-in failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleRegister = async (values: z.infer<typeof registerSchema>) => {
    setErrorMsg(null);
    setInfoMsg(null);
    setSubmitting(true);
    try {
      await liveSignUp(values.email, values.password, values.fullName);
      setInfoMsg('Registration submitted. Check your inbox to verify your email address.');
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
    try {
      const redirectTo = `${window.location.origin}/dashboard`;
      const resp = await fetch(
        `${API_BASE_URL}/api/v1/auth/google-url?redirect_to=${encodeURIComponent(redirectTo)}`
      );
      const data = await resp.json();
      if (data.url) window.location.href = data.url;
    } catch {
      setErrorMsg('Google OAuth is not configured in this environment.');
    }
  };

  return (
    <div style={{ maxWidth: '32rem', margin: '4rem auto', padding: '0 1rem' }}>
      <Tile style={{ padding: '2rem' }}>
        <Stack gap={5}>
          <div>
            <h1 className="cds--type-productive-heading-04">Palate Restaurant Portal</h1>
            <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)', marginTop: '0.25rem' }}>
              Manage menus, review AI extractions, and publish live QR menus.
            </p>
          </div>

          {authMode?.mode === 'development' && (
            <InlineNotification
              kind="info"
              lowContrast
              hideCloseButton
              title="Development Auth Fixture"
              subtitle="Live Supabase Auth is not configured. Use Development Sign-In below for local testing."
            />
          )}

          {errorMsg && (
            <InlineNotification kind="error" title="Error" subtitle={errorMsg} onClose={() => setErrorMsg(null)} />
          )}
          {infoMsg && (
            <InlineNotification kind="success" title="Success" subtitle={infoMsg} onClose={() => setInfoMsg(null)} />
          )}

          {authMode?.mode === 'development' && (
            <Form onSubmit={devForm.handleSubmit(handleDevLogin)}>
              <Stack gap={4}>
                <TextInput
                  id="dev-email"
                  labelText="Development Email"
                  {...devForm.register('email')}
                  invalid={!!devForm.formState.errors.email}
                  invalidText={devForm.formState.errors.email?.message}
                />
                <TextInput
                  id="dev-fullname"
                  labelText="Display Name"
                  {...devForm.register('fullName')}
                />
                <Button type="submit" disabled={submitting} style={{ width: '100%' }}>
                  Sign in (Development Mode)
                </Button>
              </Stack>
            </Form>
          )}

          <Tabs>
            <TabList aria-label="Authentication options">
              <Tab>Sign In</Tab>
              <Tab>Register</Tab>
              <Tab>Recover</Tab>
            </TabList>
            <TabPanels>
              <TabPanel>
                <Form onSubmit={loginForm.handleSubmit(handleLiveLogin)}>
                  <Stack gap={4}>
                    <TextInput
                      id="login-email"
                      labelText="Email"
                      {...loginForm.register('email')}
                      invalid={!!loginForm.formState.errors.email}
                      invalidText={loginForm.formState.errors.email?.message}
                    />
                    <TextInput
                      id="login-password"
                      type="password"
                      labelText="Password"
                      {...loginForm.register('password')}
                      invalid={!!loginForm.formState.errors.password}
                      invalidText={loginForm.formState.errors.password?.message}
                    />
                    <Button type="submit" kind="primary" disabled={submitting || authMode?.mode === 'development'}>
                      Sign in with Email
                    </Button>
                    <Button
                      kind="tertiary"
                      type="button"
                      disabled={!authMode?.google_oauth_ready}
                      onClick={handleGoogleOAuth}
                    >
                      Continue with Google {authMode?.google_oauth_ready ? '' : '(Not Configured)'}
                    </Button>
                  </Stack>
                </Form>
              </TabPanel>

              <TabPanel>
                <Form onSubmit={registerForm.handleSubmit(handleRegister)}>
                  <Stack gap={4}>
                    <TextInput
                      id="reg-name"
                      labelText="Full Name"
                      {...registerForm.register('fullName')}
                      invalid={!!registerForm.formState.errors.fullName}
                      invalidText={registerForm.formState.errors.fullName?.message}
                    />
                    <TextInput
                      id="reg-email"
                      labelText="Email"
                      {...registerForm.register('email')}
                      invalid={!!registerForm.formState.errors.email}
                      invalidText={registerForm.formState.errors.email?.message}
                    />
                    <TextInput
                      id="reg-password"
                      type="password"
                      labelText="Password"
                      {...registerForm.register('password')}
                      invalid={!!registerForm.formState.errors.password}
                      invalidText={registerForm.formState.errors.password?.message}
                    />
                    <Button type="submit" disabled={submitting || authMode?.mode === 'development'}>
                      Create Account
                    </Button>
                  </Stack>
                </Form>
              </TabPanel>

              <TabPanel>
                <Form onSubmit={recoverForm.handleSubmit(handleRecover)}>
                  <Stack gap={4}>
                    <TextInput
                      id="rec-email"
                      labelText="Account Email"
                      {...recoverForm.register('email')}
                      invalid={!!recoverForm.formState.errors.email}
                      invalidText={recoverForm.formState.errors.email?.message}
                    />
                    <Button type="submit" disabled={submitting || authMode?.mode === 'development'}>
                      Send Recovery Email
                    </Button>
                  </Stack>
                </Form>
              </TabPanel>
            </TabPanels>
          </Tabs>
          <div style={{ paddingTop: '0.75rem', borderTop: '1px solid var(--cds-border-subtle)', textAlign: 'center' }}>
            <a
              href="/chef/login"
              className="cds--link"
              style={{ fontSize: '0.875rem' }}
            >
              Kitchen staff? Open Chef Login →
            </a>
          </div>
        </Stack>
      </Tile>
    </div>
  );
}
