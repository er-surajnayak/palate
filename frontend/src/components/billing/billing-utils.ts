/**
 * Shared formatting, integer-minor parsing, and Modern Gastronomy badge styles
 * for offline billing and payment recording (zero floating-point math).
 */

export type SelectablePaymentMethod = 'cash' | 'upi_offline' | 'card_pos';

export function minorToInputString(minor: number, currency = 'INR'): string {
  if (currency.toUpperCase() === 'JPY') return String(minor);
  const whole = Math.floor(Math.abs(minor) / 100);
  const frac = Math.abs(minor) % 100;
  const sign = minor < 0 ? '-' : '';
  return frac === 0 ? `${sign}${whole}` : `${sign}${whole}.${String(frac).padStart(2, '0')}`;
}

/**
 * Parse a decimal currency string (e.g. "250.50") directly into exact integer minor units
 * (e.g. 25050 paise) using string arithmetic — never floating-point multiplication.
 */
export function parseCurrencyToMinor(raw: string, currency = 'INR'): number | null {
  const cleaned = raw.trim().replace(/[₹,\s]/g, '');
  if (!cleaned) return null;
  if (currency.toUpperCase() === 'JPY') {
    if (!/^\d+$/.test(cleaned)) return null;
    const val = Number.parseInt(cleaned, 10);
    return Number.isSafeInteger(val) ? val : null;
  }
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(cleaned);
  if (!match) return null;
  const whole = Number.parseInt(match[1], 10);
  const fracStr = (match[2] ?? '').padEnd(2, '0');
  const frac = fracStr ? Number.parseInt(fracStr, 10) : 0;
  const total = whole * 100 + frac;
  return Number.isSafeInteger(total) ? total : null;
}

export function paymentMethodLabel(method: string): string {
  switch (method) {
    case 'cash':
      return 'Cash';
    case 'upi_offline':
      return 'UPI';
    case 'card_pos':
      return 'Card';
    default:
      return 'Other';
  }
}

export function paymentStatusMeta(status: string): { label: string; className: string } {
  switch (status) {
    case 'recorded':
      return {
        label: 'Recorded',
        className: 'border-herb/30 bg-herb/12 text-herb',
      };
    case 'refunded':
      return {
        label: 'Refunded',
        className: 'border-paprika/30 bg-paprika/10 text-paprika-dark',
      };
    case 'voided':
      return {
        label: 'Voided',
        className: 'border-border bg-oat text-text-muted',
      };
    default:
      return {
        label: status,
        className: 'border-border bg-oat text-espresso',
      };
  }
}

/**
 * Exact 2-decimal POS receipt formatter (e.g. 18000 -> "₹180.00", 12500050 -> "₹1,25,000.50")
 * using pure integer math (zero floating-point arithmetic).
 */
export function formatReceiptMinor(minor: number, currency = 'INR'): string {
  const sign = minor < 0 ? '-' : '';
  const abs = Math.abs(Math.trunc(minor));
  const code = currency.toUpperCase();
  if (code === 'JPY') {
    return `${sign}¥${abs.toLocaleString('ja-JP')}`;
  }
  const major = Math.floor(abs / 100);
  const frac = String(abs % 100).padStart(2, '0');
  const formattedMajor = major.toLocaleString(code === 'INR' ? 'en-IN' : 'en-US');
  const sym = code === 'INR' ? '₹' : code === 'USD' ? '$' : code === 'EUR' ? '€' : code === 'GBP' ? '£' : `${code} `;
  return `${sign}${sym}${formattedMajor}.${frac}`;
}

export function billStatusMeta(status: string | null | undefined): {
  label: string;
  className: string;
} {
  switch (status) {
    case 'paid':
      return {
        label: 'Paid',
        className: 'border-herb/30 bg-herb/12 text-herb',
      };
    case 'partially_paid':
      return {
        label: 'Partially Paid',
        className: 'border-espresso/25 bg-oat text-espresso',
      };
    case 'draft':
      return {
        label: 'Draft',
        className: 'border-espresso/20 bg-porcelain text-espresso',
      };
    case 'finalized':
    case 'unpaid':
      return {
        label: 'Unpaid',
        className: 'border-paprika/30 bg-paprika/10 text-paprika-dark',
      };
    case 'refunded':
      return {
        label: 'Refunded',
        className: 'border-paprika/30 bg-paprika/10 text-paprika-dark',
      };
    case 'void':
      return {
        label: 'Void',
        className: 'border-border bg-oat/70 text-text-muted',
      };
    default:
      return {
        label: 'No bill',
        className: 'border-border bg-porcelain text-text-muted',
      };
  }
}

export function formatBpsPercent(bps: number): string {
  const whole = Math.floor(bps / 100);
  const rem = bps % 100;
  if (rem === 0) return `${whole}%`;
  const trimmed = String(rem).padStart(2, '0').replace(/0+$/, '');
  return `${whole}.${trimmed}%`;
}

export function generateClientRequestId(prefix = 'pay'): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}
