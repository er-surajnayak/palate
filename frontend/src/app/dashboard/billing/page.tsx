'use client';

import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Banknote,
  CreditCard,
  FileText,
  Plus,
  Printer,
  Receipt,
  Settings2,
  Smartphone,
  Split,
  Trash2,
} from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import {
  apiFetch,
  ApiError,
  type BillDetailResponse,
  type BillingConfigResponse,
  type BillingDashboardResponse,
  type TaxComponent,
} from '@/lib/api-client';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import { formatMinorUnits } from '@/lib/customer/pricing';
import {
  billStatusMeta,
  paymentMethodLabel,
} from '@/components/billing/billing-utils';
import { BillDetailsModal } from '@/components/billing/BillDetailsModal';
import { ReceiptModal } from '@/components/billing/ReceiptModal';
import { RecordPaymentModal } from '@/components/billing/RecordPaymentModal';
import { SplitBillModal } from '@/components/billing/SplitBillModal';
import { UpiPaymentSettings } from '@/components/billing/UpiPaymentSettings';
import { isValidUpiId } from '@/lib/upi';

type DatePreset = 'today' | 'yesterday' | '7d' | '30d' | 'custom';
type BillingTab = 'transactions' | 'settings' | 'templates';

function isoDay(offsetDays = 0): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + offsetDays);
  return d.toISOString().slice(0, 10);
}

const inputClass =
  'mt-1.5 min-h-11 w-full rounded-xl border border-border bg-porcelain px-3.5 py-2.5 text-sm text-espresso placeholder:text-text-muted/70 outline-none focus:border-paprika focus:ring-2 focus:ring-paprika/20';

function BillingContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, canManageMenus, canManageSettings } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const currency = activeRestaurant?.currency || 'INR';

  const [tab, setTab] = useState<BillingTab>('transactions');
  const [datePreset, setDatePreset] = useState<DatePreset>('30d');
  const [customFrom, setCustomFrom] = useState(isoDay(-30));
  const [customTo, setCustomTo] = useState(isoDay(0));
  const [methodFilter, setMethodFilter] = useState<string>('');
  const [statusFilter, setStatusFilter] = useState<string>('');

  const [paymentModalBill, setPaymentModalBill] = useState<BillDetailResponse | null>(null);
  const [detailsModalBill, setDetailsModalBill] = useState<BillDetailResponse | null>(null);
  const [receiptModalBill, setReceiptModalBill] = useState<BillDetailResponse | null>(null);
  const [splitModalBill, setSplitModalBill] = useState<BillDetailResponse | null>(null);

  const { dateFrom, dateTo } = useMemo(() => {
    if (datePreset === 'today') return { dateFrom: isoDay(0), dateTo: isoDay(0) };
    if (datePreset === 'yesterday') return { dateFrom: isoDay(-1), dateTo: isoDay(-1) };
    if (datePreset === '7d') return { dateFrom: isoDay(-6), dateTo: isoDay(0) };
    if (datePreset === '30d') return { dateFrom: isoDay(-29), dateTo: isoDay(0) };
    return { dateFrom: customFrom, dateTo: customTo };
  }, [datePreset, customFrom, customTo]);

  const billsQuery = useQuery({
    queryKey: ['billing-dashboard', restId, dateFrom, dateTo, methodFilter, statusFilter],
    enabled: Boolean(restId && canManageMenus),
    queryFn: ({ signal }) => {
      const params = new URLSearchParams();
      if (dateFrom) params.set('date_from', dateFrom);
      if (dateTo) params.set('date_to', dateTo);
      if (methodFilter) params.set('method', methodFilter);
      if (statusFilter) params.set('status', statusFilter);
      return apiFetch<BillingDashboardResponse>(
        `/api/v1/restaurants/${restId}/bills?${params.toString()}`,
        { signal }
      );
    },
  });

  const configQuery = useQuery({
    queryKey: ['billing-config', restId],
    enabled: Boolean(restId && canManageMenus),
    queryFn: ({ signal }) =>
      apiFetch<BillingConfigResponse>(`/api/v1/restaurants/${restId}/billing-config`, { signal }),
  });

  // Billing config form state
  const [legalNameOverride, setLegalNameOverride] = useState<string | null>(null);
  const [gstinOverride, setGstinOverride] = useState<string | null>(null);
  const [stateOverride, setStateOverride] = useState<string | null>(null);
  const [pinOverride, setPinOverride] = useState<string | null>(null);
  const [taglineOverride, setTaglineOverride] = useState<string | null>(null);
  const [showGstinOverride, setShowGstinOverride] = useState<boolean | null>(null);
  const [roundingOverride, setRoundingOverride] = useState<string | null>(null);
  const [paperOverride, setPaperOverride] = useState<number | null>(null);
  const [taxInclusiveOverride, setTaxInclusiveOverride] = useState<boolean | null>(null);
  const [servicePctOverride, setServicePctOverride] = useState<string | null>(null);
  const [prefixOverride, setPrefixOverride] = useState<string | null>(null);
  const [headerOverride, setHeaderOverride] = useState<string | null>(null);
  const [footerOverride, setFooterOverride] = useState<string | null>(null);
  const [termsOverride, setTermsOverride] = useState<string | null>(null);
  const [returnMsgOverride, setReturnMsgOverride] = useState<string | null>(null);
  const [kotHeaderOverride, setKotHeaderOverride] = useState<string | null>(null);
  const [showQrOverride, setShowQrOverride] = useState<boolean | null>(null);
  const [taxesOverride, setTaxesOverride] = useState<TaxComponent[] | null>(null);
  const [upiOverride, setUpiOverride] = useState<{
    acceptUpiPayments: boolean;
    upiId: string;
    upiPayeeName: string;
  } | null>(null);
  const [savingConfig, setSavingConfig] = useState(false);

  const cfg = configQuery.data;
  const legalName = legalNameOverride ?? cfg?.legal_name ?? '';
  const gstin = gstinOverride ?? cfg?.gstin ?? '';
  const stateName = stateOverride ?? cfg?.state ?? '';
  const pinCode = pinOverride ?? cfg?.pin_code ?? '';
  const tagline = taglineOverride ?? cfg?.tagline ?? '';
  const showGstin = showGstinOverride ?? cfg?.show_gstin ?? true;
  const roundingMode = roundingOverride ?? cfg?.rounding_mode ?? 'none';
  const paperWidthMm = paperOverride ?? cfg?.paper_width_mm ?? 80;
  const taxInclusive = taxInclusiveOverride ?? cfg?.tax_inclusive ?? false;
  const servicePct = servicePctOverride ?? String((cfg?.service_charge_bps ?? 0) / 100);
  const invoicePrefix = prefixOverride ?? cfg?.invoice_prefix ?? 'INV';
  const receiptHeader = headerOverride ?? cfg?.receipt_header ?? '';
  const receiptFooter = footerOverride ?? cfg?.receipt_footer ?? 'Thank you for dining with us!';
  const receiptTerms = termsOverride ?? cfg?.receipt_terms ?? '';
  const receiptReturnMessage = returnMsgOverride ?? cfg?.receipt_return_message ?? '';
  const kotHeader = kotHeaderOverride ?? cfg?.kot_header ?? '';
  const showReceiptQr = showQrOverride ?? cfg?.show_receipt_qr ?? false;
  const taxComponents = taxesOverride ?? cfg?.tax_components ?? [];
  const acceptUpiPayments = upiOverride?.acceptUpiPayments ?? cfg?.accept_upi_payments ?? false;
  const upiId = upiOverride?.upiId ?? cfg?.upi_id ?? '';
  const upiPayeeName = upiOverride?.upiPayeeName ?? cfg?.upi_payee_name ?? '';

  const handleBillUpdated = (updated: BillDetailResponse) => {
    void queryClient.invalidateQueries({ queryKey: ['billing-dashboard', restId] });
    if (detailsModalBill?.id === updated.id) setDetailsModalBill(updated);
    if (receiptModalBill?.id === updated.id) setReceiptModalBill(updated);
  };

  const handleSaveConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId) return;
    const svcNum = Number(servicePct);
    if (Number.isNaN(svcNum) || svcNum < 0 || svcNum > 50) {
      notify('error', 'Service charge must be between 0% and 50%');
      return;
    }
    if (upiId.trim() && !isValidUpiId(upiId)) {
      notify('error', 'Enter a valid UPI ID, for example restaurant@okhdfcbank');
      return;
    }
    if (acceptUpiPayments && !upiId.trim()) {
      notify('error', 'Add a UPI ID before accepting direct UPI payments');
      return;
    }
    setSavingConfig(true);
    try {
      await apiFetch<BillingConfigResponse>(`/api/v1/restaurants/${restId}/billing-config`, {
        method: 'PATCH',
        body: JSON.stringify({
          legal_name: legalName.trim() || null,
          gstin: gstin.trim() || null,
          state: stateName.trim() || null,
          pin_code: pinCode.trim() || null,
          tagline: tagline.trim() || null,
          show_gstin: showGstin,
          tax_inclusive: taxInclusive,
          tax_components: taxComponents
            .filter((t) => t.name.trim())
            .map((t) => ({ name: t.name.trim(), bps: Math.round(Number(t.bps) || 0) })),
          service_charge_bps: Math.round(svcNum * 100),
          rounding_mode: roundingMode,
          paper_width_mm: paperWidthMm,
          invoice_prefix: invoicePrefix.trim().toUpperCase() || 'INV',
          receipt_header: receiptHeader.trim() || null,
          receipt_footer: receiptFooter.trim() || null,
          receipt_terms: receiptTerms.trim() || null,
          receipt_return_message: receiptReturnMessage.trim() || null,
          kot_header: kotHeader.trim() || null,
          show_receipt_qr: showReceiptQr,
          upi_id: upiId.trim() || null,
          upi_payee_name: upiPayeeName.trim() || null,
          accept_upi_payments: acceptUpiPayments,
        }),
      });
      await queryClient.invalidateQueries({ queryKey: ['billing-config', restId] });
      notify('success', 'Billing settings saved');
    } catch (err) {
      notify(
        'error',
        'Could not save billing settings',
        err instanceof ApiError ? err.message : undefined
      );
    } finally {
      setSavingConfig(false);
    }
  };

  const summary = billsQuery.data?.summary;
  const bills = billsQuery.data?.bills ?? [];
  const collectionsByMethod = summary?.collections_by_method ?? {};

  return (
    <div className="space-y-6">
      <header className="flex flex-col gap-4 xl:flex-row xl:items-end xl:justify-between">
        <div>
          <p className="text-xs font-bold uppercase tracking-[0.16em] text-paprika">
            Restaurant workspace
          </p>
          <h1 className="mt-1 font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
            Billing &amp; Payments
          </h1>
          <p className="mt-2 max-w-2xl text-sm text-text-muted">
            Record offline Cash, UPI, and Card POS payments, inspect split tenders, and print
            finalized receipts for{' '}
            <span className="font-semibold text-espresso">
              {activeRestaurant?.name ?? 'this restaurant'}
            </span>
            .
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Billing sections"
          className="flex max-w-full flex-wrap rounded-3xl border border-border bg-surface p-1 self-start sm:rounded-full xl:self-auto"
        >
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'transactions'}
            onClick={() => setTab('transactions')}
            className={`inline-flex min-h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-xs font-semibold transition ${
              tab === 'transactions'
                ? 'bg-paprika text-white'
                : 'text-espresso hover:bg-oat'
            }`}
          >
            <Receipt className="h-3.5 w-3.5" aria-hidden />
            Bills &amp; Transactions
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'settings'}
            onClick={() => setTab('settings')}
            className={`inline-flex min-h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-xs font-semibold transition ${
              tab === 'settings'
                ? 'bg-paprika text-white'
                : 'text-espresso hover:bg-oat'
            }`}
          >
            <Settings2 className="h-3.5 w-3.5" aria-hidden />
            Billing Settings
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'templates'}
            onClick={() => setTab('templates')}
            className={`inline-flex min-h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-4 text-xs font-semibold transition ${
              tab === 'templates'
                ? 'bg-paprika text-white'
                : 'text-espresso hover:bg-oat'
            }`}
          >
            <Printer className="h-3.5 w-3.5" aria-hidden />
            Receipt &amp; KOT Templates
          </button>
        </div>
      </header>

      {activeRestaurant?.role === 'owner' && (
        <div
          role="note"
          data-testid="billing-subscription-link"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-3.5"
        >
          <p className="text-sm text-espresso">
            <span className="font-semibold">Subscription invoices</span>{' '}
            <span className="text-text-muted">
              are separate from guest-order bills and live under Subscription.
            </span>
          </p>
          <Link
            href="/dashboard/subscription?tab=invoices"
            className="inline-flex min-h-10 shrink-0 items-center rounded-full border border-border bg-porcelain px-4 text-xs font-semibold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso"
          >
            View subscription invoices
          </Link>
        </div>
      )}

      {!canManageMenus ? (
        <div
          role="note"
          className="rounded-3xl border border-border bg-oat/50 p-6 text-sm text-espresso"
        >
          Owner or Manager role is required to view bills, record payments, and manage billing
          settings.
        </div>
      ) : tab === 'transactions' ? (
        <>
          {/* Honest offline payment note */}
          <div
            role="note"
            className="rounded-2xl border border-herb/25 bg-herb/6 px-4 py-3 text-xs leading-5 text-espresso"
          >
            <strong>Offline payment recording:</strong> Cash, UPI, and Card POS entries are manually
            confirmed by staff. Palate does not process online payments or automatically verify bank
            transfers in this mode.
          </div>

          {/* KPI Summary Cards */}
          <section
            aria-label="Billing summary"
            className="grid grid-cols-2 gap-3.5 lg:grid-cols-5"
          >
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-semibold text-text-muted">Total bills</p>
              <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">
                {billsQuery.isLoading ? '—' : (summary?.total_bills ?? 0)}
              </p>
            </div>
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-semibold text-text-muted">Paid bills</p>
              <p className="mt-2 font-display text-3xl font-medium text-herb tabular-nums">
                {billsQuery.isLoading ? '—' : (summary?.paid_bills ?? 0)}
              </p>
            </div>
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-semibold text-text-muted">Partially paid</p>
              <p className="mt-2 font-display text-3xl font-medium text-espresso tabular-nums">
                {billsQuery.isLoading ? '—' : (summary?.partially_paid_bills ?? 0)}
              </p>
            </div>
            <div className="rounded-2xl border border-border bg-surface p-4">
              <p className="text-xs font-semibold text-text-muted">Unpaid bills</p>
              <p className="mt-2 font-display text-3xl font-medium text-paprika tabular-nums">
                {billsQuery.isLoading ? '—' : (summary?.unpaid_bills ?? 0)}
              </p>
            </div>
            <div className="col-span-2 rounded-2xl border border-border bg-surface p-4 lg:col-span-1">
              <p className="text-xs font-semibold text-text-muted">Total collections</p>
              <p
                data-testid="billing-total-collections"
                className="mt-2 font-display text-2xl font-medium text-espresso tabular-nums"
              >
                {billsQuery.isLoading
                  ? '—'
                  : formatMinorUnits(summary?.total_collections_minor ?? 0, currency)}
              </p>
            </div>
          </section>

          {/* Collections by Method */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {[
              { key: 'cash', label: 'Cash', Icon: Banknote },
              { key: 'upi_offline', label: 'UPI (manual)', Icon: Smartphone },
              { key: 'card_pos', label: 'Card (POS)', Icon: CreditCard },
            ].map(({ key, label, Icon }) => (
              <div
                key={key}
                className="flex items-center justify-between rounded-2xl border border-border bg-surface px-4 py-3"
              >
                <span className="flex items-center gap-2 text-xs font-semibold text-text-muted">
                  <Icon className="h-4 w-4 text-paprika" aria-hidden />
                  {label}
                </span>
                <span className="text-sm font-bold text-espresso tabular-nums">
                  {formatMinorUnits(collectionsByMethod[key] ?? 0, currency)}
                </span>
              </div>
            ))}
          </div>

          {/* Filters */}
          <section
            aria-label="Bill filters"
            className="flex flex-col gap-3 rounded-3xl border border-border bg-surface p-4 sm:p-5"
          >
            <div className="flex flex-wrap items-center gap-2">
              {(
                [
                  ['today', 'Today'],
                  ['yesterday', 'Yesterday'],
                  ['7d', 'Last 7 days'],
                  ['30d', 'Last 30 days'],
                  ['custom', 'Custom'],
                ] as Array<[DatePreset, string]>
              ).map(([preset, label]) => (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setDatePreset(preset)}
                  aria-pressed={datePreset === preset}
                  className={`min-h-9 rounded-full px-3.5 text-xs font-semibold transition ${
                    datePreset === preset
                      ? 'bg-espresso text-porcelain'
                      : 'border border-border bg-porcelain text-espresso hover:bg-oat'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {datePreset === 'custom' && (
              <div className="grid max-w-md grid-cols-2 gap-3">
                <label className="text-xs font-semibold text-espresso">
                  From
                  <input
                    type="date"
                    value={customFrom}
                    onChange={(e) => setCustomFrom(e.target.value)}
                    className="mt-1 min-h-10 w-full rounded-xl border border-border bg-porcelain px-3 text-xs"
                  />
                </label>
                <label className="text-xs font-semibold text-espresso">
                  To
                  <input
                    type="date"
                    value={customTo}
                    onChange={(e) => setCustomTo(e.target.value)}
                    className="mt-1 min-h-10 w-full rounded-xl border border-border bg-porcelain px-3 text-xs"
                  />
                </label>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3 border-t border-border/70 pt-3">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-[11px] font-bold uppercase tracking-wide text-text-muted">
                  Method:
                </span>
                {[
                  ['', 'All'],
                  ['cash', 'Cash'],
                  ['upi_offline', 'UPI'],
                  ['card_pos', 'Card'],
                ].map(([val, label]) => (
                  <button
                    key={label}
                    type="button"
                    onClick={() => setMethodFilter(val)}
                    aria-pressed={methodFilter === val}
                    className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                      methodFilter === val
                        ? 'bg-paprika text-white'
                        : 'bg-porcelain text-espresso hover:bg-oat'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-[11px] font-bold uppercase tracking-wide text-text-muted">
                  Status:
                </span>
                {[
                  ['', 'All'],
                  ['paid', 'Paid'],
                  ['partially_paid', 'Partially paid'],
                  ['unpaid', 'Unpaid'],
                  ['refunded', 'Refunded'],
                ].map(([val, label]) => (
                  <button
                    key={label}
                    type="button"
                    onClick={() => setStatusFilter(val)}
                    aria-pressed={statusFilter === val}
                    className={`rounded-full px-3 py-1 text-xs font-semibold transition ${
                      statusFilter === val
                        ? 'bg-paprika text-white'
                        : 'bg-porcelain text-espresso hover:bg-oat'
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
          </section>

          {/* Bills Table */}
          <section className="rounded-3xl border border-border bg-surface p-5 sm:p-6">
            {billsQuery.isError ? (
              <div role="alert" className="py-8 text-center text-sm text-paprika">
                Could not load bills.{' '}
                <button
                  type="button"
                  onClick={() => void billsQuery.refetch()}
                  className="font-semibold underline"
                >
                  Try again
                </button>
              </div>
            ) : billsQuery.isLoading ? (
              <div className="space-y-2.5" aria-busy="true">
                <div className="h-12 animate-pulse rounded-xl bg-oat/60" />
                <div className="h-12 animate-pulse rounded-xl bg-oat/50" />
              </div>
            ) : bills.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-border bg-porcelain px-6 py-12 text-center">
                <p className="text-sm font-semibold text-espresso">No bills recorded in this period</p>
                <p className="mx-auto mt-1 max-w-md text-xs text-text-muted">
                  Generate a bill from Live orders to start recording Cash, UPI, or Card POS
                  payments and issuing receipts.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[760px] border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-border text-xs font-semibold uppercase tracking-wide text-text-muted">
                      <th className="py-2.5 pr-4">Bill</th>
                      <th className="py-2.5 pr-4">Order / Table</th>
                      <th className="py-2.5 pr-4">Methods</th>
                      <th className="py-2.5 pr-4">Total</th>
                      <th className="py-2.5 pr-4">Paid / Due</th>
                      <th className="py-2.5 pr-4">Status</th>
                      <th className="py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {bills.map((bill) => {
                      const st = billStatusMeta(bill.status);
                      const methodNames = [
                        ...new Set(bill.payments.map((p) => paymentMethodLabel(p.method))),
                      ];
                      const canPay =
                        (bill.status === 'finalized' || bill.status === 'partially_paid') &&
                        bill.outstanding_minor > 0;
                      return (
                        <tr key={bill.id} data-testid={`billing-row-${bill.bill_number}`} className="align-top">
                          <td className="py-3.5 pr-4 whitespace-nowrap">
                            <div className="font-bold text-espresso">{bill.bill_number}</div>
                            <div className="text-xs text-text-muted">
                              {new Date(bill.created_at).toLocaleString([], {
                                month: 'short',
                                day: 'numeric',
                                hour: '2-digit',
                                minute: '2-digit',
                              })}
                            </div>
                          </td>
                          <td className="py-3.5 pr-4 whitespace-nowrap">
                            <div className="font-semibold text-espresso">{bill.order_number}</div>
                            <div className="text-xs text-text-muted">{bill.table_number}</div>
                          </td>
                          <td className="py-3.5 pr-4">
                            {methodNames.length > 0 ? (
                              <div className="flex flex-wrap gap-1">
                                {methodNames.map((m) => (
                                  <span
                                    key={m}
                                    className="rounded-full bg-oat px-2.5 py-0.5 text-[11px] font-semibold text-espresso"
                                  >
                                    {m}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <span className="text-xs text-text-muted">—</span>
                            )}
                          </td>
                          <td className="py-3.5 pr-4 font-semibold text-espresso tabular-nums whitespace-nowrap">
                            {formatMinorUnits(bill.grand_total_minor, bill.currency)}
                          </td>
                          <td className="py-3.5 pr-4 text-xs tabular-nums whitespace-nowrap">
                            <div className="font-semibold text-herb">
                              Paid {formatMinorUnits(bill.paid_minor, bill.currency)}
                            </div>
                            <div className="text-text-muted">
                              Due {formatMinorUnits(bill.outstanding_minor, bill.currency)}
                            </div>
                          </td>
                          <td className="py-3.5 pr-4 whitespace-nowrap">
                            <span
                              className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-bold ${st.className}`}
                            >
                              {st.label}
                            </span>
                          </td>
                          <td className="py-3.5 text-right whitespace-nowrap">
                            <div className="flex flex-wrap justify-end gap-1.5">
                              {canPay && (
                                <button
                                  type="button"
                                  onClick={() => setPaymentModalBill(bill)}
                                  className="inline-flex min-h-8 items-center gap-1 rounded-full bg-paprika px-3 text-xs font-semibold text-white hover:bg-paprika-dark"
                                >
                                  <CreditCard className="h-3.5 w-3.5" aria-hidden />
                                  Record
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => setDetailsModalBill(bill)}
                                className="inline-flex min-h-8 items-center gap-1 rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                              >
                                <FileText className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                                Details
                              </button>
                              <button
                                type="button"
                                onClick={() => setSplitModalBill(bill)}
                                className="inline-flex min-h-8 items-center gap-1 rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                              >
                                <Split className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                                Split
                              </button>
                              <button
                                type="button"
                                onClick={() => setReceiptModalBill(bill)}
                                className="inline-flex min-h-8 items-center gap-1 rounded-full border border-border bg-porcelain px-3 text-xs font-semibold text-espresso hover:bg-oat"
                              >
                                <Printer className="h-3.5 w-3.5 text-text-muted" aria-hidden />
                                Receipt
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      ) : tab === 'templates' ? (
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-4 rounded-3xl border border-border bg-surface p-5 sm:p-6">
            <div>
              <h2 className="font-display text-xl font-medium text-espresso">Receipt &amp; KOT Template</h2>
              <p className="text-xs text-text-muted">Configure deterministic thermal &amp; A4 print copy (no AI).</p>
            </div>
            <form onSubmit={(e) => void handleSaveConfig(e)} className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs font-semibold text-espresso">
                  State
                  <input type="text" disabled={!canManageSettings} value={stateName} onChange={(e) => setStateOverride(e.target.value)} placeholder="Karnataka" className={inputClass} />
                </label>
                <label className="text-xs font-semibold text-espresso">
                  PIN code
                  <input type="text" disabled={!canManageSettings} value={pinCode} onChange={(e) => setPinOverride(e.target.value)} placeholder="560001" className={inputClass} />
                </label>
              </div>
              <label className="block text-xs font-semibold text-espresso">
                Restaurant tagline
                <input type="text" disabled={!canManageSettings} value={tagline} onChange={(e) => setTaglineOverride(e.target.value)} placeholder="Coastal & Tandoor Kitchen" className={inputClass} />
              </label>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="text-xs font-semibold text-espresso">
                  Default paper width
                  <select disabled={!canManageSettings} value={paperWidthMm} onChange={(e) => setPaperOverride(Number(e.target.value))} className={inputClass}>
                    <option value={80}>80mm thermal</option>
                    <option value={58}>58mm thermal</option>
                    <option value={210}>A4</option>
                  </select>
                </label>
                <label className="text-xs font-semibold text-espresso">
                  Rounding mode
                  <select disabled={!canManageSettings} value={roundingMode} onChange={(e) => setRoundingOverride(e.target.value)} className={inputClass}>
                    <option value="none">None (exact paise)</option>
                    <option value="nearest_rupee">Nearest ₹1</option>
                    <option value="floor_rupee">Round down ₹1</option>
                    <option value="ceil_rupee">Round up ₹1</option>
                  </select>
                </label>
              </div>
              <label className="block text-xs font-semibold text-espresso">
                Return-visit message
                <input type="text" disabled={!canManageSettings} value={receiptReturnMessage} onChange={(e) => setReturnMsgOverride(e.target.value)} placeholder="We hope to welcome you back soon!" className={inputClass} />
              </label>
              <label className="block text-xs font-semibold text-espresso">
                Terms &amp; conditions
                <textarea rows={2} disabled={!canManageSettings} value={receiptTerms} onChange={(e) => setTermsOverride(e.target.value)} placeholder="All disputes subject to local jurisdiction." className={inputClass} />
              </label>
              <label className="block text-xs font-semibold text-espresso">
                KOT header
                <input type="text" disabled={!canManageSettings} value={kotHeader} onChange={(e) => setKotHeaderOverride(e.target.value)} placeholder="MAIN KITCHEN · NO PRICES" className={inputClass} />
              </label>
              <div className="space-y-2 pt-1 text-xs font-medium text-espresso">
                <label className="flex items-center gap-2">
                  <input type="checkbox" disabled={!canManageSettings} checked={showGstin} onChange={(e) => setShowGstinOverride(e.target.checked)} className="h-4 w-4 accent-paprika" />
                  Display GSTIN on printed receipts
                </label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" disabled={!canManageSettings} checked={showReceiptQr} onChange={(e) => setShowQrOverride(e.target.checked)} className="h-4 w-4 accent-paprika" />
                  Include digital menu QR on PDF receipt (never a payment QR)
                </label>
              </div>
              {canManageSettings && (
                <button type="submit" disabled={savingConfig} className="inline-flex min-h-10 items-center rounded-full bg-paprika px-5 text-xs font-semibold text-white hover:bg-paprika-dark disabled:opacity-60">
                  {savingConfig ? 'Saving…' : 'Save template'}
                </button>
              )}
            </form>
          </div>

          <div className="space-y-4">
            <div className="rounded-3xl border border-border bg-porcelain p-5">
              <p className="mb-3 text-[11px] font-bold uppercase tracking-wider text-text-muted">Live POS Receipt Preview ({paperWidthMm === 210 ? 'A4' : `${paperWidthMm}mm`})</p>
              <div className="mx-auto max-w-[320px] rounded-xl border border-dashed border-espresso/30 bg-white p-4 font-mono text-[11px] text-espresso">
                <div className="border-b border-dashed border-espresso/30 pb-2 text-center">
                  <p className="text-sm font-bold uppercase">{legalName || activeRestaurant?.name || 'Your Restaurant'}</p>
                  {tagline && <p className="text-[10px] text-text-muted">{tagline}</p>}
                  <p className="text-[10px] text-text-muted">{[activeRestaurant?.address, activeRestaurant?.city, stateName, pinCode].filter(Boolean).join(', ') || 'Restaurant Address'}</p>
                  {showGstin && gstin && <p className="mt-0.5 text-[10px] font-bold">GSTIN: {gstin}</p>}
                  {receiptHeader && <p className="mt-0.5 text-[10px] italic text-text-muted">{receiptHeader}</p>}
                </div>
                <div className="border-b border-dashed border-espresso/30 py-2">
                  <div className="flex justify-between font-bold text-[10px] text-text-muted"><span>ITEM</span><span>AMOUNT</span></div>
                  <div className="mt-1 flex justify-between"><span>2× Masala Dosa</span><span>₹180.00</span></div>
                  <div className="flex justify-between"><span>1× Paneer Butter Masala</span><span>₹220.00</span></div>
                </div>
                <div className="py-2 text-center text-[10px] text-text-muted">
                  <p className="font-bold text-espresso">{receiptFooter}</p>
                  {receiptReturnMessage && <p>{receiptReturnMessage}</p>}
                  {receiptTerms && <p className="mt-1 text-[9px]">{receiptTerms}</p>}
                </div>
              </div>
            </div>
            <div className="rounded-3xl border border-border bg-porcelain p-5">
              <p className="mb-3 text-[11px] font-bold uppercase tracking-wider text-text-muted">KOT Preview (Price-Free)</p>
              <div className="mx-auto max-w-[300px] rounded-xl border border-dashed border-espresso/30 bg-white p-4 font-mono text-[11px] text-espresso">
                <p className="text-center text-xs font-extrabold uppercase tracking-wider">Kitchen Order Ticket</p>
                {kotHeader && <p className="text-center text-[10px] text-text-muted">{kotHeader}</p>}
                <p className="mt-1 text-center text-base font-black">Table 4</p>
                <div className="mt-2 border-t border-dashed border-espresso/30 pt-2 font-bold">
                  <p>2× Masala Dosa</p>
                  <p className="ml-5 text-[10px] font-normal text-text-muted">NOTE: Extra crisp</p>
                </div>
              </div>
            </div>
          </div>
        </section>
      ) : (
        /* Billing Settings Tab */
        <form
          onSubmit={(e) => void handleSaveConfig(e)}
          className="space-y-6 rounded-3xl border border-border bg-surface p-5 sm:p-6"
        >
          {!canManageSettings && (
            <div role="note" className="rounded-2xl border border-border bg-oat/50 p-4 text-xs text-espresso">
              Owner role is required to update tax and receipt settings. Showing read-only view.
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <label className="text-xs font-semibold text-espresso">
              Legal / Business name
              <input
                type="text"
                disabled={!canManageSettings}
                value={legalName}
                onChange={(e) => setLegalNameOverride(e.target.value)}
                placeholder={activeRestaurant?.name || 'Restaurant legal name'}
                className={inputClass}
              />
            </label>
            <label className="text-xs font-semibold text-espresso">
              GSTIN (optional)
              <input
                type="text"
                disabled={!canManageSettings}
                value={gstin}
                onChange={(e) => setGstinOverride(e.target.value.toUpperCase())}
                placeholder="29ABCDE1234F1Z5"
                className={`${inputClass} uppercase font-mono`}
              />
            </label>
            <label className="text-xs font-semibold text-espresso">
              Invoice prefix
              <input
                type="text"
                disabled={!canManageSettings}
                maxLength={16}
                value={invoicePrefix}
                onChange={(e) => setPrefixOverride(e.target.value.toUpperCase())}
                placeholder="INV"
                className={`${inputClass} uppercase font-mono`}
              />
            </label>
            <label className="text-xs font-semibold text-espresso">
              Service charge (%)
              <input
                type="number"
                step="0.1"
                min="0"
                max="50"
                disabled={!canManageSettings}
                value={servicePct}
                onChange={(e) => setServicePctOverride(e.target.value)}
                className={inputClass}
              />
            </label>
          </div>

          <label className="flex items-center gap-2.5 text-sm font-medium text-espresso">
            <input
              type="checkbox"
              disabled={!canManageSettings}
              checked={taxInclusive}
              onChange={(e) => setTaxInclusiveOverride(e.target.checked)}
              className="h-4 w-4 accent-paprika"
            />
            Menu prices already include taxes (tax-inclusive)
          </label>

          <div className="space-y-3 border-t border-border pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="font-display text-lg font-medium text-espresso">Taxes</h2>
                <p className="text-xs text-text-muted">
                  Applied to new finalized bills only. Historical receipts remain frozen.
                </p>
              </div>
              {canManageSettings && (
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      setTaxesOverride([
                        { name: 'CGST', bps: 250 },
                        { name: 'SGST', bps: 250 },
                      ])
                    }
                    className="rounded-full border border-border bg-porcelain px-3 py-1.5 text-xs font-semibold text-espresso hover:bg-oat"
                  >
                    Preset: GST 5%
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      setTaxesOverride([...taxComponents, { name: 'Tax', bps: 0 }])
                    }
                    className="inline-flex items-center gap-1 rounded-full border border-border bg-porcelain px-3 py-1.5 text-xs font-semibold text-espresso hover:bg-oat"
                  >
                    <Plus className="h-3.5 w-3.5" aria-hidden />
                    Add tax
                  </button>
                </div>
              )}
            </div>

            {taxComponents.length === 0 ? (
              <p className="text-xs text-text-muted">No taxes configured (0%).</p>
            ) : (
              <div className="space-y-2">
                {taxComponents.map((tc, idx) => (
                  <div key={idx} className="flex items-center gap-2">
                    <input
                      type="text"
                      disabled={!canManageSettings}
                      value={tc.name}
                      onChange={(e) => {
                        const next = [...taxComponents];
                        next[idx] = { ...tc, name: e.target.value };
                        setTaxesOverride(next);
                      }}
                      placeholder="CGST"
                      className="min-h-10 flex-1 rounded-xl border border-border bg-porcelain px-3 text-sm"
                    />
                    <input
                      type="number"
                      step="0.1"
                      min="0"
                      max="50"
                      disabled={!canManageSettings}
                      value={tc.bps / 100}
                      onChange={(e) => {
                        const next = [...taxComponents];
                        next[idx] = { ...tc, bps: Math.round(Number(e.target.value || 0) * 100) };
                        setTaxesOverride(next);
                      }}
                      className="min-h-10 w-24 rounded-xl border border-border bg-porcelain px-3 text-sm tabular-nums"
                    />
                    <span className="text-xs font-semibold text-text-muted">%</span>
                    {canManageSettings && (
                      <button
                        type="button"
                        aria-label={`Remove ${tc.name}`}
                        onClick={() =>
                          setTaxesOverride(taxComponents.filter((_, i) => i !== idx))
                        }
                        className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-paprika/10 hover:text-paprika"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden />
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="grid gap-4 border-t border-border pt-4 sm:grid-cols-2">
            <label className="text-xs font-semibold text-espresso">
              Receipt header (optional)
              <textarea
                rows={2}
                disabled={!canManageSettings}
                value={receiptHeader}
                onChange={(e) => setHeaderOverride(e.target.value)}
                placeholder="Tax Invoice"
                className={inputClass}
              />
            </label>
            <label className="text-xs font-semibold text-espresso">
              Receipt footer
              <textarea
                rows={2}
                disabled={!canManageSettings}
                value={receiptFooter}
                onChange={(e) => setFooterOverride(e.target.value)}
                placeholder="Thank you for dining with us!"
                className={inputClass}
              />
            </label>
          </div>

          <UpiPaymentSettings
            acceptUpiPayments={acceptUpiPayments}
            upiId={upiId}
            upiPayeeName={upiPayeeName}
            disabled={!canManageSettings}
            onChange={setUpiOverride}
          />

          {canManageSettings && (
            <button
              type="submit"
              disabled={savingConfig}
              className="inline-flex min-h-11 items-center rounded-full bg-paprika px-6 text-sm font-semibold text-white transition hover:bg-paprika-dark disabled:opacity-60"
            >
              {savingConfig ? 'Saving…' : 'Save billing settings'}
            </button>
          )}
        </form>
      )}

      {restId && (
        <>
          <RecordPaymentModal
            restaurantId={restId}
            bill={paymentModalBill}
            onClose={() => setPaymentModalBill(null)}
            onRecorded={(updated) => {
              handleBillUpdated(updated);
              setDetailsModalBill(updated);
            }}
          />

          <BillDetailsModal
            restaurantId={restId}
            bill={detailsModalBill}
            canRefund={canManageMenus}
            onClose={() => setDetailsModalBill(null)}
            onBillUpdated={handleBillUpdated}
            onOpenRecordPayment={(bill) => {
              setDetailsModalBill(null);
              setPaymentModalBill(bill);
            }}
            onOpenReceipt={(bill) => {
              setDetailsModalBill(null);
              setReceiptModalBill(bill);
            }}
          />

          <ReceiptModal
            bill={receiptModalBill}
            restaurantId={restId}
            onClose={() => setReceiptModalBill(null)}
          />

          <SplitBillModal
            bill={splitModalBill}
            restaurantId={restId}
            onClose={() => setSplitModalBill(null)}
            onUpdated={(updated) => {
              setSplitModalBill(null);
              handleBillUpdated(updated);
              notify('success', 'Split bill summary saved');
            }}
          />
        </>
      )}
    </div>
  );
}

export default function BillingPage() {
  return (
    <ManagerShell>
      <BillingContent />
    </ManagerShell>
  );
}
