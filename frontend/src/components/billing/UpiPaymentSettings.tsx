'use client';

import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Smartphone } from 'lucide-react';
import { buildUpiPayUri, isValidUpiId } from '@/lib/upi';

export interface UpiPaymentSettingsProps {
  acceptUpiPayments: boolean;
  upiId: string;
  upiPayeeName: string;
  disabled?: boolean;
  onChange: (next: {
    acceptUpiPayments: boolean;
    upiId: string;
    upiPayeeName: string;
  }) => void;
}

const inputClass =
  'mt-1.5 min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso placeholder:text-text-muted/70 outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20 disabled:opacity-60';

/**
 * Owner settings for direct-to-owner UPI payments. Guests pay this UPI ID
 * directly; Palate does not process or verify payments — staff confirm
 * receipt and record the existing manual UPI payment.
 */
export function UpiPaymentSettings({
  acceptUpiPayments,
  upiId,
  upiPayeeName,
  disabled = false,
  onChange,
}: UpiPaymentSettingsProps) {
  const [qrSrc, setQrSrc] = useState<string>('');
  const upiIdValid = isValidUpiId(upiId);
  const showError = upiId.trim().length > 0 && !upiIdValid;
  const showMissing = acceptUpiPayments && upiId.trim().length === 0;

  useEffect(() => {
    let active = true;
    if (!upiIdValid) return;
    QRCode.toDataURL(
      buildUpiPayUri({ upiId, payeeName: upiPayeeName || null }),
      { width: 220, margin: 2, errorCorrectionLevel: 'M' }
    )
      .then((dataUrl) => {
        if (active) setQrSrc(dataUrl);
      })
      .catch(() => {
        if (active) setQrSrc('');
      });
    return () => {
      active = false;
    };
  }, [upiId, upiIdValid, upiPayeeName]);

  return (
    <section
      aria-label="Direct UPI payments"
      data-testid="upi-payment-settings"
      className="space-y-4 border-t border-border pt-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="inline-flex items-center gap-2 font-display text-lg font-medium text-espresso">
            <Smartphone className="h-4.5 w-4.5 text-paprika" aria-hidden />
            Direct UPI payments
          </h2>
          <p className="mt-1 max-w-xl text-xs leading-5 text-text-muted">
            Guests pay your UPI directly from their bill. Palate does not process or verify
            payments — staff confirm receipt, then record the UPI payment on the bill.
          </p>
        </div>
        <label className="inline-flex items-center gap-2 text-sm font-medium text-espresso">
          <input
            type="checkbox"
            data-testid="upi-accept-toggle"
            disabled={disabled}
            checked={acceptUpiPayments}
            onChange={(e) =>
              onChange({ acceptUpiPayments: e.target.checked, upiId, upiPayeeName })
            }
            className="h-4 w-4 accent-paprika"
          />
          Accept UPI on guest bills
        </label>
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <label className="text-xs font-semibold text-espresso">
          UPI ID
          <input
            type="text"
            data-testid="upi-id-input"
            disabled={disabled}
            value={upiId}
            onChange={(e) =>
              onChange({ acceptUpiPayments, upiId: e.target.value, upiPayeeName })
            }
            placeholder="restaurant@okhdfcbank"
            autoComplete="off"
            spellCheck={false}
            aria-invalid={showError || showMissing}
            className={`${inputClass} font-mono`}
          />
          {showError && (
            <span role="alert" className="mt-1 block text-[11px] font-medium text-paprika">
              Enter a valid UPI ID, for example restaurant@okhdfcbank.
            </span>
          )}
          {showMissing && (
            <span role="alert" className="mt-1 block text-[11px] font-medium text-paprika">
              Add a UPI ID before accepting direct UPI payments.
            </span>
          )}
        </label>
        <label className="text-xs font-semibold text-espresso">
          Payee name (shown in guest&apos;s UPI app)
          <input
            type="text"
            data-testid="upi-payee-name-input"
            disabled={disabled}
            value={upiPayeeName}
            onChange={(e) =>
              onChange({ acceptUpiPayments, upiId, upiPayeeName: e.target.value })
            }
            placeholder="Your Restaurant"
            maxLength={255}
            className={inputClass}
          />
        </label>
      </div>

      {upiIdValid && qrSrc && (
        <div className="flex items-center gap-4 rounded-2xl border border-border bg-porcelain p-4">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={qrSrc}
            alt={`UPI QR preview for ${upiId.trim()}`}
            data-testid="upi-qr-preview"
            className="h-24 w-24 rounded-xl border border-border bg-white p-1"
          />
          <div className="min-w-0 text-xs leading-5 text-text-muted">
            <p className="font-semibold text-espresso">Guest QR preview</p>
            <p className="break-all font-mono">{upiId.trim()}</p>
            <p>
              Scan to verify it opens your UPI account
              {upiPayeeName.trim() ? ` (${upiPayeeName.trim()})` : ''} before saving.
            </p>
          </div>
        </div>
      )}
    </section>
  );
}
