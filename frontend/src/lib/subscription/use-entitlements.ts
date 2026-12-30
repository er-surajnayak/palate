'use client';

/**
 * Real A2 entitlements for the active restaurant
 * (GET /restaurants/{id}/entitlements). Premium UI (locked features, agent
 * credits) reads this; the backend enforces regardless of what the UI shows.
 * Malformed payloads degrade to `null` (labelled fallback), never crash a page.
 */

import { useQuery } from '@tanstack/react-query';
import { apiFetch, type ApiSchemas } from '@/lib/api-client';

export type RestaurantEntitlements = ApiSchemas['RestaurantEntitlementsResponse'];

function isEntitlements(value: unknown): value is RestaurantEntitlements {
  if (!value || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return (
    typeof v.plan_code === 'string' &&
    !!v.entitlements &&
    typeof v.entitlements === 'object' &&
    !Array.isArray(v.entitlements)
  );
}

export function useRestaurantEntitlements(restaurantId: string | null | undefined) {
  const query = useQuery({
    queryKey: ['restaurant-entitlements', restaurantId],
    enabled: Boolean(restaurantId),
    staleTime: 60_000,
    queryFn: async ({ signal }) => {
      const data = await apiFetch<unknown>(
        `/api/v1/restaurants/${restaurantId}/entitlements`,
        { signal }
      );
      return isEntitlements(data) ? data : null;
    },
  });
  return {
    entitlements: query.data ?? null,
    planCode: query.data?.plan_code ?? null,
    isLoading: query.isLoading,
    isError: query.isError || (query.isSuccess && query.data === null),
    /** Boolean feature flag; null when plan state is unknown (fallback). */
    hasFeature: (key: string): boolean | null => {
      const value = query.data?.entitlements?.[key];
      return typeof value === 'boolean' ? value : null;
    },
  };
}
