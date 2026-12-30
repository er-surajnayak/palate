'use client';

import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  CreditCard,
  Download,
  Loader2,
  MapPin,
  Phone,
  Printer,
  ReceiptText,
  ShieldCheck,
  X,
} from 'lucide-react';
import {
  API_BASE_URL,
  ApiError,
  apiFetchBlob,
  type ReceiptDocumentResponse,
} from '@/lib/api-client';
import { GuestUpiPayment } from '@/components/customer/GuestUpiPayment';
import {
  formatBpsPercent,
  formatReceiptMinor,
  paymentMethodLabel,
} from '@/components/billing/billing-utils';

export type GuestReceiptPaperSize = '80mm' | '58mm' | 'a4';

export interface GuestReceiptModalProps {
  open: boolean;
  receipt: ReceiptDocumentResponse | null;
  orderClosed: boolean;
  pdfEndpoint: string | null;
  orderSessionToken: string | null;
  onClose: () => void;
}

export function GuestReceiptModal({
  open,
  receipt,
  orderClosed,
  pdfEndpoint,
  orderSessionToken,
  onClose,
}: GuestReceiptModalProps) {
  const [paper, setPaper] = useState<GuestReceiptPaperSize>('80mm');
  const [downloading, setDownloading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !receipt) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setPdfError(null);
        onClose();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, receipt, onClose]);

  const handleClose = () => {
    setPdfError(null);
    onClose();
  };

  if (!open || !receipt) return null;

  const rest = receipt.restaurant;
  const currency = receipt.currency || 'INR';
  const locationLine = [rest.address, rest.city, rest.state, rest.pin_code]
    .filter(Boolean)
    .join(', ');
  const logoSrc = rest.logo_url
    ? rest.logo_url.startsWith('http')
      ? rest.logo_url
      : `${API_BASE_URL}${rest.logo_url}`
    : null;
  const isPaid = receipt.bill_status === 'paid';
  const isRefunded = receipt.bill_status === 'refunded';

  const handleDownloadPdf = async () => {
    if (!pdfEndpoint || !orderSessionToken) return;
    setDownloading(true);
    setPdfError(null);
    try {
      const sep = pdfEndpoint.includes('?') ? '&' : '?';
      const blob = await apiFetchBlob(`${pdfEndpoint}${sep}paper=${paper}`, {
        skipAuth: true,
        headers: { 'X-Palate-Order-Session': orderSessionToken },
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `receipt-${receipt.bill_number}-${paper}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setPdfError(
        err instanceof ApiError ? err.message : 'Could not download receipt PDF. Please try again.'
      );
    } finally {
      setDownloading(false);
    }
  };

  const paperWidthClass =
    paper === '58mm' ? 'max-w-[280px]' : paper === 'a4' ? 'max-w-xl' : 'max-w-[390px]';

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="guest-receipt-title"
      data-testid="guest-receipt-modal"
      className="fixed inset-0 z-50 flex items-end justify-center bg-[#241C18]/55 p-0 backdrop-blur-[3px] sm:items-center sm:p-4 print:static print:bg-white print:p-0"
      onClick={(e) => {
        if (e.target === e.currentTarget) handleClose();
      }}
    >
      <div className="flex max-h-[94dvh] w-full max-w-2xl flex-col overflow-hidden rounded-t-[28px] border border-[#EADDD0] bg-[#FAF7F2] text-[#241C18] shadow-2xl sm:rounded-[28px] print:max-h-none print:max-w-full print:overflow-visible print:rounded-none print:border-0 print:bg-white print:shadow-none">
        {/* Top Modal Header (hidden on print) */}
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-[#EADDD0] bg-[#FFFFFF] px-4 py-4 sm:px-6 print:hidden">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                  isPaid
                    ? 'bg-[#536B50]/12 text-[#536B50]'
                    : 'bg-[#A83F28]/10 text-[#A83F28]'
                }`}
              >
                {isPaid || orderClosed ? (
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
                ) : (
                  <ReceiptText className="h-3.5 w-3.5" aria-hidden />
                )}
                {isPaid
                  ? 'Paid · Final Receipt'
                  : orderClosed
                    ? 'Final Receipt Ready'
                    : 'Bill Generated'}
              </span>
            </div>
            <h2
              id="guest-receipt-title"
              className="guest-display mt-1.5 text-2xl font-semibold tracking-tight text-[#241C18]"
            >
              Your Receipt
            </h2>
            <p className="mt-0.5 text-xs text-[#665E57]">
              {orderClosed
                ? 'Thank you for dining with us. Save or print your itemized receipt below.'
                : 'Your itemized bill has been prepared by the restaurant.'}
            </p>
          </div>
          <button
            type="button"
            aria-label="Close receipt"
            onClick={handleClose}
            className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-[#EADDD0] bg-[#FAF7F2] text-[#665E57] transition hover:border-[#241C18]/30 hover:text-[#241C18]"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        {/* Paper Size Toolbar (hidden on print) */}
        <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-[#EADDD0]/80 bg-[#FAF7F2] px-4 py-2.5 sm:px-6 print:hidden">
          <div
            role="group"
            aria-label="Receipt paper size"
            className="inline-flex rounded-full border border-[#EADDD0] bg-[#FFFFFF] p-0.5"
          >
            {(['80mm', '58mm', 'a4'] as const).map((sz) => (
              <button
                key={sz}
                type="button"
                aria-pressed={paper === sz}
                onClick={() => setPaper(sz)}
                className={`rounded-full px-3 py-1 text-[11px] font-semibold uppercase tracking-wide transition ${
                  paper === sz
                    ? 'bg-[#241C18] text-[#FAF7F2]'
                    : 'text-[#665E57] hover:bg-[#EADDD0]/45 hover:text-[#241C18]'
                }`}
              >
                {sz}
              </button>
            ))}
          </div>
          <div className="hidden items-center gap-2 sm:flex">
            {pdfEndpoint && orderSessionToken && (
              <button
                type="button"
                disabled={downloading}
                onClick={() => void handleDownloadPdf()}
                className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-[#EADDD0] bg-[#FFFFFF] px-3.5 text-xs font-semibold text-[#241C18] transition hover:border-[#241C18]/30 hover:bg-[#EADDD0]/30 disabled:opacity-60"
              >
                {downloading ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden />
                ) : (
                  <Download className="h-3.5 w-3.5" aria-hidden />
                )}
                Download PDF
              </button>
            )}
            <button
              type="button"
              onClick={() => window.print()}
              className="inline-flex min-h-9 items-center gap-1.5 rounded-full bg-[#A83F28] px-4 text-xs font-semibold text-white transition hover:bg-[#8C3421]"
            >
              <Printer className="h-3.5 w-3.5" aria-hidden />
              Print Receipt
            </button>
          </div>
        </div>

        {/* Scrollable Receipt Body */}
        <div className="flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-6 print:overflow-visible print:p-0">
          {pdfError && (
            <div
              role="alert"
              className="mx-auto mb-3 max-w-xl rounded-2xl border border-[#A83F28]/35 bg-[#A83F28]/10 px-4 py-2.5 text-xs font-medium text-[#8C3421] print:hidden"
            >
              {pdfError}
            </div>
          )}

          <div className="flex justify-center">
            <article
              data-testid="guest-printable-receipt"
              data-print-surface="true"
              data-print-paper={paper}
              className={`w-full ${paperWidthClass} overflow-hidden rounded-3xl border border-[#EADDD0] bg-[#FFFFFF] text-[#241C18] shadow-[0_12px_36px_-18px_rgba(36,28,24,0.22)] transition-all print:rounded-none print:border-0 print:shadow-none`}
            >
              {/* Warm Editorial Accent Strip */}
              <div
                aria-hidden="true"
                className="h-1.5 w-full bg-gradient-to-r from-[#241C18] via-[#A83F28] to-[#536B50] print:hidden"
              />

              <div className="space-y-5 p-5 sm:p-6">
                {/* Restaurant Identity */}
                <header className="space-y-1.5 border-b border-dashed border-[#EADDD0] pb-4 text-center">
                  {logoSrc && (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img
                      src={logoSrc}
                      alt={`${rest.legal_name || rest.name} logo`}
                      className="mx-auto mb-2.5 h-12 w-12 rounded-2xl border border-[#EADDD0] object-contain p-1"
                    />
                  )}
                  <h3 className="guest-display text-2xl font-semibold leading-tight tracking-tight text-[#241C18]">
                    {rest.legal_name || rest.name}
                  </h3>
                  {rest.tagline && (
                    <p className="text-xs font-medium text-[#665E57]">{rest.tagline}</p>
                  )}
                  {locationLine && (
                    <p className="flex items-center justify-center gap-1 pt-0.5 text-[11px] leading-relaxed text-[#665E57]">
                      <MapPin className="h-3 w-3 shrink-0 text-[#A83F28]/75" aria-hidden />
                      <span>{locationLine}</span>
                    </p>
                  )}
                  {rest.phone && (
                    <p className="flex items-center justify-center gap-1 text-[11px] text-[#665E57]">
                      <Phone className="h-3 w-3 shrink-0 text-[#665E57]" aria-hidden />
                      <span className="tabular-nums">{rest.phone}</span>
                    </p>
                  )}
                  {rest.gstin && (
                    <div className="pt-1.5">
                      <span className="inline-flex items-center gap-1 rounded-full border border-[#EADDD0] bg-[#FAF7F2] px-2.5 py-0.5 text-[10px] font-bold uppercase tracking-wider text-[#241C18]">
                        <ShieldCheck className="h-3 w-3 text-[#536B50]" aria-hidden />
                        GSTIN: {rest.gstin}
                      </span>
                    </div>
                  )}
                  {rest.receipt_header && (
                    <p className="pt-1.5 text-[11px] font-medium uppercase tracking-[0.12em] text-[#A83F28]">
                      {rest.receipt_header}
                    </p>
                  )}
                </header>

                {/* Transaction Metadata Grid */}
                <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 rounded-2xl bg-[#FAF7F2] px-3.5 py-3 text-xs">
                  <div>
                    <dt className="text-[10px] font-semibold uppercase tracking-wider text-[#665E57]">
                      Receipt No
                    </dt>
                    <dd className="mt-0.5 font-bold tabular-nums text-[#241C18]">
                      {receipt.bill_number}
                    </dd>
                  </div>
                  <div className="text-right">
                    <dt className="text-[10px] font-semibold uppercase tracking-wider text-[#665E57]">
                      Order No
                    </dt>
                    <dd className="mt-0.5 font-bold tabular-nums text-[#241C18]">
                      {receipt.order_number}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[10px] font-semibold uppercase tracking-wider text-[#665E57]">
                      Table
                    </dt>
                    <dd className="mt-0.5 font-semibold text-[#241C18]">{receipt.table_number}</dd>
                  </div>
                  <div className="text-right">
                    <dt className="text-[10px] font-semibold uppercase tracking-wider text-[#665E57]">
                      Date &amp; Time
                    </dt>
                    <dd className="mt-0.5 font-medium tabular-nums text-[#241C18]">
                      {receipt.display_date} · {receipt.display_time}
                    </dd>
                  </div>
                  {receipt.customer_name && (
                    <div className="col-span-2 border-t border-[#EADDD0]/80 pt-2">
                      <dt className="inline text-[10px] font-semibold uppercase tracking-wider text-[#665E57]">
                        Guest:{' '}
                      </dt>
                      <dd className="inline font-semibold text-[#241C18]">
                        {receipt.customer_name}
                      </dd>
                    </div>
                  )}
                </dl>

                {/* Itemized Dishes */}
                <section aria-label="Order items" className="space-y-2.5 border-b border-dashed border-[#EADDD0] pb-4">
                  <div className="grid grid-cols-[1fr_auto] gap-3 text-[10px] font-bold uppercase tracking-[0.14em] text-[#665E57]">
                    <span>Items ({receipt.items.reduce((s, it) => s + it.quantity, 0)})</span>
                    <span className="text-right">Amount</span>
                  </div>
                  <ul className="divide-y divide-[#EADDD0]/55">
                    {receipt.items.map((item, idx) => (
                      <li
                        key={idx}
                        className="grid grid-cols-[1fr_auto] items-start gap-3 py-2.5 first:pt-1 last:pb-0"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <p className="text-[13px] font-semibold leading-snug text-[#241C18]">
                            {item.item_name}
                          </p>
                          {(item.variant_label ||
                            item.addon_labels.length > 0 ||
                            item.combo_labels.length > 0) && (
                            <p className="text-[11px] leading-snug text-[#665E57]">
                              {[item.variant_label, ...item.addon_labels, ...item.combo_labels]
                                .filter(Boolean)
                                .join(' · ')}
                            </p>
                          )}
                          {item.specifications && (
                            <p className="text-[11px] italic text-[#665E57]">
                              Note: {item.specifications}
                            </p>
                          )}
                          <p className="text-[11px] tabular-nums text-[#665E57]">
                            {item.quantity} × {formatReceiptMinor(item.unit_price_minor, currency)}
                          </p>
                        </div>
                        <span className="shrink-0 text-right text-[13px] font-semibold tabular-nums text-[#241C18]">
                          {formatReceiptMinor(item.line_total_minor, currency)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </section>

                {/* Exact Totals & Taxes Breakdown */}
                <section aria-label="Totals breakdown" className="space-y-2 text-xs">
                  <div className="flex items-center justify-between gap-2 text-[#665E57]">
                    <span>Subtotal</span>
                    <span className="font-medium tabular-nums text-[#241C18]">
                      {formatReceiptMinor(receipt.subtotal_minor, currency)}
                    </span>
                  </div>

                  {receipt.discount_minor > 0 && (
                    <div className="flex items-center justify-between gap-2 text-[#536B50]">
                      <span className="min-w-0 truncate">
                        Discount
                        {receipt.discount_type === 'percent' && receipt.discount_bps > 0
                          ? ` (${formatBpsPercent(receipt.discount_bps)})`
                          : ''}
                        {receipt.discount_reason ? ` · ${receipt.discount_reason}` : ''}
                      </span>
                      <span className="shrink-0 font-semibold tabular-nums">
                        −{formatReceiptMinor(receipt.discount_minor, currency)}
                      </span>
                    </div>
                  )}

                  {receipt.service_charge_minor > 0 && (
                    <div className="flex items-center justify-between gap-2 text-[#665E57]">
                      <span>Service charge</span>
                      <span className="font-medium tabular-nums text-[#241C18]">
                        {formatReceiptMinor(receipt.service_charge_minor, currency)}
                      </span>
                    </div>
                  )}

                  {receipt.tax_breakdown.map((tax, idx) => (
                    <div key={idx} className="flex items-center justify-between gap-2 text-[#665E57]">
                      <span>
                        {tax.name} ({formatBpsPercent(tax.bps)}
                        {receipt.tax_inclusive ? ' incl.' : ''})
                      </span>
                      <span className="font-medium tabular-nums text-[#241C18]">
                        {formatReceiptMinor(tax.amount_minor, currency)}
                      </span>
                    </div>
                  ))}

                  {receipt.round_off_minor !== 0 && (
                    <div className="flex items-center justify-between gap-2 text-[#665E57]">
                      <span>Round-off</span>
                      <span className="font-medium tabular-nums text-[#241C18]">
                        {receipt.round_off_minor > 0 ? '+' : ''}
                        {formatReceiptMinor(receipt.round_off_minor, currency)}
                      </span>
                    </div>
                  )}

                  <div className="mt-3 flex items-baseline justify-between gap-3 rounded-2xl border border-[#241C18]/12 bg-[#FAF7F2] px-4 py-3">
                    <span className="text-xs font-bold uppercase tracking-[0.14em] text-[#241C18]">
                      Grand Total
                    </span>
                    <span
                      data-testid="guest-receipt-grand-total"
                      className="guest-display text-2xl font-semibold tabular-nums text-[#241C18]"
                    >
                      {formatReceiptMinor(receipt.grand_total_minor, currency)}
                    </span>
                  </div>
                </section>

                {/* Settlement / Payment Records */}
                <section className="rounded-2xl border border-[#EADDD0] bg-[#FFFFFF] px-4 py-3 text-xs">
                  {receipt.has_payment_records ? (
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="inline-flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-[0.14em] text-[#665E57]">
                          <CreditCard className="h-3.5 w-3.5" aria-hidden />
                          Payments Recorded
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            isPaid
                              ? 'bg-[#536B50]/12 text-[#536B50]'
                              : isRefunded
                                ? 'bg-[#A83F28]/10 text-[#A83F28]'
                                : 'bg-[#EADDD0]/60 text-[#241C18]'
                          }`}
                        >
                          {receipt.bill_status_label}
                        </span>
                      </div>
                      <div className="space-y-1.5">
                        {receipt.payments.map((p, idx) => (
                          <div key={idx} className="flex items-center justify-between gap-2">
                            <span className="min-w-0 break-words text-[#665E57]">
                              {p.method_label || paymentMethodLabel(p.method)}
                              {p.reference_code ? ` · ${p.reference_code}` : ''}
                            </span>
                            <span className="shrink-0 font-semibold tabular-nums text-[#241C18]">
                              {formatReceiptMinor(p.amount_minor, currency)}
                            </span>
                          </div>
                        ))}
                      </div>
                      <div className="space-y-1 border-t border-dashed border-[#EADDD0] pt-2">
                        <div className="flex justify-between font-semibold text-[#241C18]">
                          <span>Amount Paid</span>
                          <span className="tabular-nums">
                            {formatReceiptMinor(receipt.paid_minor, currency)}
                          </span>
                        </div>
                        {receipt.refunded_minor > 0 && (
                          <div className="flex justify-between text-[#A83F28]">
                            <span>Refunded</span>
                            <span className="tabular-nums">
                              −{formatReceiptMinor(receipt.refunded_minor, currency)}
                            </span>
                          </div>
                        )}
                        <div className="flex justify-between text-[#665E57]">
                          <span>Balance Due</span>
                          <span className="font-semibold tabular-nums text-[#241C18]">
                            {formatReceiptMinor(receipt.outstanding_minor, currency)}
                          </span>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2 text-[#241C18]">
                        <Clock className="h-4 w-4 shrink-0 text-[#A83F28]" aria-hidden />
                        <div>
                          <p className="font-semibold">{receipt.bill_status_label}</p>
                          <p className="text-[11px] text-[#665E57]">
                            Please settle at your table or counter.
                          </p>
                        </div>
                      </div>
                    </div>
                  )}
                </section>

                {/* Direct-to-owner UPI (only when owner enabled it) */}
                {receipt.upi_payment && receipt.upi_payment.amount_minor > 0 && (
                  <GuestUpiPayment
                    upiPayment={receipt.upi_payment}
                    billNumber={receipt.bill_number}
                  />
                )}

                {/* Optional Split Summary */}
                {receipt.split_shares.length > 0 && (
                  <section className="rounded-2xl border border-dashed border-[#EADDD0] px-4 py-3 text-xs">
                    <p className="mb-2 text-[10px] font-bold uppercase tracking-[0.14em] text-[#665E57]">
                      Split Summary ({receipt.split_mode === 'by_item' ? 'By Item' : 'Equal'})
                    </p>
                    <div className="space-y-1">
                      {receipt.split_shares.map((share, idx) => (
                        <div key={idx} className="flex items-center justify-between gap-2">
                          <span className="text-[#665E57]">{share.label}</span>
                          <span className="font-semibold tabular-nums text-[#241C18]">
                            {formatReceiptMinor(share.amount_minor, currency)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </section>
                )}

                {/* Editorial Footer */}
                <footer className="space-y-1 border-t border-dashed border-[#EADDD0] pt-4 text-center">
                  <p className="guest-display text-base font-medium text-[#241C18]">
                    {rest.receipt_footer || 'Thank you for dining with us!'}
                  </p>
                  {rest.receipt_return_message && (
                    <p className="text-xs text-[#665E57]">{rest.receipt_return_message}</p>
                  )}
                  {rest.receipt_terms && (
                    <p className="pt-1 text-[10px] leading-relaxed text-[#665E57]/85">
                      {rest.receipt_terms}
                    </p>
                  )}
                  {rest.website && (
                    <p className="text-[10px] font-medium text-[#665E57]/85">{rest.website}</p>
                  )}
                  <p className="pt-2 text-[9px] font-bold uppercase tracking-[0.22em] text-[#665E57]/60">
                    palate.
                  </p>
                </footer>
              </div>
            </article>
          </div>
        </div>

        {/* Sticky Mobile Action Bar (hidden on print) */}
        <div className="safe-pb flex shrink-0 items-center gap-2 border-t border-[#EADDD0] bg-[#FFFFFF] px-4 py-3 sm:justify-end sm:px-6 print:hidden">
          {pdfEndpoint && orderSessionToken && (
            <button
              type="button"
              disabled={downloading}
              onClick={() => void handleDownloadPdf()}
              className="inline-flex min-h-11 flex-1 items-center justify-center gap-1.5 rounded-full border border-[#EADDD0] bg-[#FAF7F2] px-4 text-xs font-semibold text-[#241C18] transition hover:bg-[#EADDD0]/40 disabled:opacity-60 sm:hidden"
            >
              {downloading ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
              ) : (
                <Download className="h-4 w-4" aria-hidden />
              )}
              PDF
            </button>
          )}
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex min-h-11 flex-1 items-center justify-center gap-1.5 rounded-full bg-[#A83F28] px-4 text-xs font-semibold text-white transition hover:bg-[#8C3421] sm:hidden"
          >
            <Printer className="h-4 w-4" aria-hidden />
            Print
          </button>
          <button
            type="button"
            onClick={handleClose}
            className="inline-flex min-h-11 items-center justify-center rounded-full border border-[#EADDD0] bg-[#FFFFFF] px-5 text-xs font-semibold text-[#241C18] transition hover:border-[#241C18]/30 hover:bg-[#FAF7F2]"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
}
