'use client';

import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  ArrowLeft,
  Banknote,
  CheckCircle2,
  CreditCard,
  ShieldAlert,
  Smartphone,
  X,
} from 'lucide-react';
import { apiFetch, ApiError, type BillDetailResponse } from '@/lib/api-client';
import { useToast } from '@/context/ToastContext';
import { formatMinorUnits } from '@/lib/customer/pricing';
import {
  generateClientRequestId,
  minorToInputString,
  parseCurrencyToMinor,
  paymentMethodLabel,
  type SelectablePaymentMethod,
} from './billing-utils';

const METHODS: Array<{
  id: SelectablePaymentMethod;
  label: string;
  subtitle: string;
  Icon: React.ComponentType<{ className?: string; 'aria-hidden'?: boolean }>;
}> = [
  { id: 'cash', label: 'Cash', subtitle: 'Counter or table', Icon: Banknote },
  { id: 'upi_offline', label: 'UPI', subtitle: 'Manual verify', Icon: Smartphone },
  { id: 'card_pos', label: 'Card', subtitle: 'External POS', Icon: CreditCard },
];

export interface RecordPaymentModalProps {
  restaurantId: string;
  bill: BillDetailResponse | null;
  onClose: () => void;
  onRecorded: (updatedBill: BillDetailResponse) => void;
}

export function RecordPaymentModal({
  restaurantId,
  bill,
  onClose,
  onRecorded,
}: RecordPaymentModalProps) {
  if (!bill) return null;
  return (
    <RecordPaymentModalInner
      key={`${bill.id}:${bill.outstanding_minor}`}
      restaurantId={restaurantId}
      bill={bill}
      onClose={onClose}
      onRecorded={onRecorded}
    />
  );
}

function RecordPaymentModalInner({
  restaurantId,
  bill,
  onClose,
  onRecorded,
}: {
  restaurantId: string;
  bill: BillDetailResponse;
  onClose: () => void;
  onRecorded: (updatedBill: BillDetailResponse) => void;
}) {
  const { notify } = useToast();
  const [step, setStep] = useState<'form' | 'confirm'>('form');
  const [method, setMethod] = useState<SelectablePaymentMethod>('cash');
  const [amountInput, setAmountInput] = useState(() =>
    minorToInputString(bill.outstanding_minor, bill.currency)
  );
  const [referenceCode, setReferenceCode] = useState('');
  const [notes, setNotes] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Stable idempotency key per modal session + synchronous lock against rapid double-click
  const requestIdRef = useRef<string>('');
  const inFlightRef = useRef(false);

  useEffect(() => {
    requestIdRef.current = generateClientRequestId('pay');
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !submitting) onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [submitting, onClose]);

  const parsedMinor = parseCurrencyToMinor(amountInput, bill.currency);
  const remainingAfter =
    parsedMinor !== null ? Math.max(0, bill.outstanding_minor - parsedMinor) : null;

  const handleReview = (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (parsedMinor === null) {
      setErrorMsg('Enter a valid payment amount (e.g. 250 or 250.50).');
      return;
    }
    if (parsedMinor <= 0) {
      setErrorMsg('Payment amount must be greater than zero.');
      return;
    }
    if (parsedMinor > bill.outstanding_minor) {
      setErrorMsg(
        `Amount exceeds outstanding balance of ${formatMinorUnits(bill.outstanding_minor, bill.currency)}.`
      );
      return;
    }
    setStep('confirm');
  };

  const handleConfirmSubmit = async () => {
    if (inFlightRef.current || parsedMinor === null) return;
    inFlightRef.current = true;
    setSubmitting(true);
    setErrorMsg(null);

    if (!requestIdRef.current) {
      requestIdRef.current = generateClientRequestId('pay');
    }
    try {
      const updated = await apiFetch<BillDetailResponse>(
        `/api/v1/restaurants/${restaurantId}/bills/${bill.id}/payments`,
        {
          method: 'POST',
          headers: { 'Idempotency-Key': requestIdRef.current },
          body: JSON.stringify({
            method,
            amount_minor: parsedMinor,
            reference_code: referenceCode.trim() || null,
            notes: notes.trim() || null,
            client_request_id: requestIdRef.current,
          }),
        }
      );
      notify(
        'success',
        'Payment recorded',
        `${formatMinorUnits(parsedMinor, bill.currency)} via ${paymentMethodLabel(method)} · ${bill.bill_number}`
      );
      onRecorded(updated);
      onClose();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError ? err.message : 'Could not record payment. Please try again.'
      );
      setStep('form');
    } finally {
      inFlightRef.current = false;
      setSubmitting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="record-payment-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-espresso/45 p-4 backdrop-blur-xs"
      onClick={(e) => {
        if (e.target === e.currentTarget && !submitting) onClose();
      }}
    >
      <div className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-3xl border border-border bg-surface p-6 shadow-xl">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.16em] text-paprika">
              Manual payment recording
            </p>
            <h2
              id="record-payment-title"
              className="mt-1 font-display text-2xl font-medium text-espresso"
            >
              {step === 'form' ? 'Record Payment' : 'Confirm Payment'}
            </h2>
          </div>
          <button
            type="button"
            aria-label="Close dialog"
            disabled={submitting}
            onClick={onClose}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-text-muted transition hover:bg-oat hover:text-espresso disabled:opacity-50"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        </div>

        {/* Bill Summary */}
        <div className="mt-5 rounded-2xl border border-border bg-porcelain p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-sm font-bold text-espresso">{bill.bill_number}</p>
              <p className="text-xs text-text-muted">
                {[bill.order_number, bill.table_number].filter(Boolean).join(' · ')}
              </p>
            </div>
            <div className="text-right">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-text-muted">
                Outstanding
              </p>
              <p
                data-testid="modal-outstanding-amount"
                className="font-display text-2xl font-semibold text-espresso tabular-nums"
              >
                {formatMinorUnits(bill.outstanding_minor, bill.currency)}
              </p>
            </div>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-3 border-t border-border pt-3 text-xs">
            <div>
              <span className="text-text-muted">Total bill</span>
              <p className="mt-0.5 font-semibold text-espresso tabular-nums">
                {formatMinorUnits(bill.grand_total_minor, bill.currency)}
              </p>
            </div>
            <div className="text-right">
              <span className="text-text-muted">Already paid</span>
              <p className="mt-0.5 font-semibold text-herb tabular-nums">
                {formatMinorUnits(bill.paid_minor, bill.currency)}
              </p>
            </div>
          </div>
        </div>

        {errorMsg && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-2xl border border-paprika/40 bg-paprika/10 px-4 py-3 text-xs font-medium text-paprika-dark"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-paprika" aria-hidden />
            <span>{errorMsg}</span>
          </div>
        )}

        {step === 'form' ? (
          <form onSubmit={handleReview} className="mt-5 space-y-5" noValidate>
            {/* Payment Method */}
            <div>
              <p className="mb-2 text-xs font-semibold text-espresso">Payment method</p>
              <div className="grid grid-cols-3 gap-2.5" role="radiogroup" aria-label="Payment method">
                {METHODS.map(({ id, label, subtitle, Icon }) => {
                  const selected = method === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      role="radio"
                      aria-checked={selected}
                      data-testid={`payment-method-${id}`}
                      onClick={() => {
                        setMethod(id);
                        setErrorMsg(null);
                      }}
                      className={`flex flex-col items-center justify-center gap-1.5 rounded-2xl border px-3 py-3.5 text-center transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso ${
                        selected
                          ? 'border-paprika bg-paprika/10 text-espresso ring-1 ring-paprika/40'
                          : 'border-border bg-porcelain text-text-muted hover:border-espresso/30 hover:text-espresso'
                      }`}
                    >
                      <Icon
                        className={`h-5 w-5 ${selected ? 'text-paprika' : 'text-text-muted'}`}
                        aria-hidden
                      />
                      <span className="text-sm font-bold text-espresso">{label}</span>
                      <span className="text-[11px] leading-tight text-text-muted">{subtitle}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Honest Manual Verification Reminder for UPI & Card */}
            {method === 'upi_offline' && (
              <div
                role="note"
                className="flex items-start gap-2.5 rounded-2xl border border-espresso/15 bg-oat/55 px-4 py-3 text-xs leading-5 text-espresso"
              >
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-paprika" aria-hidden />
                <span>
                  Verify that the payment has arrived in your merchant UPI app before recording it.
                  Palate does not automatically verify offline UPI transactions.
                </span>
              </div>
            )}

            {method === 'card_pos' && (
              <div
                role="note"
                className="flex items-start gap-2.5 rounded-2xl border border-espresso/15 bg-oat/55 px-4 py-3 text-xs leading-5 text-espresso"
              >
                <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-paprika" aria-hidden />
                <span>
                  Confirm the charge succeeded on your external card POS terminal before recording
                  it here.
                </span>
              </div>
            )}

            {/* Amount */}
            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label htmlFor="payment-amount" className="text-xs font-semibold text-espresso">
                  Payment amount ({bill.currency})
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setAmountInput(minorToInputString(bill.outstanding_minor, bill.currency));
                    setErrorMsg(null);
                  }}
                  className="text-xs font-semibold text-paprika hover:text-paprika-dark"
                >
                  Fill remaining ({formatMinorUnits(bill.outstanding_minor, bill.currency)})
                </button>
              </div>
              <div className="relative">
                <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-sm font-semibold text-text-muted">
                  {bill.currency === 'INR' ? '₹' : bill.currency}
                </span>
                <input
                  id="payment-amount"
                  type="text"
                  inputMode="decimal"
                  value={amountInput}
                  onChange={(e) => {
                    setAmountInput(e.target.value);
                    if (errorMsg) setErrorMsg(null);
                  }}
                  placeholder="0.00"
                  className="min-h-12 w-full rounded-xl border border-border bg-porcelain pl-9 pr-4 text-base font-semibold text-espresso tabular-nums outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20"
                />
              </div>
            </div>

            {/* Reference code */}
            <div>
              <label htmlFor="payment-reference" className="mb-1.5 block text-xs font-semibold text-espresso">
                {method === 'upi_offline'
                  ? 'UTR / UPI transaction reference (recommended)'
                  : method === 'card_pos'
                    ? 'POS transaction reference (optional)'
                    : 'Reference code (optional)'}
              </label>
              <input
                id="payment-reference"
                type="text"
                maxLength={128}
                value={referenceCode}
                onChange={(e) => setReferenceCode(e.target.value)}
                placeholder={
                  method === 'upi_offline'
                    ? 'e.g. UTR123456789'
                    : method === 'card_pos'
                      ? 'e.g. POS-TRANSACTION-123'
                      : 'Optional receipt or slip reference'
                }
                className="min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso placeholder:text-text-muted/70 outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20"
              />
            </div>

            {/* Notes */}
            <div>
              <label htmlFor="payment-notes" className="mb-1.5 block text-xs font-semibold text-espresso">
                Notes (optional)
              </label>
              <textarea
                id="payment-notes"
                rows={2}
                maxLength={500}
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                placeholder={
                  method === 'upi_offline'
                    ? 'e.g. Verified in merchant UPI app'
                    : method === 'card_pos'
                      ? 'e.g. Paid via counter card terminal'
                      : 'e.g. Received at counter'
                }
                className="w-full rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso placeholder:text-text-muted/70 outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20"
              />
            </div>

            <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
              <button
                type="button"
                onClick={onClose}
                className="inline-flex min-h-11 items-center rounded-full px-4 text-sm font-semibold text-text-muted transition hover:bg-oat hover:text-espresso"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="inline-flex min-h-11 items-center rounded-full bg-paprika px-6 text-sm font-semibold text-white transition hover:bg-paprika-dark"
              >
                Review Payment
              </button>
            </div>
          </form>
        ) : (
          <div className="mt-5 space-y-5" data-testid="payment-confirmation-step">
            <div className="space-y-3 rounded-2xl border border-herb/30 bg-herb/8 p-4 text-sm">
              <div className="flex items-center gap-2 font-semibold text-espresso">
                <CheckCircle2 className="h-4 w-4 text-herb" aria-hidden />
                Confirm manual payment entry
              </div>
              <dl className="divide-y divide-border/60 text-xs">
                <div className="flex justify-between py-2">
                  <dt className="text-text-muted">Payment method</dt>
                  <dd className="font-bold text-espresso">{paymentMethodLabel(method)}</dd>
                </div>
                <div className="flex justify-between py-2">
                  <dt className="text-text-muted">Amount received</dt>
                  <dd className="font-bold text-espresso tabular-nums">
                    {parsedMinor !== null ? formatMinorUnits(parsedMinor, bill.currency) : '—'}
                  </dd>
                </div>
                {referenceCode.trim() && (
                  <div className="flex justify-between py-2">
                    <dt className="text-text-muted">Reference number</dt>
                    <dd className="font-mono font-semibold text-espresso">{referenceCode.trim()}</dd>
                  </div>
                )}
                {notes.trim() && (
                  <div className="flex justify-between gap-4 py-2">
                    <dt className="shrink-0 text-text-muted">Notes</dt>
                    <dd className="text-right text-espresso">{notes.trim()}</dd>
                  </div>
                )}
                <div className="flex justify-between py-2">
                  <dt className="text-text-muted">Remaining balance after payment</dt>
                  <dd className="font-bold text-herb tabular-nums">
                    {remainingAfter !== null ? formatMinorUnits(remainingAfter, bill.currency) : '—'}
                  </dd>
                </div>
              </dl>
            </div>

            <div className="flex items-center justify-between gap-2 border-t border-border pt-4">
              <button
                type="button"
                disabled={submitting}
                onClick={() => setStep('form')}
                className="inline-flex min-h-11 items-center gap-1.5 rounded-full px-4 text-sm font-semibold text-text-muted transition hover:bg-oat hover:text-espresso disabled:opacity-50"
              >
                <ArrowLeft className="h-4 w-4" aria-hidden />
                Edit
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => void handleConfirmSubmit()}
                className="inline-flex min-h-11 items-center gap-2 rounded-full bg-paprika px-6 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting && (
                  <span
                    aria-hidden
                    className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white"
                  />
                )}
                {submitting ? 'Recording…' : 'Confirm & Record Payment'}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
