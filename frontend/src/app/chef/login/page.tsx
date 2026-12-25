'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Button, Form, InlineNotification, Stack, TextInput, Tile } from '@carbon/react';
import { useAuth } from '@/context/AuthContext';
import { ApiError } from '@/lib/api-client';

const chefLoginSchema = z.object({
  email: z.string().email('Enter a valid email address'),
  password: z.string().min(1, 'Password is required'),
});

export default function ChefLoginPage() {
  const router = useRouter();
  const { ready, user, isChef, chefLogin } = useAuth();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const form = useForm<z.infer<typeof chefLoginSchema>>({
    resolver: zodResolver(chefLoginSchema),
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

  const handleSubmit = async (values: z.infer<typeof chefLoginSchema>) => {
    setErrorMsg(null);
    setSubmitting(true);
    try {
      await chefLogin(values.email, values.password);
      router.push('/chef');
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Invalid chef email or password.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '2rem',
        background: 'var(--cds-background)',
      }}
    >
      <Tile style={{ width: '100%', maxWidth: '28rem', padding: '2rem' }}>
        <Stack gap={5}>
          <div>
            <p className="cds--type-label-01" style={{ color: 'var(--cds-text-secondary)' }}>
              Palate Kitchen Display System
            </p>
            <h1 className="cds--type-heading-04" style={{ marginTop: '0.25rem' }}>
              Chef Login
            </h1>
            <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)', marginTop: '0.5rem' }}>
              Sign in with your kitchen credentials to manage active food orders.
            </p>
          </div>

          {errorMsg && (
            <InlineNotification
              kind="error"
              lowContrast
              hideCloseButton
              title="Sign-in failed"
              subtitle={errorMsg}
            />
          )}

          <Form onSubmit={form.handleSubmit(handleSubmit)}>
            <Stack gap={4}>
              <TextInput
                id="chef-email"
                type="email"
                labelText="Chef Email"
                autoComplete="username"
                {...form.register('email')}
                invalid={!!form.formState.errors.email}
                invalidText={form.formState.errors.email?.message}
              />
              <TextInput
                id="chef-password"
                type="password"
                labelText="Password"
                autoComplete="current-password"
                {...form.register('password')}
                invalid={!!form.formState.errors.password}
                invalidText={form.formState.errors.password?.message}
              />
              <Button type="submit" disabled={submitting} style={{ width: '100%' }}>
                {submitting ? 'Signing in…' : 'Sign in to Kitchen'}
              </Button>
            </Stack>
          </Form>

          <div style={{ paddingTop: '0.5rem', borderTop: '1px solid var(--cds-border-subtle)', textAlign: 'center' }}>
            <a href="/login" className="cds--link" style={{ fontSize: '0.875rem' }}>
              Restaurant owner or manager? Go to Owner Login
            </a>
          </div>
        </Stack>
      </Tile>
    </div>
  );
}
