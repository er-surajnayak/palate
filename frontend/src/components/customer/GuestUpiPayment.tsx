'use client';

import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import { Smartphone } from 'lucide-react';
import { formatReceiptMinor } from '@/components/billing/billing-utils';
import { buildUpiPayUri } from '@/lib/upi';

export interface GuestUpiPaymentInfo {
  upi_id: string;
  payee_name?: string | null;
  amount_minor: number;
  currency?: string;
}

export interface GuestUpiPaymentProps {
  upiPayment: GuestUpiPaymentInfo;
  billNumber: string;
}

/**
 * Guest "Pay via UPI" panel on the session-scoped receipt. The guest pays
 * the restaurant directly; Palate does not process or verify the payment.
 */
export function GuestUpiPayment({ upiPayment, billNumber }: GuestUpiPaymentProps) {
  const [qrSrc, setQrSrc] = useState<string>('');
  const currency = upiPayment.currency || 'INR';
  const payUri = buildUpiPayUri({
    upiId: upiPayment.upi_id,
    payeeName: upiPayment.payee_name,
    amountMinor: upiPayment.amount_minor,
    note: `Bill ${billNumber}`,
  });

  useEffect(() => {
    let active = true;
    QRCode.toDataURL(payUri, { width: 260, margin: 2, errorCorrectionLevel: 'M' })
      .then((dataUrl) => {
        if (active) setQrSrc(dataUrl);
      })
      .catch(() => {
        if (active) setQrSrc('');
      });
    return () => {
      active = false;
    };
  }, [payUri]);

  if (upiPayment.amount_minor <= 0) return null;

  return (
    <section
      aria-label="Pay via UPI"
      data-testid="guest-upi-payment"
      className="rounded-2xl border border-[#536B50]/30 bg-[#536B50]/6 px-4 py-4 text-center print:hidden"
    >
      <p className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.14em] text-[#536B50]">
        <Smartphone className="h-3.5 w-3.5" aria-hidden />
        Pay via UPI
      </p>
      <p className="guest-display mt-1 text-2xl font-semibold tabular-nums text-[#241C18]">
        {formatReceiptMinor(upiPayment.amount_minor, currency)}
      </p>
      {qrSrc && (
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={qrSrc}
          alt={`UPI QR to pay ${upiPayment.payee_name || upiPayment.upi_id}`}
          data-testid="guest-upi-qr"
          className="mx-auto mt-3 h-44 w-44 rounded-2xl border border-[#EADDD0] bg-white p-2"
        />
      )}
      <p className="mt-2 break-all font-mono text-[11px] text-[#665E57]">{upiPayment.upi_id}</p>
      <a
        href={payUri}
        data-testid="guest-upi-pay-link"
        className="mt-3 inline-flex min-h-11 items-center justify-center rounded-full bg-[#536B50] px-6 text-sm font-semibold text-white transition hover:bg-[#42573F]"
      >
        Pay {formatReceiptMinor(upiPayment.amount_minor, currency)} via UPI app
      </a>
      <p className="mx-auto mt-2.5 max-w-xs text-[11px] leading-4 text-[#665E57]">
        Pay the restaurant directly, then show staff your confirmation.
      </p>
    </section>
  );
}
