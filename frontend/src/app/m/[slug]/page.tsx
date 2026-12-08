'use client';

import React, { Suspense } from 'react';
import { useParams } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { InlineNotification, SkeletonText, Stack, Tag, Tile } from '@carbon/react';
import { apiFetch, type PublicMenuResponse } from '@/lib/api-client';

function PublicMenuContent() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug ?? '';

  const menuQuery = useQuery({
    queryKey: ['public-menu', slug],
    enabled: Boolean(slug),
    queryFn: ({ signal }) =>
      apiFetch<PublicMenuResponse>(`/api/v1/public/restaurants/${slug}/menu`, {
        skipAuth: true,
        signal,
      }),
  });

  return (
    <div style={{ maxWidth: '48rem', margin: '2rem auto', padding: '0 1rem' }}>
      {menuQuery.isLoading ? (
        <SkeletonText paragraph lineCount={6} />
      ) : menuQuery.error ? (
        <InlineNotification
          kind="error"
          lowContrast
          hideCloseButton
          title="Menu Unavailable"
          subtitle={(menuQuery.error as Error).message}
        />
      ) : menuQuery.data ? (
        <Stack gap={5}>
          <Tile>
            <h1 className="cds--type-productive-heading-04">{menuQuery.data.restaurant.name}</h1>
            <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
              {menuQuery.data.menu_name} · Currency: {menuQuery.data.currency}
            </p>
          </Tile>

          {(menuQuery.data.categories ?? []).map((cat) => (
            <Tile key={cat.category_id}>
              <h2 className="cds--type-productive-heading-03" style={{ marginBottom: '1rem' }}>
                {cat.name}
              </h2>
              <Stack gap={3}>
                {(cat.items ?? []).map((item) => (
                  <div
                    key={item.item_id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      borderBottom: '1px solid var(--cds-border-subtle)',
                      paddingBottom: '0.5rem',
                    }}
                  >
                    <div>
                      <strong>{item.name}</strong>{' '}
                      {item.availability === 'unavailable' && (
                        <Tag size="sm" type="red">
                          Currently Unavailable
                        </Tag>
                      )}
                      <div className="cds--type-caption-01" style={{ color: 'var(--cds-text-secondary)' }}>
                        Allergens:{' '}
                        {item.allergen_info.status === 'stated'
                          ? (item.allergen_info.declared_allergens ?? []).join(', ')
                          : 'Unknown (Ask staff)'}
                      </div>
                    </div>
                    <div>
                      {item.base_price != null
                        ? `${menuQuery.data.currency} ${item.base_price}`
                        : `${(item.price_variants ?? []).length} variants`}
                    </div>
                  </div>
                ))}
              </Stack>
            </Tile>
          ))}
        </Stack>
      ) : null}
    </div>
  );
}

export default function PublicMenuPreviewPage() {
  return (
    <Suspense
      fallback={
        <div style={{ maxWidth: '48rem', margin: '2rem auto', padding: '0 1rem' }}>
          <SkeletonText paragraph lineCount={6} />
        </div>
      }
    >
      <PublicMenuContent />
    </Suspense>
  );
}
