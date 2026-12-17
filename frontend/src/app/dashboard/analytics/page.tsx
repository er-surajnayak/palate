'use client';

import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  InlineNotification,
  Select,
  SelectItem,
  SkeletonText,
  StructuredListBody,
  StructuredListCell,
  StructuredListHead,
  StructuredListRow,
  StructuredListWrapper,
  Tag,
  Tile,
} from '@carbon/react';
import { useAuth } from '@/context/AuthContext';
import { apiFetch, type RestaurantAnalyticsSummaryResponse } from '@/lib/api-client';

export default function AnalyticsFoundationPage() {
  const { activeRestaurant } = useAuth();
  const [days, setDays] = useState(30);
  const restId = activeRestaurant?.id;

  const analyticsQuery = useQuery({
    queryKey: ['restaurant-analytics', restId, days],
    enabled: Boolean(restId),
    queryFn: ({ signal }) =>
      apiFetch<RestaurantAnalyticsSummaryResponse>(
        `/api/v1/restaurants/${restId}/analytics/summary?days=${days}`,
        { signal }
      ),
  });

  if (!activeRestaurant) {
    return (
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title="No Restaurant Selected"
        subtitle="Select or create a restaurant first."
      />
    );
  }

  const data = analyticsQuery.data;

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">QR Engagement Analytics</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Privacy-conscious QR landing and menu view signals for {activeRestaurant.name}.
          </p>
        </div>
        <div style={{ width: '12rem' }}>
          <Select
            id="analytics-window"
            labelText="Time Window"
            size="sm"
            value={String(days)}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <SelectItem value="7" text="Last 7 days" />
            <SelectItem value="30" text="Last 30 days" />
            <SelectItem value="90" text="Last 90 days" />
          </Select>
        </div>
      </div>

      <div style={{ marginBottom: '1rem' }}>
        <InlineNotification
          kind="info"
          lowContrast
          hideCloseButton
          title="Engagement Signals Only"
          subtitle={
            data?.disclaimer ??
            'Privacy-conscious QR engagement signals (visits and menu views). Does not represent completed orders, physical footfall, or revenue.'
          }
        />
      </div>

      {analyticsQuery.isLoading ? (
        <Tile style={{ padding: '1.5rem' }}>
          <SkeletonText paragraph lineCount={4} />
        </Tile>
      ) : (
        <>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              gap: '1rem',
              marginBottom: '1.5rem',
            }}
          >
            <Tile style={{ padding: '1.25rem' }}>
              <div className="cds--type-label-01" style={{ color: 'var(--cds-text-secondary)' }}>
                Raw QR Visits
              </div>
              <div className="cds--type-productive-heading-05" style={{ marginTop: '0.25rem' }}>
                {data?.total_qr_visits ?? 0}
              </div>
            </Tile>
            <Tile style={{ padding: '1.25rem' }}>
              <div className="cds--type-label-01" style={{ color: 'var(--cds-text-secondary)' }}>
                Menu Views
              </div>
              <div className="cds--type-productive-heading-05" style={{ marginTop: '0.25rem' }}>
                {data?.total_menu_views ?? 0}
              </div>
            </Tile>
            <Tile style={{ padding: '1.25rem' }}>
              <div className="cds--type-label-01" style={{ color: 'var(--cds-text-secondary)' }}>
                Unique Sessions
              </div>
              <div className="cds--type-productive-heading-05" style={{ marginTop: '0.25rem' }}>
                {data?.unique_sessions ?? 0}
              </div>
            </Tile>
            <Tile style={{ padding: '1.25rem' }}>
              <div className="cds--type-label-01" style={{ color: 'var(--cds-text-secondary)' }}>
                Active Tables
              </div>
              <div className="cds--type-productive-heading-05" style={{ marginTop: '0.25rem' }}>
                {data?.active_tables_count ?? 0}
              </div>
            </Tile>
          </div>

          <div className="palate-two-col">
            <Tile style={{ padding: '1.5rem' }}>
              <h2 className="cds--type-productive-heading-02" style={{ marginBottom: '1rem' }}>
                Table Attribution Breakdown
              </h2>
              {(data?.table_breakdown ?? []).length === 0 ? (
                <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
                  No QR engagement events recorded in this window yet.
                </p>
              ) : (
                <StructuredListWrapper isCondensed>
                  <StructuredListHead>
                    <StructuredListRow head>
                      <StructuredListCell head>Table</StructuredListCell>
                      <StructuredListCell head>QR Visits</StructuredListCell>
                      <StructuredListCell head>Menu Views</StructuredListCell>
                      <StructuredListCell head>Unique Sessions</StructuredListCell>
                    </StructuredListRow>
                  </StructuredListHead>
                  <StructuredListBody>
                    {(data?.table_breakdown ?? []).map((row, idx) => (
                      <StructuredListRow key={`${row.table_id ?? 'general'}-${idx}`}>
                        <StructuredListCell>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', flexWrap: 'wrap' }}>
                            <strong>{row.table_name}</strong>
                            {row.section && (
                              <Tag size="sm" type="cool-gray">
                                {row.section}
                              </Tag>
                            )}
                            {row.is_archived && (
                              <Tag size="sm" type="gray">
                                Archived
                              </Tag>
                            )}
                          </div>
                        </StructuredListCell>
                        <StructuredListCell>{row.qr_visits}</StructuredListCell>
                        <StructuredListCell>{row.menu_views}</StructuredListCell>
                        <StructuredListCell>{row.unique_sessions}</StructuredListCell>
                      </StructuredListRow>
                    ))}
                  </StructuredListBody>
                </StructuredListWrapper>
              )}
            </Tile>

            <Tile style={{ padding: '1.5rem' }}>
              <h2 className="cds--type-productive-heading-02" style={{ marginBottom: '1rem' }}>
                Daily Activity
              </h2>
              {(data?.daily_series ?? []).length === 0 ? (
                <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
                  No daily activity recorded in this window.
                </p>
              ) : (
                <StructuredListWrapper isCondensed>
                  <StructuredListHead>
                    <StructuredListRow head>
                      <StructuredListCell head>Date (UTC)</StructuredListCell>
                      <StructuredListCell head>QR Visits</StructuredListCell>
                      <StructuredListCell head>Menu Views</StructuredListCell>
                      <StructuredListCell head>Unique Sessions</StructuredListCell>
                    </StructuredListRow>
                  </StructuredListHead>
                  <StructuredListBody>
                    {(data?.daily_series ?? []).map((pt) => (
                      <StructuredListRow key={pt.date}>
                        <StructuredListCell>{pt.date}</StructuredListCell>
                        <StructuredListCell>{pt.qr_visits}</StructuredListCell>
                        <StructuredListCell>{pt.menu_views}</StructuredListCell>
                        <StructuredListCell>{pt.unique_sessions}</StructuredListCell>
                      </StructuredListRow>
                    ))}
                  </StructuredListBody>
                </StructuredListWrapper>
              )}
            </Tile>
          </div>
        </>
      )}
    </div>
  );
}
