'use client';

/**
 * Palate AI Agent v1 — dedicated in-account agent button + panel (premium,
 * credit-based usage: Starter trial credits, Professional medium, Enterprise
 * highest; never per-question). Design per approved mockup
 * palate-design/ai-agent-mockup. Backend enforces credits; this UI only
 * reflects real /agent/credits state and degrades honestly on bad payloads.
 */

import React, { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  ArrowRight,
  ArrowUp,
  Lock,
  Mic,
  Sparkles,
  TriangleAlert,
  X,
} from 'lucide-react';
import { BoundaryLink as Link } from '@/components/BoundaryLink';
import { ApiError, apiFetch, type ApiSchemas } from '@/lib/api-client';

type AgentCredits = ApiSchemas['AgentCreditsResponse'];
type AgentChat = ApiSchemas['AgentChatResponse'];
type SuggestedAction = ApiSchemas['AgentSuggestedAction'];

interface ChatTurn {
  role: 'user' | 'assistant';
  text: string;
  creditsUsed?: number;
  creditsRemaining?: number | null;
  actions?: SuggestedAction[];
  isError?: boolean;
}

interface BrowserSpeechRecognition {
  lang: string;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

const STARTER_CHIPS = [
  'Which dish should I push tonight?',
  'Show my slow movers',
  'How are sales today?',
  'Anything about to run out?',
];

function isCredits(value: unknown): value is AgentCredits {
  if (!value || typeof value !== 'object') return false;
  const v = value as Record<string, unknown>;
  return typeof v.used === 'number' && typeof v.plan_code === 'string';
}

function errorDetail(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const detail = err.detail as { detail?: string; code?: string } | string | undefined;
    if (typeof detail === 'string' && detail) return detail;
    if (detail && typeof detail === 'object' && detail.detail) return detail.detail;
    return err.message || fallback;
  }
  return fallback;
}

export function PalateAgent({ restaurantId }: { restaurantId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [input, setInput] = useState('');
  const [voiceUsed, setVoiceUsed] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [executing, setExecuting] = useState<string | null>(null);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  const creditsQuery = useQuery({
    queryKey: ['agent-credits', restaurantId],
    staleTime: 30_000,
    queryFn: async ({ signal }) => {
      const data = await apiFetch<unknown>(
        `/api/v1/restaurants/${restaurantId}/agent/credits`,
        { signal }
      );
      return isCredits(data) ? data : null;
    },
  });
  const credits = creditsQuery.data ?? null;
  const exhausted = Boolean(credits?.exhausted);
  const usedRatio =
    credits && credits.allowance && credits.allowance > 0
      ? Math.min(1, credits.used / credits.allowance)
      : 0;

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' });
  }, [turns, open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  const refreshCredits = () =>
    queryClient.invalidateQueries({ queryKey: ['agent-credits', restaurantId] });

  async function send(message: string) {
    const text = message.trim();
    if (!text || sending || exhausted) return;
    setSending(true);
    setInput('');
    const history = turns
      .filter((t) => !t.isError)
      .slice(-6)
      .map((t) => ({ role: t.role, text: t.text }));
    setTurns((prev) => [...prev, { role: 'user', text }]);
    try {
      const data = await apiFetch<AgentChat>(
        `/api/v1/restaurants/${restaurantId}/agent/chat`,
        {
          method: 'POST',
          body: JSON.stringify({
            message: text,
            input_mode: voiceUsed ? 'voice_chat' : 'chat',
            history,
          }),
        }
      );
      setTurns((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: data.answer,
          creditsUsed: data.credits_used,
          creditsRemaining: data.credits_remaining,
          actions: Array.isArray(data.suggested_actions) ? data.suggested_actions : [],
        },
      ]);
    } catch (err) {
      const status = err instanceof ApiError ? err.status : 0;
      setTurns((prev) => [
        ...prev,
        {
          role: 'assistant',
          isError: true,
          text:
            status === 402
              ? 'Your agent credits for this month are used up. Upgrade for a larger monthly pool — your menu, orders and billing keep working.'
              : errorDetail(err, 'Palate Agent could not answer. No credits were charged.'),
        },
      ]);
    } finally {
      setVoiceUsed(false);
      setSending(false);
      void refreshCredits();
    }
  }

  async function executeAction(action: SuggestedAction) {
    const key = `${action.type}:${action.item_id}`;
    if (!action.menu_id || !action.item_id || executing) return;
    setExecuting(key);
    try {
      const data = await apiFetch<ApiSchemas['AgentActionExecuteResponse']>(
        `/api/v1/restaurants/${restaurantId}/agent/actions/execute`,
        {
          method: 'POST',
          body: JSON.stringify({
            action_type: action.type,
            menu_id: action.menu_id,
            item_id: action.item_id,
            item_name: action.item_name ?? null,
            confirmed: true,
          }),
        }
      );
      setTurns((prev) => [
        ...prev,
        {
          role: 'assistant',
          text: `Done — ${data.item_name ?? data.item_id} is now ${
            data.availability === 'unavailable' ? 'sold out' : 'available'
          } on your live menu.`,
          creditsUsed: data.credits_used,
          creditsRemaining: data.credits_remaining,
        },
      ]);
    } catch (err) {
      setTurns((prev) => [
        ...prev,
        {
          role: 'assistant',
          isError: true,
          text: errorDetail(err, 'That action could not be completed. No credits were charged.'),
        },
      ]);
    } finally {
      setConfirming(null);
      setExecuting(null);
      void refreshCredits();
    }
  }

  function toggleVoice() {
    if (listening) {
      recognitionRef.current?.stop();
      return;
    }
    const speechWindow = window as Window & {
      SpeechRecognition?: new () => BrowserSpeechRecognition;
      webkitSpeechRecognition?: new () => BrowserSpeechRecognition;
    };
    const SpeechCtor = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition;
    if (!SpeechCtor) {
      setVoiceNotice('Voice input is unavailable in this browser. Type instead.');
      return;
    }
    const recognition = new SpeechCtor();
    recognition.lang = navigator.language || 'en-IN';
    recognition.onresult = (event) => {
      const spoken = event.results[0]?.[0]?.transcript;
      if (spoken) {
        setVoiceUsed(true);
        setInput((current) => (current ? `${current} ${spoken}` : spoken));
      }
    };
    recognition.onerror = () => setVoiceNotice('Voice input failed. Type instead.');
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setVoiceNotice('Listening…');
    setListening(true);
    recognition.start();
  }

  return (
    <>
      <button
        type="button"
        data-testid="palate-agent-fab"
        onClick={() => setOpen(true)}
        aria-label="Open Palate Agent"
        className="fixed right-5 bottom-5 z-40 flex min-h-14 items-center gap-3 rounded-full bg-marigold py-2.5 pr-5 pl-3 text-left text-espresso shadow-[0_16px_34px_rgba(242,169,59,0.5)] transition hover:brightness-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-espresso sm:right-7 sm:bottom-7"
      >
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-espresso text-marigold">
          <Sparkles className="h-4.5 w-4.5" aria-hidden />
        </span>
        <span className="leading-tight">
          <span className="block text-sm font-extrabold">Ask Palate Agent</span>
          <span className="block text-[11px] font-bold opacity-75">
            {credits
              ? credits.allowance === null
                ? 'Unlimited credits'
                : `${credits.remaining ?? 0} / ${credits.allowance} credits left`
              : 'AI credits'}
          </span>
        </span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Palate Agent"
          data-testid="palate-agent-panel"
          className="fixed inset-x-3 bottom-3 z-50 flex max-h-[calc(100dvh-1.5rem)] flex-col overflow-hidden rounded-3xl bg-porcelain shadow-2xl ring-1 ring-border sm:inset-x-auto sm:right-7 sm:bottom-7 sm:w-[400px]"
        >
          <div className="bg-espresso px-5 py-4 text-porcelain">
            <div className="flex items-center gap-3">
              <span className="grid h-10 w-10 shrink-0 place-items-center rounded-2xl bg-marigold text-espresso">
                <Sparkles className="h-5 w-5" aria-hidden />
              </span>
              <div className="min-w-0 flex-1">
                <h2 className="font-display text-xl leading-tight font-medium">Palate Agent</h2>
                <p className="text-xs opacity-75">
                  Knows your menu, orders &amp; sales · Premium
                </p>
              </div>
              <button
                type="button"
                aria-label="Close Palate Agent"
                onClick={() => setOpen(false)}
                className="grid h-10 w-10 shrink-0 place-items-center rounded-full transition hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-marigold"
              >
                <X className="h-5 w-5" aria-hidden />
              </button>
            </div>
            <div className="mt-4 rounded-2xl bg-white/10 px-3.5 py-3">
              <div className="flex items-center justify-between text-xs font-bold">
                <span>AI credits</span>
                <span data-testid="agent-credits-label">
                  {credits
                    ? credits.allowance === null
                      ? 'Unlimited'
                      : `${credits.remaining ?? 0} / ${credits.allowance} left`
                    : creditsQuery.isLoading
                      ? 'Loading…'
                      : 'Unavailable'}
                </span>
              </div>
              <div
                className="mt-2 h-2 overflow-hidden rounded-full bg-white/20"
                role="progressbar"
                aria-valuenow={Math.round(usedRatio * 100)}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-label="Agent credits used"
              >
                <div
                  className={`h-full rounded-full ${credits?.soft_warning || exhausted ? 'bg-paprika' : 'bg-marigold'}`}
                  style={{ width: `${Math.round(usedRatio * 100)}%` }}
                />
              </div>
              <p className="mt-1.5 text-[11px] opacity-75">
                {credits?.plan_code === 'starter'
                  ? 'Starter trial credits · '
                  : credits
                    ? `${credits.plan_code} monthly credits · `
                    : ''}
                chat, voice &amp; actions cost credits by weight — not per question
              </p>
            </div>
            {credits?.soft_warning && !exhausted && (
              <p className="mt-3 flex gap-2 rounded-2xl border border-marigold/50 bg-marigold/15 px-3.5 py-2.5 text-xs font-semibold">
                <TriangleAlert className="h-4 w-4 shrink-0 text-marigold" aria-hidden />
                Most of this month&apos;s credits are used. Professional includes a larger
                monthly pool, Enterprise the highest.
              </p>
            )}
          </div>

          <div ref={scrollRef} className="min-h-48 flex-1 space-y-3.5 overflow-y-auto px-5 py-5">
            {turns.length === 0 && !exhausted && (
              <>
                <div className="max-w-[88%] rounded-2xl rounded-bl-md border border-border bg-surface px-4 py-3 text-sm leading-relaxed">
                  Ask me about your menu, orders or sales. I&apos;ll always ask before
                  changing your menu, prices or billing.
                </div>
                <div className="flex flex-wrap gap-2">
                  {STARTER_CHIPS.map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      onClick={() => void send(chip)}
                      className="min-h-9 rounded-full border border-border bg-surface px-3.5 text-xs font-bold text-espresso transition hover:bg-oat focus-visible:outline-2 focus-visible:outline-paprika"
                    >
                      {chip}
                    </button>
                  ))}
                </div>
              </>
            )}
            {turns.map((turn, i) => (
              <div key={i} className={turn.role === 'user' ? 'flex justify-end' : ''}>
                <div
                  className={
                    turn.role === 'user'
                      ? 'max-w-[88%] rounded-2xl rounded-br-md bg-paprika px-4 py-3 text-sm leading-relaxed text-white'
                      : `max-w-[92%] rounded-2xl rounded-bl-md border px-4 py-3 text-sm leading-relaxed ${
                          turn.isError
                            ? 'border-paprika/40 bg-paprika/5 text-espresso'
                            : 'border-border bg-surface text-espresso'
                        }`
                  }
                >
                  <p className="whitespace-pre-wrap">{turn.text}</p>
                  {turn.creditsUsed !== undefined && (
                    <p className="mt-1.5 text-[11px] font-bold text-text-muted">
                      Used {turn.creditsUsed} credits
                      {turn.creditsRemaining !== null && turn.creditsRemaining !== undefined
                        ? ` · ${turn.creditsRemaining} left`
                        : ''}
                    </p>
                  )}
                  {turn.actions && turn.actions.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {turn.actions.map((action, j) => {
                        const key = `${action.type}:${action.item_id}`;
                        if (action.type === 'open_analytics' || action.type === 'open_menu_studio') {
                          return (
                            <Link
                              key={j}
                              href={
                                action.type === 'open_analytics'
                                  ? '/dashboard/analytics'
                                  : '/dashboard/studio'
                              }
                              className="inline-flex min-h-9 items-center rounded-full border border-border bg-porcelain px-3.5 text-xs font-bold text-espresso transition hover:bg-oat"
                            >
                              {action.label || 'Open'}
                            </Link>
                          );
                        }
                        return confirming === key ? (
                          <span key={j} className="inline-flex flex-wrap items-center gap-2">
                            <span className="text-xs font-bold">Confirm?</span>
                            <button
                              type="button"
                              disabled={executing === key}
                              onClick={() => void executeAction(action)}
                              className="min-h-9 rounded-full bg-espresso px-3.5 text-xs font-bold text-marigold transition disabled:opacity-50"
                            >
                              {executing === key ? 'Doing it…' : 'Yes, do it'}
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirming(null)}
                              className="min-h-9 rounded-full border border-border bg-surface px-3.5 text-xs font-bold"
                            >
                              Cancel
                            </button>
                          </span>
                        ) : (
                          <button
                            key={j}
                            type="button"
                            onClick={() => setConfirming(key)}
                            className="min-h-9 rounded-full bg-espresso px-3.5 text-xs font-bold text-marigold transition hover:brightness-125"
                          >
                            {action.label}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            ))}
            {sending && (
              <p role="status" className="text-xs font-bold text-text-muted">
                Palate Agent is thinking…
              </p>
            )}
            {exhausted && (
              <div
                data-testid="agent-credits-exhausted"
                className="rounded-3xl border border-marigold/50 bg-surface px-5 py-6 text-center"
              >
                <span className="mx-auto mb-3 grid h-14 w-14 place-items-center rounded-3xl bg-espresso text-marigold">
                  <Lock className="h-6 w-6" aria-hidden />
                </span>
                <h3 className="font-display text-xl font-medium text-espresso">
                  Credits exhausted
                </h3>
                <p className="mt-1.5 text-sm text-text-muted">
                  This month&apos;s agent credits are used up. Your menu, orders and billing
                  keep working — only the Agent pauses.
                </p>
                <Link
                  href="/dashboard/subscription"
                  className="mt-4 inline-flex min-h-11 items-center gap-2 rounded-full bg-paprika px-5 text-sm font-bold text-white transition hover:brightness-95"
                >
                  Upgrade for more credits
                  <ArrowRight className="h-4 w-4" aria-hidden />
                </Link>
                <p className="mt-3 text-[11px] text-text-muted">
                  Failed agent calls are never charged.
                </p>
              </div>
            )}
          </div>

          {!exhausted && (
            <div className="border-t border-border bg-surface px-4 py-3.5">
              {voiceNotice && (
                <p role="status" className="pb-2 text-center text-[11px] font-semibold text-text-muted">
                  {voiceNotice}
                </p>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void send(input);
                }}
                className="flex items-center gap-2 rounded-full border-[1.5px] border-border py-1.5 pr-1.5 pl-4 focus-within:border-marigold"
              >
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask anything about your restaurant…"
                  aria-label="Ask Palate Agent"
                  className="min-w-0 flex-1 bg-transparent text-sm text-espresso outline-none placeholder:text-text-muted"
                />
                <button
                  type="button"
                  aria-label={listening ? 'Stop voice input' : 'Start voice input'}
                  onClick={toggleVoice}
                  className={`grid h-10 w-10 shrink-0 place-items-center rounded-full text-espresso transition ${
                    listening ? 'animate-pulse bg-paprika text-white' : 'bg-marigold hover:brightness-95'
                  }`}
                >
                  <Mic className="h-4 w-4" aria-hidden />
                </button>
                <button
                  type="submit"
                  aria-label="Send to Palate Agent"
                  disabled={sending || !input.trim()}
                  className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-paprika text-white transition disabled:opacity-40"
                >
                  <ArrowUp className="h-4 w-4" aria-hidden />
                </button>
              </form>
              <p className="pt-2 text-center text-[11px] text-text-muted">
                Voice &amp; actions use credits · confirm-before-execute on every change
              </p>
            </div>
          )}
        </div>
      )}
    </>
  );
}
