'use client';

import React, { useSyncExternalStore } from 'react';
import Link from 'next/link';
import { Button } from '@/components/ui/Button';

/**
 * Auth-aware homepage CTAs.
 * Signed-out owners go to Register first ("Add your restaurant" ->
 * /login?tab=register); signed-in owners go straight to their workspace.
 * Signed-in is detected from the same sessionStorage token AuthContext uses.
 * Until the client check runs we render size-matched placeholders so the
 * wrong CTA never flashes.
 */
const emptySubscribe = () => () => {};

function useSignedIn(): boolean | null {
  // null on the server / first paint (placeholder), real value after hydration.
  return useSyncExternalStore(
    emptySubscribe,
    () => {
      try {
        return !!sessionStorage.getItem('palate_access_token');
      } catch {
        return false;
      }
    },
    () => null
  );
}

export function HeaderAuthActions() {
  const signedIn = useSignedIn();
  if (signedIn === null) {
    return (
      <span aria-hidden className="flex items-center gap-3">
        <span className="h-5 w-14 rounded-full bg-oat" />
        <span className="hidden h-11 w-44 rounded-full bg-oat sm:inline-block" />
      </span>
    );
  }
  return (
    <>
      <Link
        href={signedIn ? '/dashboard' : '/login'}
        className="inline-flex min-h-11 items-center text-sm font-semibold hover:text-paprika"
      >
        {signedIn ? 'Open dashboard' : 'Sign in'}
      </Link>
      <span className="hidden sm:inline-flex">
        <Button href={signedIn ? '/dashboard/restaurants' : '/login?tab=register'}>
          Add your restaurant
        </Button>
      </span>
    </>
  );
}

export function AddRestaurantButton() {
  const signedIn = useSignedIn();
  if (signedIn === null) {
    return <span aria-hidden className="inline-block h-11 w-48 rounded-full bg-oat" />;
  }
  return (
    <Button href={signedIn ? '/dashboard/restaurants' : '/login?tab=register'}>
      Add your restaurant
    </Button>
  );
}
