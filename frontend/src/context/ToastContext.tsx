'use client';

import React, { createContext, useCallback, useContext, useState } from 'react';

export interface ToastItem {
  id: string;
  kind: 'success' | 'error' | 'info' | 'warning';
  title: string;
  subtitle?: string;
}

interface ToastContextValue {
  notify: (kind: ToastItem['kind'], title: string, subtitle?: string) => void;
}

const ToastContext = createContext<ToastContextValue>({ notify: () => {} });

const kindStyles: Record<ToastItem['kind'], string> = {
  success: 'border-herb/60',
  error: 'border-paprika/60',
  info: 'border-marigold/70',
  warning: 'border-marigold/70',
};

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const notify = useCallback((kind: ToastItem['kind'], title: string, subtitle?: string) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev, { id, kind, title, subtitle }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 5000);
  }, []);

  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-[min(22rem,calc(100vw-2.5rem))] flex-col gap-3 font-sans"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role="status"
            className={`pointer-events-auto rounded-card border bg-surface p-4 text-espresso shadow-lg ${kindStyles[t.kind]}`}
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-sm font-bold">{t.title}</p>
                {t.subtitle && <p className="mt-1 text-sm leading-6 text-text-muted">{t.subtitle}</p>}
              </div>
              <button
                type="button"
                aria-label="Dismiss notification"
                onClick={() => setToasts((prev) => prev.filter((item) => item.id !== t.id))}
                className="text-lg leading-none text-text-muted hover:text-espresso"
              >
                ×
              </button>
            </div>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
