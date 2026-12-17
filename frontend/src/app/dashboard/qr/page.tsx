/* eslint-disable @next/next/no-img-element */
'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import QRCode from 'qrcode';
import { useQuery } from '@tanstack/react-query';
import {
  Button,
  Checkbox,
  InlineNotification,
  Select,
  SelectItem,
  Stack,
  Tag,
  TextInput,
  Tile,
} from '@carbon/react';
import { Copy, Download, DocumentPdf, Folder, Launch } from '@carbon/icons-react';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { API_BASE_URL, ApiError, apiFetch, apiFetchBlob, type TableResponse } from '@/lib/api-client';

function hexToLum(hex: string): number {
  const c = [hex.slice(1, 3), hex.slice(3, 5), hex.slice(5, 7)].map((part) => {
    const v = parseInt(part, 16) / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

function contrastRatio(fg: string, bg: string): number {
  const l1 = hexToLum(fg);
  const l2 = hexToLum(bg);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}

export default function QrCodePage() {
  const { activeRestaurant } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;

  const [selectedTarget, setSelectedTarget] = useState<string>('general');
  const [fgColor, setFgColor] = useState('#161616');
  const [bgColor, setBgColor] = useState('#FFFFFF');
  const [showLogo, setShowLogo] = useState(true);
  const [showPalateBrand, setShowPalateBrand] = useState(true);
  const [zipFormat, setZipFormat] = useState<'png' | 'svg' | 'pdf'>('png');
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [previewDataUrl, setPreviewDataUrl] = useState<string>('');

  const tablesQuery = useQuery({
    queryKey: ['restaurant-tables', restId, false],
    enabled: Boolean(restId),
    queryFn: ({ signal }) =>
      apiFetch<TableResponse[]>(`/api/v1/restaurants/${restId}/tables?include_archived=false`, {
        signal,
      }),
  });

  const activeTables = useMemo(
    () => (tablesQuery.data ?? []).filter((t) => t.status === 'active'),
    [tablesQuery.data]
  );

  const selectedTable = useMemo(
    () => activeTables.find((t) => t.id === selectedTarget) ?? null,
    [activeTables, selectedTarget]
  );

  const appOrigin = useMemo(() => {
    const envBase = process.env.NEXT_PUBLIC_PUBLIC_MENU_BASE_URL;
    if (envBase) return envBase.replace(/\/m\/?$/, '').replace(/\/$/, '');
    if (typeof window !== 'undefined') return window.location.origin;
    return 'http://localhost:3000';
  }, []);

  const destinationUrl = useMemo(() => {
    if (!activeRestaurant) return '';
    const base = `${appOrigin}/m/${activeRestaurant.slug}`;
    return selectedTable ? `${base}?t=${selectedTable.public_code}` : base;
  }, [activeRestaurant, appOrigin, selectedTable]);

  const isLocalhost = destinationUrl.includes('localhost') || destinationUrl.includes('127.0.0.1');
  const ratio = useMemo(() => contrastRatio(fgColor, bgColor), [fgColor, bgColor]);
  const lowContrast = ratio < 3.0 || hexToLum(fgColor) > hexToLum(bgColor);

  useEffect(() => {
    if (!destinationUrl) return;
    QRCode.toDataURL(destinationUrl, {
      width: 320,
      margin: 4,
      errorCorrectionLevel: showLogo && activeRestaurant?.logo_url ? 'H' : 'M',
      color: { dark: fgColor, light: bgColor },
    })
      .then(setPreviewDataUrl)
      .catch(() => {});
  }, [destinationUrl, fgColor, bgColor, showLogo, activeRestaurant?.logo_url]);

  const triggerBlobDownload = (blob: Blob, filename: string) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleSingleDownload = async (fmt: 'png' | 'svg' | 'pdf', tableOverride?: TableResponse | null) => {
    if (!activeRestaurant) return;
    const targetTbl = tableOverride === undefined ? selectedTable : tableOverride;
    const actionKey = `${targetTbl?.id ?? 'general'}-${fmt}`;
    setBusyAction(actionKey);
    try {
      const params = new URLSearchParams({
        format: fmt,
        fg_color: fgColor,
        bg_color: bgColor,
        show_logo: String(showLogo),
        show_palate_brand: String(showPalateBrand),
        base_url: appOrigin,
      });
      const path = targetTbl
        ? `/api/v1/restaurants/${activeRestaurant.id}/qr/tables/${targetTbl.id}?${params}`
        : `/api/v1/restaurants/${activeRestaurant.id}/qr/general?${params}`;
      const blob = await apiFetchBlob(path);
      const stem = targetTbl
        ? `${activeRestaurant.slug}-${targetTbl.name.replace(/\s+/g, '-').toLowerCase()}`
        : `${activeRestaurant.slug}-general`;
      triggerBlobDownload(blob, `${stem}.${fmt}`);
    } catch (err) {
      notify('error', 'QR download failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  const handleBulkExport = async (kind: 'zip' | 'pdf') => {
    if (!activeRestaurant) return;
    setBusyAction(kind);
    try {
      const endpoint =
        kind === 'zip'
          ? `/api/v1/restaurants/${activeRestaurant.id}/qr/export-zip`
          : `/api/v1/restaurants/${activeRestaurant.id}/qr/printable-pdf`;
      const blob = await apiFetchBlob(endpoint, {
        method: 'POST',
        body: JSON.stringify({
          table_ids: [],
          include_general: true,
          format: kind === 'zip' ? zipFormat : 'pdf',
          fg_color: fgColor,
          bg_color: bgColor,
          show_logo: showLogo,
          show_palate_brand: showPalateBrand,
          base_url: appOrigin,
        }),
      });
      triggerBlobDownload(
        blob,
        kind === 'zip'
          ? `${activeRestaurant.slug}-qr-codes.zip`
          : `${activeRestaurant.slug}-table-cards.pdf`
      );
      notify('success', kind === 'zip' ? 'Bulk QR ZIP downloaded' : 'Printable PDF table cards downloaded');
    } catch (err) {
      notify('error', 'Export failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  if (!activeRestaurant) {
    return (
      <InlineNotification
        kind="info"
        lowContrast
        hideCloseButton
        title="No Restaurant Selected"
        subtitle="Create or select a restaurant first."
      />
    );
  }

  return (
    <div>
      <div className="palate-page-header">
        <div>
          <h1 className="cds--type-productive-heading-04">QR Code Management</h1>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            Permanent table-specific and general QR codes for {activeRestaurant.name}. Menu updates and table renames never invalidate printed QR codes.
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          <Button
            kind="secondary"
            renderIcon={Folder}
            disabled={busyAction === 'zip' || lowContrast}
            onClick={() => handleBulkExport('zip')}
          >
            {busyAction === 'zip' ? 'Generating ZIP…' : 'Download All (ZIP)'}
          </Button>
          <Button
            renderIcon={DocumentPdf}
            disabled={busyAction === 'pdf' || lowContrast}
            onClick={() => handleBulkExport('pdf')}
          >
            {busyAction === 'pdf' ? 'Generating PDF…' : 'Printable Table Cards (PDF)'}
          </Button>
        </div>
      </div>

      <div className="palate-two-col" style={{ marginBottom: '1.5rem' }}>
        {/* Live QR Card Preview */}
        <Tile
          style={{
            padding: '2rem',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            backgroundColor: bgColor,
            color: fgColor,
            border: '1px solid var(--cds-border-subtle)',
          }}
        >
          {showLogo && activeRestaurant.logo_url && (
            <img
              src={`${API_BASE_URL}${activeRestaurant.logo_url}`}
              alt={`${activeRestaurant.name} logo`}
              style={{ width: '3rem', height: '3rem', borderRadius: '8px', objectFit: 'cover', marginBottom: '0.5rem' }}
            />
          )}
          <div className="cds--type-productive-heading-02" style={{ color: fgColor, marginBottom: '0.75rem' }}>
            {activeRestaurant.name}
          </div>
          {previewDataUrl && (
            <img
              src={previewDataUrl}
              alt={`QR code for ${selectedTable ? selectedTable.name : activeRestaurant.name}`}
              style={{ width: '15rem', height: '15rem', borderRadius: '4px' }}
            />
          )}
          <div className="cds--type-productive-heading-03" style={{ marginTop: '0.75rem', color: fgColor }}>
            {selectedTable ? selectedTable.name : 'General Restaurant Menu'}
          </div>
          {selectedTable?.section && (
            <Tag size="sm" type="cool-gray" style={{ marginTop: '0.25rem' }}>
              {selectedTable.section}
            </Tag>
          )}
          {showPalateBrand && (
            <div className="cds--type-caption-01" style={{ marginTop: '0.75rem', opacity: 0.75, color: fgColor }}>
              Powered by Palate
            </div>
          )}
        </Tile>

        {/* Controls & Customization */}
        <Tile style={{ padding: '1.5rem' }}>
          <Stack gap={4}>
            {isLocalhost && (
              <InlineNotification
                kind="warning"
                lowContrast
                hideCloseButton
                title="Development Origin"
                subtitle="This QR points to localhost. Set NEXT_PUBLIC_PUBLIC_MENU_BASE_URL or open from your staging/production domain before printing."
              />
            )}

            {lowContrast && (
              <InlineNotification
                kind="error"
                lowContrast
                hideCloseButton
                title="Low QR Contrast"
                subtitle={`Contrast ratio is ${ratio.toFixed(2)}:1. Use a dark foreground on a light background (>= 3.0:1) for reliable scanning.`}
              />
            )}

            <Select
              id="qr-target-select"
              labelText="QR Destination Target"
              value={selectedTarget}
              onChange={(e) => setSelectedTarget(e.target.value)}
            >
              <SelectItem value="general" text="General Restaurant QR (No Table Assignment)" />
              {activeTables.map((t) => (
                <SelectItem
                  key={t.id}
                  value={t.id}
                  text={`${t.name}${t.section ? ` · ${t.section}` : ''} (${t.public_code})`}
                />
              ))}
            </Select>

            <TextInput
              id="public-menu-url"
              labelText="Permanent QR Destination URL"
              value={destinationUrl}
              readOnly
            />

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '0.75rem', alignItems: 'end' }}>
              <div>
                <label className="cds--label" htmlFor="qr-fg-color">
                  Foreground
                </label>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                  <input
                    id="qr-fg-color"
                    type="color"
                    value={fgColor}
                    onChange={(e) => setFgColor(e.target.value)}
                  />
                  <code className="cds--type-code-01">{fgColor}</code>
                </div>
              </div>
              <div>
                <label className="cds--label" htmlFor="qr-bg-color">
                  Background
                </label>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                  <input
                    id="qr-bg-color"
                    type="color"
                    value={bgColor}
                    onChange={(e) => setBgColor(e.target.value)}
                  />
                  <code className="cds--type-code-01">{bgColor}</code>
                </div>
              </div>
              <Select
                id="qr-zip-format"
                labelText="Bulk ZIP Format"
                value={zipFormat}
                onChange={(e) => setZipFormat(e.target.value as 'png' | 'svg' | 'pdf')}
              >
                <SelectItem value="png" text="PNG images" />
                <SelectItem value="svg" text="SVG vectors" />
                <SelectItem value="pdf" text="Single PDFs" />
              </Select>
            </div>

            <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap' }}>
              <Checkbox
                id="qr-show-logo"
                labelText="Include restaurant logo"
                checked={showLogo}
                onChange={(_, { checked }) => setShowLogo(checked)}
              />
              <Checkbox
                id="qr-show-palate"
                labelText="Show Palate branding"
                checked={showPalateBrand}
                onChange={(_, { checked }) => setShowPalateBrand(checked)}
              />
            </div>

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
              <Button
                kind="secondary"
                size="sm"
                renderIcon={Copy}
                onClick={() => {
                  navigator.clipboard?.writeText(destinationUrl);
                  notify('success', 'Permanent QR link copied');
                }}
              >
                Copy Link
              </Button>
              <Button
                as={Link}
                href={`/m/${activeRestaurant.slug}${selectedTable ? `?t=${selectedTable.public_code}` : ''}`}
                target="_blank"
                kind="ghost"
                size="sm"
                renderIcon={Launch}
              >
                Preview Customer Menu
              </Button>
              <Button
                size="sm"
                renderIcon={Download}
                disabled={lowContrast || busyAction !== null}
                onClick={() => handleSingleDownload('png')}
              >
                Download PNG
              </Button>
              <Button
                kind="tertiary"
                size="sm"
                renderIcon={Download}
                disabled={lowContrast || busyAction !== null}
                onClick={() => handleSingleDownload('svg')}
              >
                Download SVG
              </Button>
              <Button
                kind="tertiary"
                size="sm"
                renderIcon={DocumentPdf}
                disabled={lowContrast || busyAction !== null}
                onClick={() => handleSingleDownload('pdf')}
              >
                Download PDF Card
              </Button>
            </div>
          </Stack>
        </Tile>
      </div>

      {/* Per-Table QR Cards Grid */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
        <h2 className="cds--type-productive-heading-03">
          Active Table QR Cards ({activeTables.length})
        </h2>
        <Button as={Link} href="/dashboard/tables" kind="ghost" size="sm">
          Manage Tables
        </Button>
      </div>

      {activeTables.length === 0 ? (
        <Tile style={{ padding: '1.5rem' }}>
          <p className="cds--type-body-compact-01" style={{ color: 'var(--cds-text-secondary)' }}>
            No active tables yet. Create tables in <Link href="/dashboard/tables">Table Management</Link> to generate table-specific QR cards.
          </p>
        </Tile>
      ) : (
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))',
            gap: '1rem',
          }}
        >
          {activeTables.map((tbl) => {
            const tblUrl = `${appOrigin}/m/${activeRestaurant.slug}?t=${tbl.public_code}`;
            return (
              <Tile key={tbl.id} style={{ padding: '1rem' }}>
                <Stack gap={2}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong>{tbl.name}</strong>
                    {tbl.section && (
                      <Tag size="sm" type="cool-gray">
                        {tbl.section}
                      </Tag>
                    )}
                  </div>
                  <code className="cds--type-code-01" style={{ color: 'var(--cds-text-secondary)' }}>
                    {tbl.public_code}
                  </code>
                  <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap', marginTop: '0.5rem' }}>
                    <Button
                      size="sm"
                      kind="secondary"
                      onClick={() => setSelectedTarget(tbl.id)}
                    >
                      Preview
                    </Button>
                    <Button
                      size="sm"
                      kind="ghost"
                      disabled={lowContrast || busyAction !== null}
                      onClick={() => handleSingleDownload('png', tbl)}
                    >
                      PNG
                    </Button>
                    <Button
                      size="sm"
                      kind="ghost"
                      disabled={lowContrast || busyAction !== null}
                      onClick={() => handleSingleDownload('svg', tbl)}
                    >
                      SVG
                    </Button>
                    <Button
                      size="sm"
                      kind="ghost"
                      onClick={() => {
                        navigator.clipboard?.writeText(tblUrl);
                        notify('success', `Copied link for ${tbl.name}`);
                      }}
                    >
                      Copy
                    </Button>
                  </div>
                </Stack>
              </Tile>
            );
          })}
        </div>
      )}
    </div>
  );
}
