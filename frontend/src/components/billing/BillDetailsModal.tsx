'use client';

import React, { useEffect, useState } from 'react';
import {
  AlertCircle,
  CreditCard,
  Printer,
  RotateCcw,
  X,
} from 'lucide-react';
import {
  apiFetch,
  ApiError,
  type BillDetailResponse,
  type PaymentRecordResponse,
} from '@/lib/api-client';
import { useToast } from '@/context/ToastContext';
import { formatMinorUnits } from '@/lib/customer/pricing';
import {
  billStatusMeta,
  generateClientRequestId,
  minorToInputString,
  parseCurrencyToMinor,
  paymentMethodLabel,
  paymentStatusMeta,
} from './billing-utils';

export interface BillDetailsModalProps {
  restaurantId: string;
  bill: BillDetailResponse | null;
  canRefund: boolean;
  onClose: () => void;
  onBillUpdated: (updated: BillDetailResponse) => void;
  onOpenRecordPayment: (bill: BillDetailResponse) => void;
  onOpenReceipt: (bill: BillDetailResponse) => void;
}

export function BillDetailsModal(props: BillDetailsModalProps) {
  if (!props.bill) return null;
  return <BillDetailsModalInner key={props.bill.id} {...props} bill={props.bill} />;
}

function BillDetailsModalInner({
  restaurantId,
  bill,
  canRefund,
  onClose,
  onBillUpdated,
  onOpenRecordPayment,
  onOpenReceipt,
}: Omit<BillDetailsModalProps, 'bill'> & { bill: BillDetailResponse }) {
  const { notify } = useToast();
  const [refundPayment, setRefundPayment] = useState<PaymentRecordResponse | null>(null);
  const [refundAmountInput, setRefundAmountInput] = useState('');
  const [refundReason, setRefundReason] = useState('');
  const [refundError, setRefundError] = useState<string | null>(null);
  const [refunding, setRefunding] = useState(false);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !refunding) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [refunding, onClose]);

  const statusMeta = billStatusMeta(bill.status);
  const canAcceptMorePayment =
    (bill.status === 'finalized' || bill.status === 'partially_paid') && bill.outstanding_minor > 0;

  const startRefund = (payment: PaymentRecordResponse) => {
    setRefundPayment(payment);
    setRefundAmountInput(minorToInputString(payment.refundable_minor, bill.currency));
    setRefundReason('');
    setRefundError(null);
  };

  const handleSubmitRefund = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!refundPayment) return;
    const parsedMinor = parseCurrencyToMinor(refundAmountInput, bill.currency);
    if (parsedMinor === null || parsedMinor <= 0) {
      setRefundError('Enter a valid positive refund amount.');
      return;
    }
    if (parsedMinor > refundPayment.refundable_minor) {
      setRefundError(
        `Refund cannot exceed ${formatMinorUnits(refundPayment.refundable_minor, bill.currency)}.`
      );
      return;
    }
    if (refundReason.trim().length < 2) {
      setRefundError('Enter a reason for this refund.');
      return;
    }

    setRefunding(true);
    setRefundError(null);
    try {
      const reqId = generateClientRequestId('ref');
      const updated = await apiFetch<BillDetailResponse>(
        `/api/v1/restaurants/${restaurantId}/bills/${bill.id}/refunds`,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': reqId },
          body: JSON.stringify({
            payment_record_id: refundPayment.id,
            amount_minor: parsedMinor,
            reason: refundReason.trim(),
            method: refundPayment.method,
            client_request_id: reqId,
          }),
        }
      );
      notify(
        'success',
        'Refund recorded',
        `${formatMinorUnits(parsedMinor, bill.currency)} refunded on ${bill.bill_number}`
      );
      setRefundPayment(null);
      onBillUpdated(updated);
    } catch (err) {
      setRefundError(err instanceof ApiError ? err.message : 'Could not record refund.');
    } finally {
      setRefunding(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="bill-details-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget && !refunding) onClose();
      }}
    >
      <div className="max-h-[92vh] w-full max-w-4xl overflow-y-auto rounded-3xl border border-border bg-surface p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2
                id="bill-details-title"
                className="font-display text-2xl font-medium text-espresso"
              >
                {bill.bill_number}
              </h2>
              <span
                className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-bold ${statusMeta.className}`}
              >
                {statusMeta.label}
              </span>
            </div>
            <p className="mt-1 text-xs text-text-muted">
              {[bill.order_number, bill.table_number].filter(Boolean).join(' · ')}
            </p>
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            onClick={onClose}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-text-muted transition hover:bg-oat hover:text-espresso"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        {/* Totals strip */}
        <div className="mt-5 grid grid-cols-3 gap-3 rounded-2xl border border-border bg-porcelain p-4 text-center sm:text-left">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
              Total bill
            </p>
            <p className="mt-1 truncate font-display text-base font-semibold text-espresso tabular-nums sm:text-xl">
              {formatMinorUnits(bill.grand_total_minor, bill.currency)}
            </p>
          </div>
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
              Total received
            </p>
            <p className="mt-1 truncate font-display text-base font-semibold text-herb tabular-nums sm:text-xl">
              {formatMinorUnits(bill.paid_minor, bill.currency)}
            </p>
          </div>
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
              Outstanding
            </p>
            <p className="mt-1 truncate font-display text-base font-semibold text-espresso tabular-nums sm:text-xl">
              {formatMinorUnits(bill.outstanding_minor, bill.currency)}
            </p>
          </div>
        </div>

        {/* Actions */}
        <div className="mt-4 flex flex-wrap gap-2">
          {canAcceptMorePayment && (
            <button
              type="button"
              onClick={() => onOpenRecordPayment(bill)}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-paprika px-4 text-xs font-semibold text-white transition hover:bg-paprika-dark"
            >
              <CreditCard className="h-3.5 w-3.5" aria-hidden />
              Record Payment
            </button>
          )}
          <button
            type="button"
            onClick={() => onOpenReceipt(bill)}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat"
          >
            <Printer className="h-3.5 w-3.5 text-text-muted" aria-hidden />
            View / Print Receipt
          </button>
        </div>

        {/* Payment History Table */}
        <section className="mt-6" aria-labelledby="payment-history-heading">
          <h3 id="payment-history-heading" className="font-display text-lg font-medium text-espresso">
            Payment history
          </h3>
          {bill.payments.length === 0 ? (
            <p className="mt-3 rounded-2xl border border-dashed border-border bg-porcelain px-4 py-6 text-center text-xs text-text-muted">
              No payments recorded for this bill yet.
            </p>
          ) : (
            <div className="mt-3 overflow-x-auto rounded-2xl border border-border">
              <table className="w-full min-w-[560px] border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-border bg-porcelain text-[11px] font-semibold uppercase tracking-wide text-text-muted">
                    <th className="px-3.5 py-2.5">Method</th>
                    <th className="px-3.5 py-2.5">Amount</th>
                    <th className="px-3.5 py-2.5">Reference</th>
                    <th className="px-3.5 py-2.5">Recorded by</th>
                    <th className="px-3.5 py-2.5">Date &amp; time</th>
                    <th className="px-3.5 py-2.5">Status</th>
                    {canRefund && <th className="px-3.5 py-2.5 text-right">Action</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/70">
                  {bill.payments.map((p) => {
                    const pMeta = paymentStatusMeta(p.status);
                    return (
                      <tr key={p.id} data-testid={`payment-row-${p.id}`}>
                        <td className="px-3.5 py-3 font-semibold text-espresso whitespace-nowrap">
                          {paymentMethodLabel(p.method)}
                        </td>
                        <td className="px-3.5 py-3 font-semibold text-espresso tabular-nums whitespace-nowrap">
                          {formatMinorUnits(p.amount_minor, bill.currency)}
                        </td>
                        <td className="px-3.5 py-3 font-mono text-text-muted">
                          {p.reference_code || '—'}
                        </td>
                        <td className="px-3.5 py-3 text-text-muted">
                          {p.recorded_by_email || '—'}
                        </td>
                        <td className="px-3.5 py-3 text-text-muted whitespace-nowrap">
                          {new Date(p.recorded_at).toLocaleString([], {
                            month: 'short',
                            day: 'numeric',
                            hour: '2-digit',
                            minute: '2-digit',
                          })}
                        </td>
                        <td className="px-3.5 py-3 whitespace-nowrap">
                          <span
                            className={`inline-flex rounded-full border px-2 py-0.5 text-[10px] font-bold ${pMeta.className}`}
                          >
                            {pMeta.label}
                          </span>
                        </td>
                        {canRefund && (
                          <td className="px-3.5 py-3 text-right whitespace-nowrap">
                            {p.refundable_minor > 0 && (
                              <button
                                type="button"
                                onClick={() => startRefund(p)}
                                className="inline-flex items-center gap-1 rounded-full border border-paprika/30 bg-paprika/5 px-2.5 py-1 text-[11px] font-semibold text-paprika hover:bg-paprika/15"
                              >
                                <RotateCcw className="h-3 w-3" aria-hidden />
                                Refund
                              </button>
                            )}
                          </td>
                        )}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* Refund Form */}
        {refundPayment && (
          <form
            onSubmit={(e) => void handleSubmitRefund(e)}
            className="mt-5 space-y-3 rounded-2xl border border-paprika/30 bg-paprika/5 p-4"
          >
            <div className="flex items-center justify-between">
              <p className="text-xs font-bold text-espresso">
                Refund {paymentMethodLabel(refundPayment.method)} payment (max{' '}
                {formatMinorUnits(refundPayment.refundable_minor, bill.currency)})
              </p>
              <button
                type="button"
                onClick={() => setRefundPayment(null)}
                className="text-xs font-semibold text-text-muted hover:text-espresso"
              >
                Cancel
              </button>
            </div>
            {refundError && (
              <p role="alert" className="flex items-center gap-1.5 text-xs font-medium text-paprika-dark">
                <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden />
                {refundError}
              </p>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="text-xs font-semibold text-espresso">
                Refund amount ({bill.currency})
                <input
                  type="text"
                  inputMode="decimal"
                  value={refundAmountInput}
                  onChange={(e) => setRefundAmountInput(e.target.value)}
                  className="mt-1 min-h-10 w-full rounded-xl border border-border bg-surface px-3 text-sm tabular-nums"
                />
              </label>
              <label className="text-xs font-semibold text-espresso">
                Reason (required)
                <input
                  type="text"
                  value={refundReason}
                  onChange={(e) => setRefundReason(e.target.value)}
                  placeholder="e.g. Guest overcharged / cancelled item"
                  className="mt-1 min-h-10 w-full rounded-xl border border-border bg-surface px-3 text-sm font-normal"
                />
              </label>
            </div>
            <button
              type="submit"
              disabled={refunding}
              className="inline-flex min-h-9 items-center rounded-full bg-paprika px-4 text-xs font-semibold text-white hover:bg-paprika-dark disabled:opacity-60"
            >
              {refunding ? 'Processing…' : 'Confirm Refund'}
            </button>
          </form>
        )}

        {/* Refund History */}
        {bill.refunds.length > 0 && (
          <section className="mt-6" aria-labelledby="refund-history-heading">
            <h3 id="refund-history-heading" className="font-display text-lg font-medium text-espresso">
              Refund history
            </h3>
            <ul className="mt-2 divide-y divide-border rounded-2xl border border-border bg-porcelain/60">
              {bill.refunds.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-xs">
                  <div>
                    <span className="font-semibold text-paprika-dark">
                      -{formatMinorUnits(r.amount_minor, bill.currency)}
                    </span>{' '}
                    <span className="text-espresso">via {paymentMethodLabel(r.method)}</span>
                    <p className="mt-0.5 text-text-muted">{r.reason}</p>
                  </div>
                  <div className="text-right text-text-muted">
                    <div>{r.actor_email}</div>
                    <div>
                      {new Date(r.created_at).toLocaleString([], {
                        month: 'short',
                        day: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}
