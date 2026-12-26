'use client';

import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Mic, Send, Sparkles, Trash2, Upload, X } from 'lucide-react';
import { ManagerShell } from '@/components/ManagerShell';
import { MenuSubNav } from '@/components/menu/MenuSubNav';
import { VoiceDictationSheet } from '@/components/menu/VoiceDictationSheet';
import { useAuth } from '@/context/AuthContext';
import { useToast } from '@/context/ToastContext';
import {
  apiFetch,
  ApiError,
  type StudioIngestResponse,
  type StudioSessionResponse,
} from '@/lib/api-client';

function StudioContent() {
  const queryClient = useQueryClient();
  const { activeRestaurant, activeMenu } = useAuth();
  const { notify } = useToast();
  const restId = activeRestaurant?.id;
  const menuId = activeMenu?.id;

  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [message, setMessage] = useState('');
  const [sending, setSending] = useState(false);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const [uploading, setUploading] = useState(false);

  const sessionsQuery = useQuery({
    queryKey: ['studio-sessions', restId],
    enabled: Boolean(restId),
    queryFn: ({ signal }) =>
      apiFetch<StudioSessionResponse[]>(`/api/v1/restaurants/${restId}/studio/sessions`, {
        signal,
      }),
  });

  const sessions = useMemo(() => sessionsQuery.data ?? [], [sessionsQuery.data]);
  const activeSession = useMemo(
    () => sessions.find((s) => s.id === activeSessionId) ?? sessions[0] ?? null,
    [sessions, activeSessionId]
  );

  const ensureSession = async (): Promise<string> => {
    if (activeSession) return activeSession.id;
    const created = await apiFetch<StudioSessionResponse>(
      `/api/v1/restaurants/${restId}/studio/sessions`,
      {
        method: 'POST',
        body: JSON.stringify({ menu_id: menuId || null, title: 'Menu Studio Session' }),
      }
    );
    setActiveSessionId(created.id);
    await sessionsQuery.refetch();
    return created.id;
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!restId || !message.trim()) return;
    setSending(true);
    try {
      const sid = await ensureSession();
      const updated = await apiFetch<StudioSessionResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions/${sid}/messages`,
        {
          method: 'POST',
          body: JSON.stringify({ message: message.trim(), menu_id: menuId || null }),
        }
      );
      setMessage('');
      // The POST returns the full updated session (incl. pending proposal);
      // apply it directly instead of refetching the list, which can race
      // and briefly render the pre-message session without the proposal.
      setActiveSessionId(updated.id);
      queryClient.setQueryData<StudioSessionResponse[]>(['studio-sessions', restId], (old) => {
        const list = old ?? [];
        if (list.some((s) => s.id === updated.id)) {
          return list.map((s) => (s.id === updated.id ? updated : s));
        }
        return [updated, ...list.filter((s) => s.id !== sid)];
      });
    } catch (err) {
      notify('error', 'Studio error', err instanceof ApiError ? err.message : undefined);
    } finally {
      setSending(false);
    }
  };

  const handleApplyProposal = async () => {
    if (!restId || !activeSession?.pending_proposal) return;
    try {
      await apiFetch(
        `/api/v1/restaurants/${restId}/studio/sessions/${activeSession.id}/proposals/${activeSession.pending_proposal.proposal_id}/apply`,
        { method: 'POST' }
      );
      queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
      await sessionsQuery.refetch();
      notify('success', 'Changes added to draft');
    } catch (err) {
      notify('error', 'Apply failed', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleRejectProposal = async () => {
    if (!restId || !activeSession?.pending_proposal) return;
    try {
      await apiFetch(
        `/api/v1/restaurants/${restId}/studio/sessions/${activeSession.id}/proposals/${activeSession.pending_proposal.proposal_id}/reject`,
        { method: 'POST' }
      );
      await sessionsQuery.refetch();
    } catch (err) {
      notify('error', 'Could not discard proposal', err instanceof ApiError ? err.message : undefined);
    }
  };

  const handleFileIngest = async (file: File) => {
    if (!restId) return;
    setUploading(true);
    try {
      const sid = await ensureSession();
      const fd = new FormData();
      fd.append('files', file);
      if (menuId) fd.append('menu_id', menuId);
      const res = await apiFetch<StudioIngestResponse>(
        `/api/v1/restaurants/${restId}/studio/sessions/${sid}/ingest`,
        { method: 'POST', isFormData: true, body: fd }
      );
      await sessionsQuery.refetch();
      queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
      notify('success', `Extracted ${res.items_extracted} items`, 'Staged in draft for review.');
    } catch (err) {
      notify('error', 'Upload failed', err instanceof ApiError ? err.message : undefined);
    } finally {
      setUploading(false);
    }
  };

  const handleDeleteSession = async (sid: string) => {
    if (!restId) return;
    try {
      await apiFetch(`/api/v1/restaurants/${restId}/studio/sessions/${sid}`, {
        method: 'DELETE',
      });
      if (activeSessionId === sid) setActiveSessionId(null);
      await sessionsQuery.refetch();
      notify('success', 'Session deleted');
    } catch (err) {
      notify('error', 'Could not delete session', err instanceof ApiError ? err.message : undefined);
    }
  };

  if (!activeRestaurant) return null;

  return (
    <div className="space-y-6">
      <header className="space-y-5">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="font-display text-3xl font-medium tracking-tight text-espresso sm:text-4xl">
              AI Menu Studio
            </h1>
            <p className="mt-1.5 text-sm text-text-muted">
              Chat or dictate to build and update your menu — every change waits in draft.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setVoiceOpen(true)}
              className="inline-flex min-h-11 items-center gap-2 rounded-full bg-marigold px-5 text-sm font-semibold text-espresso hover:brightness-95"
            >
              <Mic className="h-4 w-4" aria-hidden />
              Add by voice
            </button>
            <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 rounded-full border border-espresso/25 bg-surface px-4 text-sm font-semibold text-espresso hover:bg-oat">
              <Upload className="h-4 w-4 text-text-muted" aria-hidden />
              {uploading ? 'Uploading…' : 'Upload file'}
              <input
                type="file"
                accept=".jpg,.jpeg,.png,.webp,.pdf,.csv,.xlsx,.xls,.json"
                className="sr-only"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) void handleFileIngest(file);
                }}
              />
            </label>
          </div>
        </div>
        <MenuSubNav active="studio" />
      </header>

      {sessions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          {sessions.map((s) => {
            const isActive = activeSession?.id === s.id;
            return (
              <div
                key={s.id}
                className={`inline-flex items-center gap-1 rounded-full border pl-3.5 pr-1.5 py-1 text-xs font-semibold transition ${
                  isActive
                    ? 'border-espresso bg-espresso text-porcelain'
                    : 'border-border bg-surface text-text-muted'
                }`}
              >
                <button type="button" onClick={() => setActiveSessionId(s.id)}>
                  {s.title}
                </button>
                <button
                  type="button"
                  aria-label={`Delete session ${s.title}`}
                  onClick={() => void handleDeleteSession(s.id)}
                  className="inline-flex h-6 w-6 items-center justify-center rounded-full opacity-75 hover:opacity-100"
                >
                  <Trash2 className="h-3 w-3" aria-hidden />
                </button>
              </div>
            );
          })}
        </div>
      )}

      <section className="flex min-h-[420px] flex-col rounded-3xl border border-border bg-surface">
        <div className="flex-1 space-y-4 overflow-y-auto p-6">
          {(activeSession?.messages ?? []).length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center py-12 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-marigold/25 text-espresso">
                <Sparkles className="h-6 w-6" aria-hidden />
              </div>
              <p className="mt-4 font-display text-2xl text-espresso">
                Just say it — Palate writes the menu
              </p>
              <p className="mt-1 max-w-sm text-xs text-text-muted">
                Try: “Add Masala Dosa at ₹140 veg south indian, and mark Cold Coffee sold out.”
              </p>
            </div>
          ) : (
            (activeSession?.messages ?? []).map((m, idx) => (
              <div
                key={idx}
                className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                <div
                  className={`max-w-[82%] rounded-2xl px-4 py-3 text-sm leading-6 ${
                    m.role === 'user'
                      ? 'bg-espresso text-porcelain'
                      : 'bg-porcelain text-espresso border border-border'
                  }`}
                >
                  {String(m.text ?? m.content ?? '')}
                </div>
              </div>
            ))
          )}

          {activeSession?.pending_proposal && (
            <div className="rounded-2xl border border-marigold/60 bg-marigold/10 p-4">
              <p className="text-xs font-bold uppercase tracking-[0.08em] text-espresso">
                Proposed draft changes
              </p>
              <p className="mt-1 text-sm font-semibold text-espresso">
                {activeSession.pending_proposal.summary}
              </p>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleApplyProposal}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-full bg-herb px-4 text-xs font-semibold text-white"
                >
                  <Check className="h-3.5 w-3.5" aria-hidden />
                  Apply to draft
                </button>
                <button
                  type="button"
                  onClick={handleRejectProposal}
                  className="inline-flex min-h-9 items-center gap-1.5 rounded-full border border-border bg-surface px-4 text-xs font-semibold text-text-muted hover:text-espresso"
                >
                  <X className="h-3.5 w-3.5" aria-hidden />
                  Discard
                </button>
              </div>
            </div>
          )}
        </div>

        <form onSubmit={handleSend} className="flex items-center gap-2 border-t border-border p-4">
          <input
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="Describe a dish, price change, or upload instruction…"
            className="min-h-11 flex-1 rounded-full border border-border bg-porcelain px-5 text-sm text-espresso focus:border-marigold focus:outline-2 focus:outline-offset-1 focus:outline-marigold/40"
          />
          <button
            type="submit"
            disabled={sending || !message.trim()}
            aria-label="Send message"
            className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-marigold text-espresso transition hover:brightness-95 disabled:opacity-50"
          >
            <Send className="h-4 w-4" aria-hidden />
          </button>
        </form>
      </section>

      {voiceOpen && restId && (
        <VoiceDictationSheet
          open={voiceOpen}
          restaurantId={restId}
          menuId={menuId}
          onClose={() => setVoiceOpen(false)}
          onApplied={() => {
            queryClient.invalidateQueries({ queryKey: ['menu-draft', restId, menuId] });
            void sessionsQuery.refetch();
          }}
        />
      )}
    </div>
  );
}

export default function StudioPage() {
  return (
    <ManagerShell>
      <StudioContent />
    </ManagerShell>
  );
}
