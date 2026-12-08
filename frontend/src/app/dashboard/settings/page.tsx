'use client';

import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  Button,
  InlineNotification,
  Stack,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  TextInput,
  Tile,
} from '@carbon/react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { apiFetch, ApiError, type MembershipResponse } from '@/lib/api-client';

export default function RestaurantSettingsPage() {
  const { activeRestaurant, canManageSettings, refreshWorkspaces } = useAuth();
  const { notify } = useToast();

  const [nameOverride, setNameOverride] = useState<string | null>(null);
  const [currencyOverride, setCurrencyOverride] = useState<string | null>(null);
  const [timezoneOverride, setTimezoneOverride] = useState<string | null>(null);

  const name = nameOverride ?? activeRestaurant?.name ?? '';
  const currency = currencyOverride ?? activeRestaurant?.currency ?? 'INR';
  const timezone = timezoneOverride ?? activeRestaurant?.timezone ?? 'Asia/Kolkata';

  const membersQuery = useQuery({
    queryKey: ['memberships', activeRestaurant?.id],
    enabled: Boolean(activeRestaurant?.id && canManageSettings),
    queryFn: ({ signal }) =>
      apiFetch<MembershipResponse[]>(`/api/v1/restaurants/${activeRestaurant?.id}/memberships`, {
        signal,
      }),
  });

  if (!canManageSettings) {
    return (
      <InlineNotification
        kind="warning"
        lowContrast
        hideCloseButton
        title="Owner Role Required"
        subtitle="Only restaurant Owners can modify restaurant settings."
      />
    );
  }

  const handleSave = async () => {
    if (!activeRestaurant) return;
    try {
      await apiFetch(`/api/v1/restaurants/${activeRestaurant.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ name, currency, timezone }),
      });
      await refreshWorkspaces();
      notify('success', 'Restaurant settings updated');
    } catch (err) {
      notify('error', 'Failed to update settings', err instanceof ApiError ? err.message : undefined);
    }
  };

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Restaurant Settings</h1>
        </div>
      </div>

      <div className="palate-two-col">
        <Tile style={{ padding: '1.5rem' }}>
          <Stack gap={4}>
            <h2 className="cds--type-productive-heading-02">General Details</h2>
            <TextInput id="set-name" labelText="Restaurant Name" value={name} onChange={(e) => setNameOverride(e.target.value)} />
            <TextInput id="set-currency" labelText="Currency" value={currency} onChange={(e) => setCurrencyOverride(e.target.value)} />
            <TextInput id="set-tz" labelText="Timezone" value={timezone} onChange={(e) => setTimezoneOverride(e.target.value)} />
            <div>
              <Button onClick={handleSave}>Save Settings</Button>
            </div>
          </Stack>
        </Tile>

        <Tile style={{ padding: '1.5rem' }}>
          <Stack gap={4}>
            <h2 className="cds--type-productive-heading-02">Team Memberships</h2>
            <StructuredListWrapper isCondensed>
              <StructuredListHead>
                <StructuredListRow head>
                  <StructuredListCell head>Email</StructuredListCell>
                  <StructuredListCell head>Role</StructuredListCell>
                </StructuredListRow>
              </StructuredListHead>
              <StructuredListBody>
                {(membersQuery.data ?? []).map((m) => (
                  <StructuredListRow key={m.id}>
                    <StructuredListCell>{m.email ?? m.user_id}</StructuredListCell>
                    <StructuredListCell>
                      <Tag size="sm" type="blue">{m.role}</Tag>
                    </StructuredListCell>
                  </StructuredListRow>
                ))}
              </StructuredListBody>
            </StructuredListWrapper>
          </Stack>
        </Tile>
      </div>
    </div>
  );
}
