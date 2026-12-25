'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import {
  Button,
  Form,
  Modal,
  SkeletonText,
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
import { Add, Compare, DocumentImport, Launch, Restaurant } from '@carbon/icons-react';
import { CurrentOrdersPanel } from '@/components/CurrentOrdersPanel';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type AuditLogResponse,
  type ChangeSetRecordResponse,
  type IngestionJobResponse,
  type RevisionDetailResponse,
  type RevisionSummaryResponse,
} from '@/lib/api-client';

const createRestaurantSchema = z.object({
  name: z.string().min(2, 'Restaurant name is required'),
  slug: z
    .string()
    .min(2, 'Slug is required')
    .regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, 'Use lowercase letters, numbers, and hyphens only'),
  currency: z.string().length(3, 'Use 3-letter ISO currency (e.g. INR)'),
});

const createMenuSchema = z.object({
  name: z.string().min(1, 'Menu name is required'),
});

export default function DashboardOverviewPage() {
  const {
    activeRestaurant,
    activeMenu,
    restaurants,
    menus,
    setActiveRestaurantId,
    refreshWorkspaces,
    canManageMenus,
  } = useAuth();
  const { notify } = useToast();
  const [restModalOpen, setRestModalOpen] = useState(false);
  const [menuModalOpen, setMenuModalOpen] = useState(false);

  const restForm = useForm<z.infer<typeof createRestaurantSchema>>({
    resolver: zodResolver(createRestaurantSchema),
    defaultValues: { name: '', slug: '', currency: 'INR' },
  });
  const menuForm = useForm<z.infer<typeof createMenuSchema>>({
    resolver: zodResolver(createMenuSchema),
    defaultValues: { name: 'Main Menu' },
  });

  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const draftQuery = useQuery({
    queryKey: ['menu-draft', restId, menuId],
    enabled: Boolean(restId && menuId && activeMenu?.current_draft_revision_id),
    queryFn: ({ signal }) =>
      apiFetch<RevisionDetailResponse>(`/api/v1/restaurants/${restId}/menus/${menuId}/draft`, {
        signal,
      }),
  });

  const revisionsQuery = useQuery({
    queryKey: ['menu-revisions', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<RevisionSummaryResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/revisions`,
        { signal }
      ),
  });

  const jobsQuery = useQuery({
    queryKey: ['ingestion-jobs', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<IngestionJobResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/ingestion-jobs`,
        { signal }
      ),
  });

  const changeSetsQuery = useQuery({
    queryKey: ['change-sets', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<ChangeSetRecordResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/change-sets`,
        { signal }
      ),
  });

  const auditQuery = useQuery({
    queryKey: ['audit-logs', restId, menuId],
    enabled: Boolean(restId && menuId),
    queryFn: ({ signal }) =>
      apiFetch<AuditLogResponse[]>(
        `/api/v1/restaurants/${restId}/menus/${menuId}/audit-logs?limit=10`,
        { signal }
      ),
  });

  const handleCreateRestaurant = async (values: z.infer<typeof createRestaurantSchema>) => {
    try {
      const created = await apiFetch<{ id: string }>('/api/v1/restaurants', {
        method: 'POST',
        body: JSON.stringify(values),
      });
      await refreshWorkspaces();
      setActiveRestaurantId(created.id);
      setRestModalOpen(false);
      restForm.reset();
      notify('success', 'Restaurant created');
    } catch (err) {
      notify('error', 'Failed to create restaurant', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleCreateMenu = async (values: z.infer<typeof createMenuSchema>) => {
    if (!restId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/menus`, {
        method: 'POST',
        body: JSON.stringify(values),
      });
      await refreshWorkspaces();
      setMenuModalOpen(false);
      menuForm.reset();
      notify('success', 'Menu created');
    } catch (err) {
      notify('error', 'Failed to create menu', err instanceof ApiError ? err.message : undefined);
    }
  };

  const snapshot = draftQuery.data?.snapshot;
  const allItems = snapshot
    ? (snapshot.categories ?? []).flatMap((c) => [
        ...(c.items ?? []),
        ...(c.subcategories ?? []).flatMap((s) => s.items ?? []),
      ])
    : [];
  const activeItems = allItems.filter((i) => !i.is_archived);
  const unavailableCount = activeItems.filter((i) => i.availability === 'unavailable').length;
  const publishedMenusCount = menus.filter((m) => Boolean(m.current_published_revision_id)).length;
  const activeJobsCount = (jobsQuery.data ?? []).filter((j) =>
    ['queued', 'processing', 'needs_review'].includes(j.status)
  ).length;
  const pendingChangesCount = (changeSetsQuery.data ?? [])
    .filter((cs) => !cs.applied)
    .reduce(
      (sum, cs) =>
        sum + (cs.change_set.changes ?? []).filter((c) => c.change_type !== 'unchanged_item').length,
      0
    );

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">
            {activeRestaurant ? activeRestaurant.name : 'Welcome to Palate'}
          </h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            {activeRestaurant
              ? `Slug: ${activeRestaurant.slug} · Currency: ${activeRestaurant.currency}`
              : 'Create your first restaurant to begin managing menus.'}
          </p>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
          <Button kind="secondary" size="sm" renderIcon={Add} onClick={() => setRestModalOpen(true)}>
            New Restaurant
          </Button>
          {activeRestaurant && canManageMenus && (
            <Button kind="primary" size="sm" renderIcon={Add} onClick={() => setMenuModalOpen(true)}>
              New Menu
            </Button>
          )}
        </div>
      </div>

      {restaurants.length === 0 ? (
        <Tile style={{ padding: '2rem' }}>
          <Stack gap={4}>
            <h2 className="cds--type-productive-heading-03">No Restaurants Yet</h2>
            <p className="cds--type-body-01">
              Create your restaurant workspace to upload menus, edit prices, and generate QR codes.
            </p>
            <div>
              <Button renderIcon={Add} onClick={() => setRestModalOpen(true)}>
                Create Restaurant
              </Button>
            </div>
          </Stack>
        </Tile>
      ) : (
        <>
          <div className="palate-kpi-grid">
            <Tile>
              <div className="cds--type-label-01">Total Menu Items</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {draftQuery.isLoading ? <SkeletonText width="40%" /> : activeItems.length}
              </div>
            </Tile>
            <Tile>
              <div className="cds--type-label-01">Categories</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {snapshot ? (snapshot.categories ?? []).length : 0}
              </div>
            </Tile>
            <Tile>
              <div className="cds--type-label-01">Published Menus</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {publishedMenusCount}
              </div>
            </Tile>
            <Tile>
              <div className="cds--type-label-01">Draft Revisions</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {revisionsQuery.data?.length ?? 0}
              </div>
            </Tile>
            <Tile>
              <div className="cds--type-label-01">Pending Changes</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {pendingChangesCount}
              </div>
            </Tile>
            <Tile>
              <div className="cds--type-label-01">Active Ingestion Jobs</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {activeJobsCount}
              </div>
            </Tile>
            <Tile>
              <div className="cds--type-label-01">Unavailable Items</div>
              <div className="cds--type-productive-heading-04" style={{ marginTop: '0.5rem' }}>
                {unavailableCount}
              </div>
            </Tile>
          </div>

          <Tile style={{ marginBottom: '1.5rem' }}>
            <h2 className="cds--type-productive-heading-02" style={{ marginBottom: '1rem' }}>
              Quick Actions
            </h2>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem' }}>
              {canManageMenus && (
                <Button as={Link} href="/dashboard/import" renderIcon={DocumentImport} size="md">
                  Upload Menu
                </Button>
              )}
              <Button as={Link} href="/dashboard/menu" kind="secondary" renderIcon={Restaurant} size="md">
                {canManageMenus ? 'Edit Menu & Add Items' : 'Update Availability'}
              </Button>
              {canManageMenus && (
                <Button as={Link} href="/dashboard/review" kind="tertiary" renderIcon={Compare} size="md">
                  Review Pending Changes ({pendingChangesCount})
                </Button>
              )}
              <Button as={Link} href="/dashboard/revisions" kind="ghost" renderIcon={Launch} size="md">
                Preview &amp; Publish
              </Button>
            </div>
          </Tile>

          <CurrentOrdersPanel restaurantId={restId} />

          <Tile>
            <h2 className="cds--type-productive-heading-02" style={{ marginBottom: '1rem' }}>
              Recent Menu Activity
            </h2>
            {auditQuery.isLoading ? (
              <SkeletonText paragraph lineCount={4} />
            ) : (auditQuery.data ?? []).length === 0 ? (
              <p className="cds--type-body-01" style={{ color: 'var(--cds-text-secondary)' }}>
                No menu activity recorded yet.
              </p>
            ) : (
              <StructuredListWrapper isCondensed>
                <StructuredListHead>
                  <StructuredListRow head>
                    <StructuredListCell head>Action</StructuredListCell>
                    <StructuredListCell head>Actor</StructuredListCell>
                    <StructuredListCell head>Timestamp</StructuredListCell>
                  </StructuredListRow>
                </StructuredListHead>
                <StructuredListBody>
                  {(auditQuery.data ?? []).map((log) => (
                    <StructuredListRow key={log.id}>
                      <StructuredListCell>
                        <Tag size="sm" type="cool-gray">
                          {log.action}
                        </Tag>
                      </StructuredListCell>
                      <StructuredListCell>{log.actor}</StructuredListCell>
                      <StructuredListCell>
                        {new Date(log.created_at).toLocaleString()}
                      </StructuredListCell>
                    </StructuredListRow>
                  ))}
                </StructuredListBody>
              </StructuredListWrapper>
            )}
          </Tile>
        </>
      )}

      <Modal
        open={restModalOpen}
        modalHeading="Create Restaurant"
        primaryButtonText="Create"
        secondaryButtonText="Cancel"
        onRequestClose={() => setRestModalOpen(false)}
        onRequestSubmit={restForm.handleSubmit(handleCreateRestaurant)}
      >
        <Form onSubmit={restForm.handleSubmit(handleCreateRestaurant)}>
          <Stack gap={4}>
            <TextInput
              id="new-rest-name"
              labelText="Restaurant Name"
              {...restForm.register('name')}
              invalid={!!restForm.formState.errors.name}
              invalidText={restForm.formState.errors.name?.message}
            />
            <TextInput
              id="new-rest-slug"
              labelText="Public URL Slug (e.g. cafe-stories)"
              {...restForm.register('slug')}
              invalid={!!restForm.formState.errors.slug}
              invalidText={restForm.formState.errors.slug?.message}
            />
            <TextInput
              id="new-rest-currency"
              labelText="Currency (3-letter ISO code)"
              {...restForm.register('currency')}
              invalid={!!restForm.formState.errors.currency}
              invalidText={restForm.formState.errors.currency?.message}
            />
          </Stack>
        </Form>
      </Modal>

      <Modal
        open={menuModalOpen}
        modalHeading="Create Menu"
        primaryButtonText="Create"
        secondaryButtonText="Cancel"
        onRequestClose={() => setMenuModalOpen(false)}
        onRequestSubmit={menuForm.handleSubmit(handleCreateMenu)}
      >
        <Form onSubmit={menuForm.handleSubmit(handleCreateMenu)}>
          <TextInput
            id="new-menu-name"
            labelText="Menu Name"
            {...menuForm.register('name')}
            invalid={!!menuForm.formState.errors.name}
            invalidText={menuForm.formState.errors.name?.message}
          />
        </Form>
      </Modal>
    </div>
  );
}
