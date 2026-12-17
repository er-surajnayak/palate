/* eslint-disable @next/next/no-img-element */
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
  Modal,
  Stack,
  Tag,
  TextInput,
  Tile,
} from '@carbon/react';
import { Add, ArrowRight, Location, QrCode, Restaurant as RestaurantIcon } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { API_BASE_URL, ApiError, apiFetch, type RestaurantResponse } from '@/lib/api-client';

const createRestaurantSchema = z.object({
  name: z.string().min(2, 'Restaurant name is required'),
  slug: z
    .string()
    .min(2, 'Slug is required')
    .regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, 'Use lowercase letters, numbers, and hyphens only'),
  currency: z.string().length(3, 'Use 3-letter ISO currency (e.g. INR)'),
  city: z.string().optional(),
  country: z.string().optional(),
});

function formatLocation(r: RestaurantResponse): string {
  const parts = [r.city, r.country].filter(Boolean);
  if (parts.length > 0) return parts.join(', ');
  if (r.address) return r.address;
  return 'Location not set';
}

function publicationTag(status: string): { label: string; type: 'green' | 'warm-gray' | 'gray' } {
  if (status === 'published') return { label: 'Published', type: 'green' };
  if (status === 'draft') return { label: 'Draft Only', type: 'warm-gray' };
  return { label: 'No Menu', type: 'gray' };
}

export default function RestaurantSelectionPage() {
  const router = useRouter();
  const { restaurants, activeRestaurant, setActiveRestaurantId, refreshWorkspaces } = useAuth();
  const { notify } = useToast();
  const [modalOpen, setModalOpen] = useState(false);

  const form = useForm<z.infer<typeof createRestaurantSchema>>({
    resolver: zodResolver(createRestaurantSchema),
    defaultValues: { name: '', slug: '', currency: 'INR', city: '', country: '' },
  });

  const handleCreate = form.handleSubmit(async (values) => {
    try {
      const created = await apiFetch<RestaurantResponse>('/api/v1/restaurants', {
        method: 'POST',
        body: JSON.stringify({
          name: values.name.trim(),
          slug: values.slug.trim(),
          currency: values.currency.trim().toUpperCase(),
          city: values.city?.trim() || null,
          country: values.country?.trim() || null,
        }),
      });
      await refreshWorkspaces();
      setActiveRestaurantId(created.id);
      setModalOpen(false);
      form.reset();
      notify('success', `Restaurant "${created.name}" created`);
      router.push('/dashboard');
    } catch (err) {
      notify(
        'error',
        'Could not create restaurant',
        err instanceof ApiError ? err.message : undefined
      );
    }
  });

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">Your Restaurants</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Select a restaurant to open its dedicated workspace, or add a new property.
          </p>
        </div>
        <Button renderIcon={Add} onClick={() => setModalOpen(true)}>
          Add Restaurant
        </Button>
      </div>

      {restaurants.length === 0 ? (
        <Tile style={{ padding: '2.5rem', textAlign: 'center' }}>
          <Stack gap={4}>
            <h2 className="cds--type-productive-heading-03">No restaurants yet</h2>
            <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
              Create your first restaurant to manage menus, dining tables, and permanent QR codes.
            </p>
            <div>
              <Button renderIcon={Add} onClick={() => setModalOpen(true)}>
                Create Your First Restaurant
              </Button>
            </div>
          </Stack>
        </Tile>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))',
            gap: '1rem',
          }}
        >
          {restaurants.map((r) => {
            const isSelected = activeRestaurant?.id === r.id;
            const pub = publicationTag(r.menu_publication_status ?? 'none');
            return (
              <Tile
                key={r.id}
                style={{
                  padding: '1.25rem',
                  border: isSelected
                    ? '2px solid var(--cds-border-interactive)'
                    : '1px solid var(--cds-border-subtle)',
                  display: 'flex',
                  flexDirection: 'column',
                  justifyContent: 'space-between',
                  gap: '1rem',
                }}
              >
                <Stack gap={3}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    {r.logo_url ? (
                      <img
                        src={`${API_BASE_URL}${r.logo_url}`}
                        alt={`${r.name} logo`}
                        style={{
                          width: '3rem',
                          height: '3rem',
                          borderRadius: '6px',
                          objectFit: 'cover',
                          border: '1px solid var(--cds-border-subtle)',
                        }}
                      />
                    ) : (
                      <div
                        style={{
                          width: '3rem',
                          height: '3rem',
                          borderRadius: '6px',
                          background: 'var(--cds-layer-accent-01)',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'center',
                          fontWeight: 600,
                          fontSize: '1.1rem',
                        }}
                      >
                        {r.name.slice(0, 2).toUpperCase()}
                      </div>
                    )}
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <h2
                        className="cds--type-productive-heading-02"
                        style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                      >
                        {r.name}
                      </h2>
                      <p
                        className="cds--type-caption-01"
                        style={{ color: 'var(--cds-text-secondary)', display: 'flex', alignItems: 'center', gap: '0.25rem' }}
                      >
                        <Location size={14} /> {formatLocation(r)}
                      </p>
                    </div>
                  </div>

                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem' }}>
                    <Tag size="sm" type={r.status === 'active' ? 'teal' : 'red'}>
                      {r.status}
                    </Tag>
                    <Tag size="sm" type={pub.type}>
                      {pub.label}
                    </Tag>
                    {r.role && (
                      <Tag size="sm" type="blue">
                        {r.role.toUpperCase()}
                      </Tag>
                    )}
                  </div>

                  <div
                    style={{
                      display: 'grid',
                      gridTemplateColumns: 'repeat(3, 1fr)',
                      gap: '0.5rem',
                      paddingTop: '0.5rem',
                      borderTop: '1px solid var(--cds-border-subtle)',
                    }}
                  >
                    <div>
                      <div className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                        Menu Items
                      </div>
                      <div className="cds--type-productive-heading-02" style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                        <RestaurantIcon size={16} /> {r.menu_item_count ?? 0}
                      </div>
                    </div>
                    <div>
                      <div className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                        Tables
                      </div>
                      <div className="cds--type-productive-heading-02">{r.table_count ?? 0}</div>
                    </div>
                    <div>
                      <div className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                        Active QRs
                      </div>
                      <div className="cds--type-productive-heading-02" style={{ display: 'flex', alignItems: 'center', gap: '0.25rem' }}>
                        <QrCode size={16} /> {r.active_qr_count ?? 0}
                      </div>
                    </div>
                  </div>
                </Stack>

                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', paddingTop: '0.25rem' }}>
                  <span className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                    /{r.slug}
                  </span>
                  <Button
                    size="sm"
                    kind={isSelected ? 'secondary' : 'primary'}
                    renderIcon={ArrowRight}
                    onClick={() => {
                      setActiveRestaurantId(r.id);
                      router.push('/dashboard');
                    }}
                  >
                    {isSelected ? 'Open Workspace' : 'Select Restaurant'}
                  </Button>
                </div>
              </Tile>
            );
          })}
        </div>
      )}

      {restaurants.length > 0 && (
        <div style={{ marginTop: '1.5rem' }}>
          <InlineNotification
            kind="info"
            lowContrast
            hideCloseButton
            title="Independent Tenant Workspaces"
            subtitle="Each restaurant maintains isolated menus, dining tables, permanent QR codes, and engagement analytics."
          />
        </div>
      )}

      <Modal
        open={modalOpen}
        modalHeading="Add Restaurant"
        primaryButtonText="Create Restaurant"
        secondaryButtonText="Cancel"
        onRequestClose={() => setModalOpen(false)}
        onRequestSubmit={handleCreate}
      >
        <Form onSubmit={handleCreate}>
          <Stack gap={4}>
            <TextInput
              id="portfolio-rest-name"
              labelText="Restaurant Name"
              placeholder="e.g. Saffron Courtyard"
              {...form.register('name')}
              invalid={Boolean(form.formState.errors.name)}
              invalidText={form.formState.errors.name?.message}
            />
            <TextInput
              id="portfolio-rest-slug"
              labelText="URL Slug"
              placeholder="e.g. saffron-courtyard"
              {...form.register('slug')}
              invalid={Boolean(form.formState.errors.slug)}
              invalidText={form.formState.errors.slug?.message}
            />
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.75rem' }}>
              <TextInput
                id="portfolio-rest-city"
                labelText="City (optional)"
                placeholder="Bengaluru"
                {...form.register('city')}
              />
              <TextInput
                id="portfolio-rest-country"
                labelText="Country (optional)"
                placeholder="India"
                {...form.register('country')}
              />
            </div>
            <TextInput
              id="portfolio-rest-currency"
              labelText="Currency (3-letter ISO)"
              {...form.register('currency')}
              invalid={Boolean(form.formState.errors.currency)}
              invalidText={form.formState.errors.currency?.message}
            />
          </Stack>
        </Form>
      </Modal>
    </div>
  );
}
