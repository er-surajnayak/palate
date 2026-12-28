'use client';

import React, { useEffect, useRef } from 'react';
import { Loader2, X, XCircle } from 'lucide-react';
import type { ChefOrderItemResponse, ChefOrderResponse } from '@/lib/api-client';

export interface RejectOrderModalProps {
  order: ChefOrderResponse | null;
  item?: ChefOrderItemResponse | null;
  reason: string;
  isBusy: boolean;
  onReasonChange: (value: string) => void;
  onClose: () => void;
  onConfirm: () => void;
}

export function RejectOrderModal({
  order,
  item = null,
  reason,
  isBusy,
  onReasonChange,
  onClose,
  onConfirm,
}: RejectOrderModalProps) {
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (!order) return;
    textareaRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !isBusy) {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [order, isBusy, onClose]);

  if (!order) return null;

  return (
    <div
      className="palate-kds-modal-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !isBusy) {
          onClose();
        }
      }}
    >
      <div
        className="palate-kds-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="kds-reject-title"
      >
        <div className="palate-kds-modal-head">
          <h2 id="kds-reject-title" className="palate-kds-modal-title">
            {item
              ? `Reject ${item.item_name} from ${order.order_number}?`
              : `Reject ${order.order_number} (${order.table_number})?`}
          </h2>
          <button
            type="button"
            className="palate-kds-modal-close"
            aria-label="Close dialog"
            disabled={isBusy}
            onClick={onClose}
          >
            <X size={20} strokeWidth={2} aria-hidden />
          </button>
        </div>

        <div className="palate-kds-modal-body">
          <p className="palate-kds-modal-text">
            {item
              ? 'This item will be marked as REJECTED and immediately visible on the Owner Dashboard. Other items in the table order are unaffected.'
              : 'The order will be marked as REJECTED and immediately visible on the Owner Dashboard. It will not be deleted.'}
          </p>
          <div>
            <label htmlFor="chef-reject-reason" className="palate-kds-field-label">
              Reason (optional)
            </label>
            <textarea
              ref={textareaRef}
              id="chef-reject-reason"
              className="palate-kds-textarea"
              placeholder="e.g., Out of paneer, kitchen closing shortly…"
              rows={3}
              value={reason}
              disabled={isBusy}
              onChange={(event) => onReasonChange(event.target.value)}
            />
          </div>
        </div>

        <div className="palate-kds-modal-foot">
          <button
            type="button"
            className="palate-kds-modal-btn palate-kds-modal-btn--cancel"
            disabled={isBusy}
            onClick={onClose}
          >
            Cancel
          </button>
          <button
            type="button"
            className="palate-kds-modal-btn palate-kds-modal-btn--danger"
            disabled={isBusy}
            aria-busy={isBusy}
            onClick={onConfirm}
          >
            {isBusy ? (
              <Loader2 size={17} strokeWidth={2.2} className="palate-kds-spin" aria-hidden />
            ) : (
              <XCircle size={17} strokeWidth={2.2} aria-hidden />
            )}
            <span>Confirm Reject</span>
          </button>
        </div>
      </div>
    </div>
  );
}
