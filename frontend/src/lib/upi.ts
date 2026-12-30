/**
 * Direct-to-owner UPI helpers.
 *
 * Guests pay the restaurant owner's UPI ID directly from their own UPI app.
 * Palate never processes, holds, or verifies the payment — staff confirm
 * receipt and record it with the existing manual `upi_offline` flow.
 */

export const UPI_ID_PATTERN = /^[a-zA-Z0-9._-]{2,}@[a-zA-Z]{2,}$/;

export function isValidUpiId(value: string): boolean {
  const cleaned = value.trim();
  return cleaned.length > 0 && !/\s/.test(cleaned) && UPI_ID_PATTERN.test(cleaned);
}

/** Format integer minor units (paise) as a plain 2-decimal UPI amount. */
export function upiAmountFromMinor(amountMinor: number): string {
  const abs = Math.abs(Math.trunc(amountMinor));
  const major = Math.floor(abs / 100);
  const frac = abs % 100;
  return `${amountMinor < 0 ? '-' : ''}${major}.${String(frac).padStart(2, '0')}`;
}

export interface UpiPayParams {
  upiId: string;
  payeeName?: string | null;
  amountMinor?: number | null;
  note?: string | null;
}

/** Build a `upi://pay` deep link understood by UPI apps and QR scanners. */
export function buildUpiPayUri({ upiId, payeeName, amountMinor, note }: UpiPayParams): string {
  const params = new URLSearchParams();
  params.set('pa', upiId.trim());
  if (payeeName?.trim()) params.set('pn', payeeName.trim());
  if (amountMinor != null && amountMinor > 0) {
    params.set('am', upiAmountFromMinor(amountMinor));
  }
  params.set('cu', 'INR');
  if (note?.trim()) params.set('tn', note.trim().slice(0, 80));
  return `upi://pay?${params.toString()}`;
}
