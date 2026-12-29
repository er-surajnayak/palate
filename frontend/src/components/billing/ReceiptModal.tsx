'use client';

import React, { useEffect, useState } from 'react';
import { Download, Loader2, Printer, X } from 'lucide-react';
import { API_BASE_URL, ApiError, apiFetchBlob, type BillDetailResponse } from '@/lib/api-client';
import { formatBpsPercent, formatReceiptMinor, paymentMethodLabel } from './billing-utils';

export type ReceiptPaperSize = '80mm' | '58mm' | 'a4';

export function ReceiptModal({
  bill,
  onClose,
  restaurantId,
  pdfEndpoint,
  pdfHeaders,
}: {
  bill: BillDetailResponse | null;
  onClose: () => void;
  restaurantId?: string;
  pdfEndpoint?: string;
  pdfHeaders?: Record<string, string>;
}) {
  const [paper, setPaper] = useState<ReceiptPaperSize>('80mm');
  const [downloading, setDownloading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  useEffect(() => {
    if (!bill) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [bill, onClose]);

  if (!bill) return null;

  const snap = bill.receipt_snapshot ?? {};
  const rest = snap.restaurant ?? {};
  const items = snap.items ?? [];
  const currency = snap.currency || bill.currency || 'INR';
  const taxes = snap.tax_breakdown ?? bill.tax_breakdown ?? [];
  const subtotal = snap.subtotal_minor ?? bill.subtotal_minor;
  const discount = snap.discount_minor ?? bill.discount_minor;
  const serviceCharge = snap.service_charge_minor ?? bill.service_charge_minor;
  const roundOff = snap.round_off_minor ?? bill.round_off_minor ?? 0;
  const grandTotal = snap.grand_total_minor ?? bill.grand_total_minor;
  const splitShares = bill.split_config?.shares ?? [];
  const hasPayments = (bill.payments?.length ?? 0) > 0;
  const locationLine = [rest.address, rest.city, rest.state, rest.pin_code].filter(Boolean).join(', ');
  const logoSrc = rest.has_logo && rest.slug ? `${API_BASE_URL}/api/v1/public/restaurants/${rest.slug}/assets/logo` : null;

  const resolvedPdfPath =
    pdfEndpoint ??
    (restaurantId ? `/api/v1/restaurants/${restaurantId}/bills/${bill.id}/receipt.pdf` : null);

  const handleDownloadPdf = async () => {
    if (!resolvedPdfPath) return;
    setDownloading(true);
    setPdfError(null);
    try {
      const sep = resolvedPdfPath.includes('?') ? '&' : '?';
      const blob = await apiFetchBlob(`${resolvedPdfPath}${sep}paper=${paper}`, {
        headers: pdfHeaders,
        skipAuth: Boolean(pdfHeaders),
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `receipt-${bill.bill_number}-${paper}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setPdfError(err instanceof ApiError ? err.message : 'Could not download receipt PDF.');
    } finally {
      setDownloading(false);
    }
  };

  const dt = new Date(snap.finalized_at || bill.created_at);
  const dateStr = dt.toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
  const timeStr = dt.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' });
  const widthClass = paper === '58mm' ? 'max-w-[260px]' : paper === 'a4' ? 'max-w-xl' : 'max-w-[340px]';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="receipt-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs print:static print:bg-white print:p-0"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-3xl border border-border bg-surface p-5 shadow-xl sm:p-6 print:max-h-none print:max-w-full print:rounded-none print:border-0 print:shadow-none">
        {/* Toolbar — hidden on print */}
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3 print:hidden">
          <div>
            <h2 id="receipt-modal-title" className="font-display text-xl font-medium text-espresso">
              POS Receipt
            </h2>
            <p className="text-xs text-text-muted">Immutable snapshot · {bill.bill_number}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div role="group" aria-label="Paper size" className="inline-flex rounded-full border border-border bg-porcelain p-0.5">
              {(['80mm', '58mm', 'a4'] as const).map((sz) => (
                <button
                  key={sz}
                  type="button"
                  onClick={() => setPaper(sz)}
                  aria-pressed={paper === sz}
                  className={`rounded-full px-2.5 py-1 text-[11px] font-semibold uppercase transition ${
                    paper === sz ? 'bg-espresso text-white' : 'text-espresso hover:bg-oat'
                  }`}
                >
                  {sz}
                </button>
              ))}
            </div>
            {resolvedPdfPath && (
              <button
                type="button"
                onClick={handleDownloadPdf}
                disabled={downloading}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-white px-3.5 text-xs font-semibold text-espresso transition hover:bg-oat disabled:opacity-60"
              >
                {downloading ? <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden /> : <Download className="h-3.5 w-3.5" aria-hidden />}
                PDF
              </button>
            )}
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark"
            >
              <Printer className="h-3.5 w-3.5" aria-hidden />
              Print Receipt
            </button>
            <button
              type="button"
              aria-label="Close receipt"
              onClick={onClose}
              className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat hover:text-espresso"
            >
              <X className="h-4 w-4" aria-hidden />
            </button>
          </div>
        </div>

        {pdfError && (
          <p role="alert" className="mb-3 rounded-xl border border-paprika/30 bg-paprika/10 px-3 py-2 text-xs text-paprika-dark print:hidden">
            {pdfError}
          </p>
        )}

        {/* Deterministic POS receipt surface */}
        <div className="flex justify-center rounded-2xl bg-porcelain p-4 print:bg-white print:p-0">
          <div
            data-testid="printable-receipt"
            data-print-surface="true"
            data-print-paper={paper}
            className={`w-full ${widthClass} rounded-xl border border-dashed border-espresso/25 bg-white p-5 font-mono text-[12px] leading-snug text-espresso shadow-xs print:rounded-none print:border-0 print:shadow-none`}
          >
            {/* Centered Restaurant Header */}
            <div className="border-b border-dashed border-espresso/30 pb-3 text-center">
              {logoSrc && (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={logoSrc}
                  alt={`${rest.legal_name || rest.name || 'Restaurant'} logo`}
                  className="mx-auto mb-2 h-11 w-11 rounded-md object-contain"
                />
              )}
              <p className="text-[15px] font-bold uppercase tracking-wide text-espresso">
                {rest.legal_name || rest.name || 'Restaurant'}
              </p>
              {rest.tagline && <p className="mt-0.5 text-[10px] text-text-muted">{rest.tagline}</p>}
              {locationLine && <p className="mt-1 text-[10px] text-text-muted">{locationLine}</p>}
              {rest.phone && <p className="text-[10px] text-text-muted">Tel: {rest.phone}</p>}
              {rest.gstin && (
                <p className="mt-1 text-[10px] font-bold uppercase tracking-wide text-espresso">
                  GSTIN: {rest.gstin}
                </p>
              )}
              {rest.receipt_header && (
                <p className="mt-1.5 text-[10px] italic text-text-muted">{rest.receipt_header}</p>
              )}
            </div>

            {/* Transaction Details */}
            <div className="grid grid-cols-2 gap-x-2 gap-y-1 border-b border-dashed border-espresso/30 py-2.5 text-[10px]">
              <div>
                <span className="text-text-muted">Bill: </span>
                <span className="font-bold text-espresso">{snap.bill_number || bill.bill_number}</span>
              </div>
              <div className="text-right">
                <span className="text-text-muted">Order: </span>
                <span className="font-bold text-espresso">{snap.order_number || bill.order_number}</span>
              </div>
              <div>
                <span className="text-text-muted">Date: </span>
                <span>{dateStr}</span>
              </div>
              <div className="text-right">
                <span className="text-text-muted">Time: </span>
                <span>{timeStr}</span>
              </div>
              <div>
                <span className="text-text-muted">Table: </span>
                <span className="font-bold">{snap.table_number || bill.table_number}</span>
              </div>
              <div className="text-right">
                {(snap.customer_name || bill.customer_name) && (
                  <>
                    <span className="text-text-muted">Guest: </span>
                    <span className="font-semibold">{snap.customer_name || bill.customer_name}</span>
                  </>
                )}
              </div>
            </div>

            {/* Ordered Items Table */}
            <div className="border-b border-dashed border-espresso/30 py-2.5">
              <div className="mb-1.5 grid grid-cols-[1fr_30px_auto] gap-2 border-b border-dashed border-espresso/20 pb-1 text-[10px] font-bold uppercase tracking-wider text-text-muted">
                <span>Item</span>
                <span className="text-center">Qty</span>
                <span className="text-right">Amount</span>
              </div>
              <ul className="space-y-2 text-[11px]">
                {items.map((item, idx) => (
                  <li key={idx} className="grid grid-cols-[1fr_30px_auto] items-start gap-2">
                    <div className="min-w-0 break-words">
                      <p className="font-semibold text-espresso">{item.item_name}</p>
                      {(item.variant_label || (item.addon_labels?.length ?? 0) > 0 || (item.combo_labels?.length ?? 0) > 0) && (
                        <p className="text-[10px] text-text-muted">
                          {[item.variant_label, ...(item.addon_labels ?? []), ...(item.combo_labels ?? [])]
                            .filter(Boolean)
                            .join(' · ')}
                        </p>
                      )}
                      {item.specifications && (
                        <p className="text-[10px] italic text-text-muted">Note: {item.specifications}</p>
                      )}
                    </div>
                    <span className="text-center tabular-nums">{item.quantity}</span>
                    <span className="shrink-0 text-right font-semibold tabular-nums">
                      {formatReceiptMinor(item.line_total_minor, currency)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>

            {/* Financial Summary */}
            <div className="space-y-1 border-b border-dashed border-espresso/30 py-2.5 text-[11px]">
              <div className="flex justify-between">
                <span className="text-text-muted">Subtotal</span>
                <span className="tabular-nums">{formatReceiptMinor(subtotal, currency)}</span>
              </div>
              {discount > 0 && (
                <div className="flex justify-between text-herb">
                  <span className="min-w-0 pr-2">
                    Discount{snap.discount_reason ? ` (${snap.discount_reason})` : ''}
                  </span>
                  <span className="shrink-0 tabular-nums">-{formatReceiptMinor(discount, currency)}</span>
                </div>
              )}
              {serviceCharge > 0 && (
                <div className="flex justify-between">
                  <span className="text-text-muted">Service Charge</span>
                  <span className="tabular-nums">{formatReceiptMinor(serviceCharge, currency)}</span>
                </div>
              )}
              {taxes.map((t, idx) => (
                <div key={idx} className="flex justify-between">
                  <span className="text-text-muted">
                    {t.name} ({formatBpsPercent(t.bps)}{snap.tax_inclusive ? ' incl.' : ''})
                  </span>
                  <span className="tabular-nums">{formatReceiptMinor(t.amount_minor, currency)}</span>
                </div>
              ))}
              {roundOff !== 0 && (
                <div className="flex justify-between">
                  <span className="text-text-muted">Round-off</span>
                  <span className="tabular-nums">
                    {roundOff > 0 ? '+' : ''}
                    {formatReceiptMinor(roundOff, currency)}
                  </span>
                </div>
              )}
              <div className="mt-1 flex justify-between border-y border-espresso py-1.5 text-[13px] font-bold text-espresso">
                <span>GRAND TOTAL</span>
                <span className="tabular-nums">{formatReceiptMinor(grandTotal, currency)}</span>
              </div>
            </div>

            {/* Payment info shown ONLY when reliable existing records exist */}
            <div className="border-b border-dashed border-espresso/30 py-2.5 text-[10px]">
              {hasPayments ? (
                <div className="space-y-1">
                  <p className="font-bold uppercase tracking-wider text-text-muted">Payments Received</p>
                  {bill.payments.map((p) => (
                    <div key={p.id} className="flex justify-between gap-2">
                      <span className="min-w-0 break-words">
                        {paymentMethodLabel(p.method)}
                        {p.reference_code ? ` · ${p.reference_code}` : ''}
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums">
                        {formatReceiptMinor(p.amount_minor, currency)}
                      </span>
                    </div>
                  ))}
                  {bill.refunds.map((r) => (
                    <div key={r.id} className="flex justify-between gap-2 text-paprika-dark">
                      <span>Refund ({paymentMethodLabel(r.method)}) · {r.reason}</span>
                      <span className="shrink-0 tabular-nums">-{formatReceiptMinor(r.amount_minor, currency)}</span>
                    </div>
                  ))}
                  <div className="flex justify-between border-t border-border/60 pt-1 font-bold text-espresso">
                    <span>Amount Paid</span>
                    <span className="tabular-nums">{formatReceiptMinor(bill.paid_minor, currency)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Outstanding Balance</span>
                    <span className="tabular-nums">{formatReceiptMinor(bill.outstanding_minor, currency)}</span>
                  </div>
                </div>
              ) : (
                <p className="text-center font-bold uppercase tracking-wide text-espresso">
                  Status: {bill.status === 'draft' ? 'Draft Bill' : bill.status === 'void' ? 'Voided' : 'Bill Finalized'}
                </p>
              )}
            </div>

            {/* Optional split summary */}
            {splitShares.length > 0 && (
              <div className="border-b border-dashed border-espresso/30 py-2.5 text-[10px]">
                <p className="mb-1 font-bold uppercase tracking-wider text-text-muted">
                  Split Summary ({bill.split_config?.mode === 'by_item' ? 'By Item' : 'Equal'})
                </p>
                {splitShares.map((s, idx) => (
                  <div key={idx} className="flex justify-between">
                    <span>{s.label}</span>
                    <span className="tabular-nums font-semibold">{formatReceiptMinor(s.amount_minor, currency)}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Configurable Footer */}
            <div className="pt-3 text-center text-[10px] text-text-muted">
              <p className="font-bold text-espresso">
                {rest.receipt_footer || 'Thank you for dining with us!'}
              </p>
              {rest.receipt_return_message && <p className="mt-0.5">{rest.receipt_return_message}</p>}
              {rest.receipt_terms && <p className="mt-1 text-[9px]">{rest.receipt_terms}</p>}
              {rest.website && <p className="mt-0.5 text-[9px]">{rest.website}</p>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
