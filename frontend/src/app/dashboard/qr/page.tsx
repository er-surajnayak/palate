/* eslint-disable @next/next/no-img-element */
'use client';

import React, { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import QRCode from 'qrcode';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  Copy,
  Download,
  ExternalLink,
  FileDown,
  FolderArchive,
  QrCode as QrCodeIcon,
  SlidersHorizontal,
} from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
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

function QrThumb({
  url,
  alt,
  fgColor,
  bgColor,
  errorCorrectionLevel,
  className,
}: {
  url: string;
  alt: string;
  fgColor: string;
  bgColor: string;
  errorCorrectionLevel: 'M' | 'H';
  className?: string;
}) {
  const [src, setSrc] = useState<string>('');

  useEffect(() => {
    let active = true;
    if (!url) return;
    QRCode.toDataURL(url, {
      width: 280,
      margin: 3,
      errorCorrectionLevel,
      color: { dark: fgColor, light: bgColor },
    })
      .then((dataUrl) => {
        if (active) setSrc(dataUrl);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [url, fgColor, bgColor, errorCorrectionLevel]);

  if (!src) {
    return (
      <div
        aria-label={alt}
        className={`animate-pulse rounded-xl bg-oat/70 ${className ?? 'h-36 w-36'}`}
      />
    );
  }

  return <img src={src} alt={alt} className={`rounded-xl ${className ?? 'h-36 w-36'}`} />;
}

function QrCodeContent() {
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
  const [showCustomize, setShowCustomize] = useState(false);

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

  const generalUrl = useMemo(() => {
    if (!activeRestaurant) return '';
    return `${appOrigin}/m/${activeRestaurant.slug}`;
  }, [activeRestaurant, appOrigin]);

  const destinationUrl = useMemo(() => {
    if (!activeRestaurant) return '';
    const base = `${appOrigin}/m/${activeRestaurant.slug}`;
    return selectedTable ? `${base}?t=${selectedTable.public_code}` : base;
  }, [activeRestaurant, appOrigin, selectedTable]);

  const isLocalhost = destinationUrl.includes('localhost') || destinationUrl.includes('127.0.0.1');
  const ratio = useMemo(() => contrastRatio(fgColor, bgColor), [fgColor, bgColor]);
  const lowContrast = ratio < 3.0 || hexToLum(fgColor) > hexToLum(bgColor);
  const ecl: 'M' | 'H' = showLogo && activeRestaurant?.logo_url ? 'H' : 'M';

  const triggerBlobDownload = (blob: Blob, filename: string) => {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const handleSingleDownload = async (
    fmt: 'png' | 'svg' | 'pdf',
    tableOverride?: TableResponse | null
  ) => {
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
      notify(
        'success',
        kind === 'zip' ? 'Bulk QR ZIP downloaded' : 'Printable PDF table cards downloaded'
      );
    } catch (err) {
      notify('error', 'Export failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setBusyAction(null);
    }
  };

  if (!activeRestaurant) return null;

  return (
    <div className="space-y-6">
      {/* Header + Segmented Tabs */}
      <header className="space-y-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0">
            <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
              Tables &amp; QR
            </h1>
            <p className="mt-1.5 text-sm text-text-muted sm:text-base">
              Permanent QR codes for {activeRestaurant.name}. Menu updates and table renames never
              break printed codes.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              disabled={busyAction === 'zip' || lowContrast}
              onClick={() => handleBulkExport('zip')}
              className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center justify-center gap-2 rounded-full border border-espresso/25 bg-surface px-5 py-2.5 text-sm font-semibold text-espresso transition hover:bg-oat disabled:opacity-50"
            >
              <FolderArchive className="h-4 w-4 text-text-muted" aria-hidden />
              {busyAction === 'zip' ? 'Generating…' : 'Download ZIP'}
            </button>
            <button
              type="button"
              disabled={busyAction === 'pdf' || lowContrast}
              onClick={() => handleBulkExport('pdf')}
              className="inline-flex min-h-11 shrink-0 whitespace-nowrap items-center justify-center gap-2 rounded-full bg-paprika px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-50"
            >
              <FileDown className="h-4 w-4" aria-hidden />
              {busyAction === 'pdf' ? 'Generating…' : 'Printable PDF'}
            </button>
          </div>
        </div>

        <div
          role="tablist"
          aria-label="Tables and QR sections"
          className="grid w-full grid-cols-2 rounded-2xl border border-border bg-oat/55 p-1 sm:inline-flex sm:w-auto"
        >
          <Link
            role="tab"
            aria-selected={false}
            href="/dashboard/tables"
            className="inline-flex min-h-10 items-center justify-center rounded-xl px-5 text-sm font-semibold text-text-muted transition hover:text-espresso"
          >
            Tables
          </Link>
          <Link
            role="tab"
            aria-selected={true}
            href="/dashboard/qr"
            className="inline-flex min-h-10 items-center justify-center rounded-xl bg-surface px-5 text-sm font-semibold text-espresso shadow-xs transition"
          >
            QR codes
          </Link>
        </div>
      </header>

      {/* Warnings */}
      {isLocalhost && (
        <div
          role="status"
          className="flex items-start gap-3 rounded-2xl border border-border bg-oat/60 px-5 py-3.5 text-xs text-espresso"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-paprika" aria-hidden />
          <p>
            <strong>Development origin:</strong> these QR codes point to localhost. Open from your
            staging/production domain or set <code className="font-mono">NEXT_PUBLIC_PUBLIC_MENU_BASE_URL</code>{' '}
            before printing.
          </p>
        </div>
      )}

      {lowContrast && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-2xl border border-paprika/40 bg-paprika/5 px-5 py-3.5 text-xs font-medium text-paprika"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
          <p>
            Contrast ratio is {ratio.toFixed(2)}:1. Use a dark foreground on a light background (at
            least 3.0:1) for reliable scanning.
          </p>
        </div>
      )}

      {/* General QR Hero Card (counter/takeaway) */}
      <section
        aria-labelledby="general-qr-heading"
        className="rounded-3xl border border-border bg-surface p-6 sm:p-8"
      >
        <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
          <div className="flex min-w-0 flex-col items-center gap-5 lg:flex-row lg:items-center lg:gap-7">
            <div
              className="flex shrink-0 flex-col items-center rounded-2xl border border-border p-4"
              style={{ backgroundColor: bgColor }}
            >
              {showLogo && activeRestaurant.logo_url && (
                <img
                  src={`${API_BASE_URL}${activeRestaurant.logo_url}`}
                  alt={`${activeRestaurant.name} logo`}
                  className="mb-2 h-10 w-10 rounded-lg object-cover"
                />
              )}
              <QrThumb
                url={destinationUrl || generalUrl}
                alt={`QR code for ${selectedTable ? selectedTable.name : activeRestaurant.name}`}
                fgColor={fgColor}
                bgColor={bgColor}
                errorCorrectionLevel={ecl}
                className="h-44 w-44"
              />
              {showPalateBrand && (
                <span className="mt-2 text-[11px] font-medium opacity-75" style={{ color: fgColor }}>
                  Powered by Palate
                </span>
              )}
            </div>

            <div className="min-w-0 space-y-2.5 text-center lg:text-left">
              <span className="inline-flex items-center rounded-full bg-oat px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.08em] text-espresso">
                {selectedTable ? selectedTable.name : 'Counter / Takeaway'}
              </span>
              <h2
                id="general-qr-heading"
                className="font-display text-2xl font-medium tracking-tight text-espresso sm:text-3xl"
              >
                {selectedTable ? `${selectedTable.name} QR` : 'General restaurant QR'}
              </h2>
              <p className="max-w-md text-sm text-text-muted">
                {selectedTable
                  ? `Opens your live menu directly at ${selectedTable.name}${selectedTable.section ? ` (${selectedTable.section})` : ''}.`
                  : 'Place at your counter, entrance, or takeaway bags so guests can scan without a table assignment.'}
              </p>

              <div className="flex flex-wrap items-center justify-center gap-2 pt-1 lg:justify-start">
                <code className="max-w-full truncate rounded-lg bg-porcelain px-2.5 py-1 font-mono text-xs text-text-muted">
                  /m/{activeRestaurant.slug}
                  {selectedTable ? `?t=${selectedTable.public_code}` : ''}
                </code>
                <button
                  type="button"
                  onClick={() => {
                    navigator.clipboard?.writeText(destinationUrl);
                    notify('success', 'Permanent QR link copied');
                  }}
                  className="inline-flex min-h-8 items-center gap-1 rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                >
                  <Copy className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                  Copy
                </button>
              </div>

              <div className="flex flex-wrap items-center justify-center gap-2 pt-2 lg:justify-start">
                <button
                  type="button"
                  disabled={lowContrast || busyAction !== null}
                  onClick={() => handleSingleDownload('png')}
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-50"
                >
                  <Download className="h-3.5 w-3.5" aria-hidden />
                  Download PNG
                </button>
                <button
                  type="button"
                  disabled={lowContrast || busyAction !== null}
                  onClick={() => handleSingleDownload('svg')}
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat disabled:opacity-50"
                >
                  SVG
                </button>
                <button
                  type="button"
                  disabled={lowContrast || busyAction !== null}
                  onClick={() => handleSingleDownload('pdf')}
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat disabled:opacity-50"
                >
                  PDF card
                </button>
                <a
                  href={`/m/${activeRestaurant.slug}${selectedTable ? `?t=${selectedTable.public_code}` : ''}`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex min-h-10 items-center gap-1.5 rounded-full px-3 text-xs font-semibold text-paprika hover:text-paprika-dark"
                >
                  <ExternalLink className="h-3.5 w-3.5" aria-hidden />
                  Preview menu
                </a>
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowCustomize((prev) => !prev)}
            className="inline-flex min-h-10 shrink-0 whitespace-nowrap items-center justify-center gap-2 self-center rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat lg:self-start"
          >
            <SlidersHorizontal className="h-3.5 w-3.5 text-text-muted" aria-hidden />
            {showCustomize ? 'Hide options' : 'Customize'}
          </button>
        </div>

        {/* Hidden/accessible target selector & URL for E2E & customization */}
        <div
          className={`mt-6 border-t border-border pt-6 ${showCustomize ? 'block' : 'hidden'}`}
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="sm:col-span-2">
              <label
                htmlFor="qr-target-select"
                className="mb-1.5 block text-xs font-semibold text-espresso"
              >
                Preview target
              </label>
              <select
                id="qr-target-select"
                value={selectedTarget}
                onChange={(e) => setSelectedTarget(e.target.value)}
                className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso focus:border-paprika focus:outline-2 focus:outline-offset-1 focus:outline-paprika/40"
              >
                <option value="general">General Restaurant QR (Counter / Takeaway)</option>
                {activeTables.map((t) => (
                  <option key={t.id} value={t.id}>
                    {`${t.name}${t.section ? ` · ${t.section}` : ''} (${t.public_code})`}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label
                htmlFor="qr-fg-color"
                className="mb-1.5 block text-xs font-semibold text-espresso"
              >
                Foreground
              </label>
              <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-border bg-porcelain px-3">
                <input
                  id="qr-fg-color"
                  type="color"
                  value={fgColor}
                  onChange={(e) => setFgColor(e.target.value)}
                  className="h-6 w-6 cursor-pointer rounded border-0 bg-transparent"
                />
                <code className="font-mono text-xs text-espresso">{fgColor}</code>
              </div>
            </div>

            <div>
              <label
                htmlFor="qr-bg-color"
                className="mb-1.5 block text-xs font-semibold text-espresso"
              >
                Background
              </label>
              <div className="flex min-h-11 items-center gap-2.5 rounded-xl border border-border bg-porcelain px-3">
                <input
                  id="qr-bg-color"
                  type="color"
                  value={bgColor}
                  onChange={(e) => setBgColor(e.target.value)}
                  className="h-6 w-6 cursor-pointer rounded border-0 bg-transparent"
                />
                <code className="font-mono text-xs text-espresso">{bgColor}</code>
              </div>
            </div>
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="sm:col-span-2">
              <label
                htmlFor="public-menu-url"
                className="mb-1.5 block text-xs font-semibold text-espresso"
              >
                Permanent destination URL
              </label>
              <input
                id="public-menu-url"
                type="text"
                readOnly
                value={destinationUrl}
                className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 font-mono text-xs text-text-muted"
              />
            </div>

            <div>
              <label
                htmlFor="qr-zip-format"
                className="mb-1.5 block text-xs font-semibold text-espresso"
              >
                Bulk ZIP format
              </label>
              <select
                id="qr-zip-format"
                value={zipFormat}
                onChange={(e) => setZipFormat(e.target.value as 'png' | 'svg' | 'pdf')}
                className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 text-sm text-espresso"
              >
                <option value="png">PNG images</option>
                <option value="svg">SVG vectors</option>
                <option value="pdf">Single PDFs</option>
              </select>
            </div>

            <div className="flex flex-col justify-center gap-2 pt-2">
              <label
                htmlFor="qr-show-logo"
                className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-espresso"
              >
                <input
                  id="qr-show-logo"
                  type="checkbox"
                  checked={showLogo}
                  onChange={(e) => setShowLogo(e.target.checked)}
                  className="h-4 w-4 accent-paprika"
                />
                Include logo
              </label>
              <label
                htmlFor="qr-show-palate"
                className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-espresso"
              >
                <input
                  id="qr-show-palate"
                  type="checkbox"
                  checked={showPalateBrand}
                  onChange={(e) => setShowPalateBrand(e.target.checked)}
                  className="h-4 w-4 accent-paprika"
                />
                Show Palate branding
              </label>
            </div>
          </div>
        </div>
      </section>

      {/* Per-table QR Card Grid */}
      <section aria-labelledby="table-qr-grid-heading" className="space-y-4">
        <div className="flex items-center justify-between gap-4">
          <h2
            id="table-qr-grid-heading"
            className="font-display text-2xl font-medium tracking-tight text-espresso"
          >
            Active table QR cards ({activeTables.length})
          </h2>
          <Link
            href="/dashboard/tables"
            className="shrink-0 text-xs font-semibold text-paprika transition hover:text-paprika-dark"
          >
            Manage tables
          </Link>
        </div>

        {activeTables.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-3xl border border-dashed border-border bg-surface px-6 py-12 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-oat text-espresso">
              <QrCodeIcon className="h-6 w-6" aria-hidden />
            </div>
            <p className="mt-4 text-sm font-semibold text-espresso">No active tables yet</p>
            <p className="mt-1 max-w-sm text-xs text-text-muted">
              Add dining tables in the Tables tab to generate table-specific QR cards.
            </p>
            <Link
              href="/dashboard/tables"
              className="mt-5 inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-xs font-semibold text-white transition hover:bg-paprika-dark"
            >
              Add tables
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {activeTables.map((tbl) => {
              const tblUrl = `${appOrigin}/m/${activeRestaurant.slug}?t=${tbl.public_code}`;
              const tblPath = `/m/${activeRestaurant.slug}?t=${tbl.public_code}`;
              return (
                <article
                  key={tbl.id}
                  className="flex flex-col items-center rounded-2xl border border-border bg-surface p-5 text-center"
                >
                  <div
                    className="mb-4 rounded-xl border border-border p-3"
                    style={{ backgroundColor: bgColor }}
                  >
                    <QrThumb
                      url={tblUrl}
                      alt={`QR code for ${tbl.name}`}
                      fgColor={fgColor}
                      bgColor={bgColor}
                      errorCorrectionLevel={ecl}
                      className="h-36 w-36"
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-center gap-2">
                    <h3 className="text-base font-semibold text-espresso">{tbl.name}</h3>
                    {tbl.section && (
                      <span className="rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-espresso">
                        {tbl.section}
                      </span>
                    )}
                  </div>

                  <code className="mt-1.5 max-w-full truncate rounded-md bg-porcelain px-2 py-0.5 font-mono text-[11px] text-text-muted">
                    {tblPath}
                  </code>

                  <div className="mt-4 flex flex-wrap items-center justify-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setSelectedTarget(tbl.id)}
                      className="inline-flex min-h-8 items-center rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                    >
                      Preview
                    </button>
                    <button
                      type="button"
                      disabled={lowContrast || busyAction !== null}
                      onClick={() => handleSingleDownload('png', tbl)}
                      className="inline-flex min-h-8 items-center rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat disabled:opacity-50"
                    >
                      PNG
                    </button>
                    <button
                      type="button"
                      disabled={lowContrast || busyAction !== null}
                      onClick={() => handleSingleDownload('svg', tbl)}
                      className="inline-flex min-h-8 items-center rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat disabled:opacity-50"
                    >
                      SVG
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard?.writeText(tblUrl);
                        notify('success', `Copied link for ${tbl.name}`);
                      }}
                      className="inline-flex min-h-8 items-center rounded-full px-2.5 text-xs font-semibold text-paprika hover:text-paprika-dark"
                    >
                      Copy
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

export default function QrCodePage() {
  return (
    <ManagerShell>
      <QrCodeContent />
    </ManagerShell>
  );
}
