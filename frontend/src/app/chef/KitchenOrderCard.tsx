'use client';

import React from 'react';
import {
  BellRing,
  Check,
  CheckCircle2,
  Clock,
  Flame,
  Loader2,
  Lock,
  MessageSquareText,
  Printer,
  X,
  XCircle,
} from 'lucide-react';
import type { ChefOrderItemResponse, ChefOrderResponse } from '@/lib/api-client';

interface StatusMeta {
  label: string;
  modifier: 'placed' | 'preparing' | 'completed' | 'closed' | 'rejected' | 'other';
  Icon: React.ComponentType<{ size?: number; strokeWidth?: number; 'aria-hidden'?: boolean }>;
}

interface ItemStatusMeta {
  label: string;
  modifier: 'pending' | 'preparing' | 'completed' | 'rejected';
  Icon: React.ComponentType<{ size?: number; strokeWidth?: number; 'aria-hidden'?: boolean }>;
}

function getStatusMeta(status: string): StatusMeta {
  switch (status) {
    case 'placed':
      return { label: 'NEW ORDER', modifier: 'placed', Icon: BellRing };
    case 'preparing':
      return { label: 'PREPARING', modifier: 'preparing', Icon: Flame };
    case 'kitchen_completed':
      return { label: 'COMPLETED', modifier: 'completed', Icon: CheckCircle2 };
    case 'closed':
      return { label: 'CLOSED', modifier: 'closed', Icon: Lock };
    case 'rejected':
      return { label: 'REJECTED', modifier: 'rejected', Icon: XCircle };
    default:
      return { label: status.toUpperCase(), modifier: 'other', Icon: Clock };
  }
}

function getItemStatusMeta(status: string): ItemStatusMeta {
  switch (status) {
    case 'preparing':
      return { label: 'Preparing', modifier: 'preparing', Icon: Flame };
    case 'completed':
      return { label: 'Completed', modifier: 'completed', Icon: CheckCircle2 };
    case 'rejected':
      return { label: 'Rejected', modifier: 'rejected', Icon: XCircle };
    case 'pending':
    default:
      return { label: 'Pending', modifier: 'pending', Icon: Clock };
  }
}

function formatOrderTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatElapsed(iso: string, nowMs: number): string | null {
  if (nowMs <= 0) return null;
  const createdMs = new Date(iso).getTime();
  if (Number.isNaN(createdMs)) return null;
  const elapsedMinutes = Math.max(0, Math.floor((nowMs - createdMs) / 60_000));
  if (elapsedMinutes < 1) return 'Just now';
  if (elapsedMinutes < 60) return `${elapsedMinutes}m`;
  const hours = Math.floor(elapsedMinutes / 60);
  const mins = elapsedMinutes % 60;
  return mins === 0 ? `${hours}h` : `${hours}h ${mins}m`;
}

export interface KitchenOrderCardProps {
  order: ChefOrderResponse;
  showActions: boolean;
  isBusy: boolean;
  busyItemId: string | null;
  nowMs: number;
  onPreparing: (order: ChefOrderResponse) => void;
  onComplete: (order: ChefOrderResponse) => void;
  onRequestReject: (order: ChefOrderResponse) => void;
  onItemPreparing: (order: ChefOrderResponse, item: ChefOrderItemResponse) => void;
  onItemComplete: (order: ChefOrderResponse, item: ChefOrderItemResponse) => void;
  onRequestItemReject: (order: ChefOrderResponse, item: ChefOrderItemResponse) => void;
  onPrintKot?: (order: ChefOrderResponse) => void;
}

export function KitchenOrderCard({
  order,
  showActions,
  isBusy,
  busyItemId,
  nowMs,
  onPreparing,
  onComplete,
  onRequestReject,
  onItemPreparing,
  onItemComplete,
  onRequestItemReject,
  onPrintKot,
}: KitchenOrderCardProps) {
  const meta = getStatusMeta(order.status);
  const StatusIcon = meta.Icon;
  const placedTime = formatOrderTime(order.created_at);
  const elapsed = showActions ? formatElapsed(order.created_at, nowMs) : null;
  const hasPendingItems = order.items.some((item) => item.status === 'pending');
  const hasOpenItems = order.items.some(
    (item) => item.status === 'pending' || item.status === 'preparing'
  );
  const cardBusy = isBusy || busyItemId !== null;

  return (
    <article
      className={`palate-kds-card palate-kds-card--${meta.modifier}`}
      data-testid={`chef-order-${order.order_number}`}
      aria-label={`${order.table_number}, order ${order.order_number}, ${meta.label}`}
    >
      <header className="palate-kds-card-head">
        <div className="palate-kds-card-ident">
          <h2 className="palate-kds-table">{order.table_number}</h2>
          <div className="palate-kds-meta">
            <span className="palate-kds-order-num">{order.order_number}</span>
            {placedTime && (
              <span className="palate-kds-meta-group">
                <span aria-hidden="true">·</span>
                <span>{placedTime}</span>
              </span>
            )}
            {elapsed && (
              <span className="palate-kds-meta-group">
                <span aria-hidden="true">·</span>
                <span className="palate-kds-elapsed" aria-label={`Elapsed time ${elapsed}`}>
                  <Clock size={13} strokeWidth={2.2} aria-hidden />
                  {elapsed}
                </span>
              </span>
            )}
          </div>
        </div>
        <span className={`palate-kds-badge palate-kds-badge--${meta.modifier}`}>
          <StatusIcon size={13} strokeWidth={2.4} aria-hidden />
          {meta.label}
        </span>
      </header>

      <div className="palate-kds-card-body">
        <ul className="palate-kds-items" aria-label="Order items">
          {order.items.map((item) => {
            const modifiers = [item.variant_label, ...item.addon_labels, ...item.combo_labels]
              .filter(Boolean)
              .join(' · ');
            const itemMeta = getItemStatusMeta(item.status);
            const ItemIcon = itemMeta.Icon;
            const itemTime = formatOrderTime(item.created_at);
            const itemIsOpen = item.status === 'pending' || item.status === 'preparing';
            const thisItemBusy = busyItemId === item.id;

            return (
              <li
                key={item.id}
                className="palate-kds-item"
                data-testid={`chef-order-item-${item.id}`}
              >
                <div className="palate-kds-item-main">
                  <span className="palate-kds-qty">{item.quantity}×</span>
                  <span className="palate-kds-item-name">{item.item_name}</span>
                </div>
                {modifiers && <p className="palate-kds-item-mods">{modifiers}</p>}
                {item.specifications && (
                  <p className="palate-kds-item-spec">Note: {item.specifications}</p>
                )}

                <div className="palate-kds-item-footer">
                  <div className="palate-kds-item-meta">
                    {itemTime && (
                      <span className="palate-kds-item-time">
                        <Clock size={12} strokeWidth={2.1} aria-hidden />
                        {itemTime}
                      </span>
                    )}
                    <span
                      className={`palate-kds-item-status palate-kds-item-status--${itemMeta.modifier}`}
                    >
                      <ItemIcon size={12} strokeWidth={2.3} aria-hidden />
                      Status: {itemMeta.label}
                    </span>
                  </div>

                  {showActions && itemIsOpen && (
                    <div className="palate-kds-item-actions">
                      {item.status === 'pending' && (
                        <button
                          type="button"
                          className="palate-kds-item-btn palate-kds-item-btn--start"
                          disabled={cardBusy}
                          aria-label={`Start ${item.item_name}`}
                          onClick={() => onItemPreparing(order, item)}
                        >
                          {thisItemBusy ? (
                            <Loader2 size={12} className="palate-kds-spin" aria-hidden />
                          ) : (
                            <Flame size={12} strokeWidth={2.2} aria-hidden />
                          )}
                          Start
                        </button>
                      )}
                      <button
                        type="button"
                        className="palate-kds-item-btn palate-kds-item-btn--done"
                        disabled={cardBusy}
                        aria-label={`Mark ${item.item_name} done`}
                        onClick={() => onItemComplete(order, item)}
                      >
                        <Check size={12} strokeWidth={2.4} aria-hidden />
                        Done
                      </button>
                      <button
                        type="button"
                        className="palate-kds-item-btn palate-kds-item-btn--cancel"
                        disabled={cardBusy}
                        aria-label={`Cancel ${item.item_name}`}
                        onClick={() => onRequestItemReject(order, item)}
                      >
                        <X size={12} strokeWidth={2.4} aria-hidden />
                        Drop
                      </button>
                    </div>
                  )}
                </div>

                {item.status === 'rejected' && item.rejection_reason && (
                  <p className="palate-kds-item-rejection">Reason: {item.rejection_reason}</p>
                )}
              </li>
            );
          })}
        </ul>

        {order.customer_notes && (
          <div className="palate-kds-notes">
            <div className="palate-kds-notes-label">
              <MessageSquareText size={14} strokeWidth={2.2} aria-hidden />
              Customer Instructions
            </div>
            <p className="palate-kds-notes-text">{order.customer_notes}</p>
          </div>
        )}

        {order.status === 'rejected' && order.rejection_reason && (
          <p className="palate-kds-rejection">Reason: {order.rejection_reason}</p>
        )}
      </div>

      {showActions && hasOpenItems && (
        <footer className="palate-kds-card-actions">
          <div className="palate-kds-actions-primary">
            <button
              type="button"
              className={`palate-kds-btn ${
                hasPendingItems
                  ? 'palate-kds-btn--preparing-ready'
                  : 'palate-kds-btn--preparing-active'
              }`}
              disabled={cardBusy || !hasPendingItems}
              aria-label="PREPARING"
              aria-busy={isBusy}
              onClick={() => onPreparing(order)}
            >
              {isBusy ? (
                <Loader2 size={17} strokeWidth={2.2} className="palate-kds-spin" aria-hidden />
              ) : (
                <Flame size={17} strokeWidth={2.2} aria-hidden />
              )}
              <span>PREPARING</span>
            </button>
            <button
              type="button"
              className={`palate-kds-btn ${
                hasPendingItems
                  ? 'palate-kds-btn--complete-outline'
                  : 'palate-kds-btn--complete-solid'
              }`}
              disabled={cardBusy}
              aria-label="COMPLETE"
              aria-busy={isBusy}
              onClick={() => onComplete(order)}
            >
              <Check size={17} strokeWidth={2.4} aria-hidden />
              <span>COMPLETE</span>
            </button>
          </div>
          <div className="palate-kds-actions-secondary">
            {onPrintKot && (
              <button
                type="button"
                className="palate-kds-btn"
                aria-label={`Print KOT for ${order.order_number}`}
                onClick={() => onPrintKot(order)}
              >
                <Printer size={15} strokeWidth={2.2} aria-hidden />
                <span>KOT</span>
              </button>
            )}
            <button
              type="button"
              className="palate-kds-btn palate-kds-btn--reject"
              disabled={cardBusy}
              aria-label="REJECT"
              onClick={() => onRequestReject(order)}
            >
              <X size={16} strokeWidth={2.4} aria-hidden />
              <span>REJECT</span>
            </button>
          </div>
        </footer>
      )}
    </article>
  );
}
