'use client';

import React, { useEffect, useState } from 'react';
import { Download, Loader2, Printer, X } from 'lucide-react';
import { ApiError, apiFetchBlob, type ChefOrderResponse } from '@/lib/api-client';

export function KotPrintModal({
  order,
  restaurantName,
  pdfPath,
  onClose,
}: {
  order: ChefOrderResponse | null;
  restaurantName?: string;
  pdfPath: string;
  onClose: () => void;
}) {
  const [paper, setPaper] = useState<'80mm' | '58mm'>('80mm');
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!order) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [order, onClose]);

  if (!order) return null;

  const activeItems = order.items.filter((i) => i.status !== 'rejected');
  const dt = new Date(order.created_at);

  const handleDownloadPdf = async () => {
    setDownloading(true);
    setError(null);
    try {
      const blob = await apiFetchBlob(`${pdfPath}?paper=${paper}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `kot-${order.order_number}-${paper}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not download KOT PDF.');
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="kot-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs print:static print:bg-white print:p-0"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="max-h-[92vh] w-full max-w-md overflow-y-auto rounded-3xl border border-border bg-surface p-5 shadow-xl print:max-h-none print:max-w-full print:rounded-none print:border-0 print:shadow-none">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 print:hidden">
          <h2 id="kot-modal-title" className="font-display text-xl font-medium text-espresso">
            Kitchen Order Ticket
          </h2>
          <div className="flex items-center gap-2">
            <div className="inline-flex rounded-full border border-border bg-porcelain p-0.5">
              {(['80mm', '58mm'] as const).map((sz) => (
                <button
                  key={sz}
                  type="button"
                  onClick={() => setPaper(sz)}
                  className={`rounded-full px-2.5 py-1 text-[11px] font-semibold uppercase ${paper === sz ? 'bg-espresso text-white' : 'text-espresso'}`}
                >
                  {sz}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={handleDownloadPdf}
              disabled={downloading}
              className="inline-flex min-h-9 items-center gap-1 rounded-full border border-border bg-white px-3 text-xs font-semibold text-espresso hover:bg-oat disabled:opacity-60"
            >
              {downloading ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Download className="h-3.5 w-3.5" aria-hidden />}
              PDF
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex min-h-9 items-center gap-1 rounded-full bg-paprika px-3.5 text-xs font-semibold text-white hover:bg-paprika-dark"
            >
              <Printer className="h-3.5 w-3.5" aria-hidden />
              Print
            </button>
            <button type="button" aria-label="Close KOT" onClick={onClose} className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat">
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>
        </div>

        {error && (
          <p role="alert" className="mb-3 rounded-xl border border-paprika/30 bg-paprika/10 px-3 py-2 text-xs text-paprika-dark print:hidden">
            {error}
          </p>
        )}

        {/* Strictly price-free printable thermal KOT */}
        <div className="flex justify-center rounded-2xl bg-porcelain p-4 print:bg-white print:p-0">
          <div
            data-testid="printable-kot"
            data-print-surface="true"
            data-print-paper={paper}
            className={`w-full ${paper === '58mm' ? 'max-w-[240px]' : 'max-w-[320px]'} rounded-xl border border-dashed border-espresso/30 bg-white p-4 font-mono text-espresso`}
          >
            <div className="border-b border-dashed border-espresso/40 pb-2 text-center">
              <p className="text-sm font-extrabold uppercase tracking-wider">Kitchen Order Ticket</p>
              {restaurantName && <p className="text-[11px] text-text-muted">{restaurantName}</p>}
              <p className="mt-1 text-xl font-black">{order.table_number}</p>
              <p className="text-[10px] text-text-muted">
                {order.order_number} · {dt.toLocaleDateString('en-IN')} {dt.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })}
              </p>
            </div>
            <ul className="divide-y divide-dotted divide-espresso/30 py-2 text-xs">
              {activeItems.map((it) => {
                const mods = [it.variant_label, ...it.addon_labels, ...it.combo_labels].filter(Boolean).join(' · ');
                return (
                  <li key={it.id} className="py-2">
                    <div className="flex gap-2 font-bold">
                      <span className="min-w-7">{it.quantity}×</span>
                      <span>{it.item_name}</span>
                    </div>
                    {mods && <p className="ml-9 text-[10px] text-text-muted">{mods}</p>}
                    {it.specifications && <p className="ml-9 mt-0.5 text-[11px] font-bold">NOTE: {it.specifications}</p>}
                  </li>
                );
              })}
            </ul>
            {order.customer_notes && (
              <div className="border-t border-dashed border-espresso/40 pt-2 text-[11px] font-bold">
                ORDER NOTE: {order.customer_notes}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
