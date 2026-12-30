'use client';

/**
 * A3 wiring: real subscription backend (Slice A2 + agent credits).
 *   GET   /api/v1/plans
 *   GET   /api/v1/subscription
 *   PATCH /api/v1/subscription/plan   (expected_version + Idempotency-Key)
 *   GET   /api/v1/subscription/events
 *   GET   /api/v1/restaurants/{id}/entitlements  (use-entitlements.ts)
 *   GET   /api/v1/restaurants/{id}/agent/credits
 * Shapes come from generated OpenAPI types; nothing is invented here.
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { apiFetch, type ApiSchemas } from '@/lib/api-client';

export type PlanCatalog = ApiSchemas['PlanCatalogResponse'];
export type PlanCatalogEntry = ApiSchemas['PlanCatalogEntryResponse'];
export type SubscriptionSummary = ApiSchemas['SubscriptionSummaryResponse'];
export type SubscriptionEvents = ApiSchemas['SubscriptionEventListResponse'];
export type AgentCredits = ApiSchemas['AgentCreditsResponse'];

export function usePlanCatalog() {
  return useQuery({
    queryKey: ['plan-catalog'],
    staleTime: 5 * 60_000,
    queryFn: ({ signal }) => apiFetch<PlanCatalog>('/api/v1/plans', { signal }),
  });
}

export function useSubscription() {
  return useQuery({
    queryKey: ['subscription'],
    queryFn: ({ signal }) => apiFetch<SubscriptionSummary>('/api/v1/subscription', { signal }),
  });
}

export function useSubscriptionEvents() {
  return useQuery({
    queryKey: ['subscription-events'],
    queryFn: ({ signal }) =>
      apiFetch<SubscriptionEvents>('/api/v1/subscription/events?limit=10', { signal }),
  });
}

export function useAgentCredits(restaurantId: string | null | undefined) {
  return useQuery({
    queryKey: ['agent-credits', restaurantId],
    enabled: Boolean(restaurantId),
    retry: false,
    queryFn: ({ signal }) =>
      apiFetch<AgentCredits>(`/api/v1/restaurants/${restaurantId}/agent/credits`, { signal }),
  });
}

export function useChangePlan() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { planCode: string; expectedVersion: number }) =>
      apiFetch<SubscriptionSummary>('/api/v1/subscription/plan', {
        method: 'PATCH',
        headers: { 'Idempotency-Key': crypto.randomUUID() },
        body: JSON.stringify({
          plan_code: input.planCode,
          expected_version: input.expectedVersion,
        }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(['subscription'], data);
      void queryClient.invalidateQueries({ queryKey: ['subscription-events'] });
      void queryClient.invalidateQueries({ queryKey: ['restaurant-entitlements'] });
      void queryClient.invalidateQueries({ queryKey: ['agent-credits'] });
    },
  });
}
