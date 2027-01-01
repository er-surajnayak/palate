'use client';

import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import {
  AlertTriangle,
  Loader2,
  Mic,
  RefreshCw,
  RotateCcw,
  Send,
  ShoppingBag,
  Sparkles,
  Square,
  WifiOff,
} from 'lucide-react';
import {
  clearStoredSessionToken,
  ConversationApiError,
  createConversationSession,
  getConversationSession,
  readStoredSessionToken,
  resetOrEndConversation,
  streamConversationMessage,
  transcribeGuestAudio,
  type ConversationalTurnResponse,
  type DiningPreferences,
  type RecommendationCardData,
} from '@/lib/customer/ask-palate-api';
import { API_BASE_URL } from '@/lib/api-client';
import type { AskPalateContext } from '@/lib/customer/ask-palate-contracts';
import {
  ActivePreferencesBar,
  BudgetSummaryCardView,
  DishComparisonCardView,
  MealCombinationCardView,
  RecommendationCardItem,
} from './AskPalateCards';
import { Button } from './ui';

interface ChatTurnItem {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  createdAt: string;
  turnResponse?: ConversationalTurnResponse;
  isError?: boolean;
  retryPayload?: { message: string; clientRequestId: string };
}

interface BrowserSpeechRecognition {
  lang: string;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

const STARTERS = [
  'What vegetarian dishes are under ₹200?',
  'We are 3 people, 1 vegetarian, budget ₹800',
  'Suggest something spicy with drinks',
  'Compare popular starters for sharing',
];

function makeClientRequestId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `req-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function AskPalateView({
  context,
  isOnline,
  addedItemKeys,
  pendingPrompt,
  onConsumePendingPrompt,
  onBackToMenu,
  onOpenDish,
  onAddRecommendation,
  onAddMeal,
  onMenuRevisionChanged,
  shortlistCount = 0,
  shortlistTotalDisplay,
  onOpenShortlist,
}: {
  context: AskPalateContext;
  isOnline: boolean;
  addedItemKeys: Set<string>;
  pendingPrompt?: string | null;
  onConsumePendingPrompt?: () => void;
  onBackToMenu: () => void;
  onOpenDish: (itemId: string) => void;
  onAddRecommendation: (card: RecommendationCardData) => void;
  onAddMeal: (items: RecommendationCardData[]) => void;
  onMenuRevisionChanged?: () => void;
  shortlistCount?: number;
  shortlistTotalDisplay?: string;
  onOpenShortlist?: () => void;
}) {
  const inputId = useId();
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const trackEvent = useCallback(
    (eventType: 'recommendation_click' | 'shortlist_add', itemId: string) => {
      if (!sessionToken || !isOnline) return;
      try {
        void fetch(
          `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(context.restaurantSlug)}/conversations/events`,
          {
            method: 'POST',
            headers: {
              'Content-Type': 'application/json',
              'X-Palate-Session-Token': sessionToken,
            },
            body: JSON.stringify({ event_type: eventType, item_id: itemId }),
            keepalive: true,
          }
        ).catch(() => {});
      } catch {
        // Never disrupt guest UX on telemetry failures
      }
    },
    [sessionToken, isOnline, context.restaurantSlug]
  );
  const handleTrackedOpenDish = useCallback(
    (itemId: string) => {
      trackEvent('recommendation_click', itemId);
      onOpenDish(itemId);
    },
    [trackEvent, onOpenDish]
  );
  const handleTrackedAddRecommendation = useCallback(
    (card: RecommendationCardData) => {
      trackEvent('shortlist_add', card.item_id);
      onAddRecommendation(card);
    },
    [trackEvent, onAddRecommendation]
  );
  const [preferences, setPreferences] = useState<DiningPreferences | null>(null);
  const [messages, setMessages] = useState<ChatTurnItem[]>([]);
  const [input, setInput] = useState('');
  const [voiceNotice, setVoiceNotice] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const recognitionRef = useRef<BrowserSpeechRecognition | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const recordTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [loadingStage, setLoadingStage] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [restoring, setRestoring] = useState(
    () => Boolean(readStoredSessionToken(context.restaurantSlug, context.menuId) && isOnline)
  );

  const abortRef = useRef<AbortController | null>(null);
  const sendingRef = useRef(false);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const seqRef = useRef(0);

  // Restore active session from sessionStorage if present for this restaurant + menu
  useEffect(() => {
    const existingToken = readStoredSessionToken(context.restaurantSlug, context.menuId);
    if (!existingToken || !isOnline) return;
    let cancelled = false;
    getConversationSession(context.restaurantSlug, existingToken)
      .then((sess) => {
        if (cancelled) return;
        setSessionToken(sess.session_token);
        setPreferences(sess.preferences);
        const restored: ChatTurnItem[] = (sess.messages ?? []).map((m, idx) => {
          const rec = m as Record<string, unknown>;
          return {
            id: `restored-${idx}`,
            role: rec.role === 'user' ? 'user' : 'assistant',
            text: String(rec.text ?? ''),
            createdAt: String(rec.created_at ?? new Date().toISOString()),
            turnResponse: rec.turn_response as ConversationalTurnResponse | undefined,
          };
        });
        setMessages(restored);
      })
      .catch((err) => {
        if (err instanceof ConversationApiError && (err.status === 404 || err.status === 410)) {
          clearStoredSessionToken(context.restaurantSlug, context.menuId);
          if (!cancelled) {
            setSessionToken(null);
            setPreferences(null);
            setMessages([]);
            setSessionNotice(
              'Your previous chat session expired and earlier preferences were cleared. Send a message to start fresh.'
            );
          }
        }
      })
      .finally(() => {
        if (!cancelled) setRestoring(false);
      });
    return () => {
      cancelled = true;
    };
  }, [context.restaurantSlug, context.menuId, isOnline]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages, isSending]);

  const ensureSession = useCallback(
    async (signal?: AbortSignal): Promise<string> => {
      if (sessionToken) return sessionToken;
      const stored = readStoredSessionToken(context.restaurantSlug, context.menuId);
      if (stored) {
        setSessionToken(stored);
        return stored;
      }
      const created = await createConversationSession(
        context.restaurantSlug,
        context.menuId,
        context.tableNumber,
        signal
      );
      setSessionToken(created.session_token);
      setPreferences(created.preferences);
      return created.session_token;
    },
    [sessionToken, context.restaurantSlug, context.menuId, context.tableNumber]
  );

  // Guest voice: record locally and transcribe via the guest Whisper endpoint
  // (authenticated by the Ask Palate session). Browser SpeechRecognition is
  // only a fallback when recording is unavailable; typing always works. The
  // transcript lands in the composer for review, never auto-sent.
  const startBrowserSpeechFallback = useCallback(() => {
    const speechWindow = window as Window & { SpeechRecognition?: new () => BrowserSpeechRecognition; webkitSpeechRecognition?: new () => BrowserSpeechRecognition };
    const SpeechCtor = speechWindow.SpeechRecognition ?? speechWindow.webkitSpeechRecognition;
    if (!SpeechCtor) {
      setVoiceNotice('Voice input is unavailable in this browser. Type your request instead.');
      return;
    }
    const recognition = new SpeechCtor();
    recognition.lang = navigator.language || 'en-IN';
    recognition.onresult = (event) => {
      const spoken = event.results[0]?.[0]?.transcript;
      if (spoken) setInput((current) => (current ? `${current} ${spoken}` : spoken));
    };
    recognition.onerror = () => setVoiceNotice('Voice input failed. Type your request instead.');
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setVoiceNotice('Listening…');
    setListening(true);
    recognition.start();
  }, []);

  const toggleVoiceInput = useCallback(async () => {
    if (listening) {
      if (recorderRef.current && recorderRef.current.state !== 'inactive') {
        recorderRef.current.stop();
      } else {
        recognitionRef.current?.stop();
      }
      return;
    }
    if (
      typeof MediaRecorder === 'undefined' ||
      !navigator.mediaDevices?.getUserMedia
    ) {
      startBrowserSpeechFallback();
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setVoiceNotice('Microphone permission was denied. Type your request instead.');
      return;
    }
    const chunks: Blob[] = [];
    const recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (event) => {
      if (event.data.size > 0) chunks.push(event.data);
    };
    recorder.onstop = () => {
      if (recordTimeoutRef.current) clearTimeout(recordTimeoutRef.current);
      stream.getTracks().forEach((track) => track.stop());
      setListening(false);
      const audio = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
      if (audio.size === 0) {
        setVoiceNotice('No audio was recorded. Tap the mic and try again, or type instead.');
        return;
      }
      setTranscribing(true);
      setVoiceNotice('Transcribing…');
      void (async () => {
        try {
          const token = await ensureSession();
          const lang = (navigator.language || 'en').split('-')[0];
          const result = await transcribeGuestAudio(context.restaurantSlug, token, audio, {
            tableNumber: context.tableNumber,
            language: lang,
          });
          const spoken = result.text.trim();
          if (spoken) {
            setInput((current) => (current ? `${current} ${spoken}` : spoken));
            setVoiceNotice(null);
          } else {
            setVoiceNotice('Could not hear that clearly. Try again, or type your request.');
          }
        } catch (err) {
          setVoiceNotice(
            err instanceof ConversationApiError && err.status === 429
              ? 'Voice limit reached for a moment. Type your request, or try again shortly.'
              : 'Voice transcription failed. Type your request instead.'
          );
        } finally {
          setTranscribing(false);
        }
      })();
    };
    recorderRef.current = recorder;
    setVoiceNotice('Listening… tap the mic again to finish.');
    setListening(true);
    recorder.start();
    // Cap a single dictation at 30s, well under the backend 5 MB limit.
    recordTimeoutRef.current = setTimeout(() => {
      if (recorder.state !== 'inactive') recorder.stop();
    }, 30_000);
  }, [listening, ensureSession, startBrowserSpeechFallback, context.restaurantSlug, context.tableNumber]);

  const sendMessage = useCallback(
    async (rawText: string, existingRequestId?: string) => {
      const text = rawText.trim();
      if (!text || sendingRef.current) return;
      if (!isOnline) return;

      sendingRef.current = true;
      setIsSending(true);
      setLoadingStage('Checking menu & preferences...');

      const clientRequestId = existingRequestId ?? makeClientRequestId();
      const now = new Date().toISOString();

      if (!existingRequestId) {
        setInput('');
        if (textareaRef.current) {
          textareaRef.current.style.height = 'auto';
        }
        setMessages((prev) => [
          ...prev,
          { id: `u-${++seqRef.current}`, role: 'user', text, createdAt: now },
        ]);
      } else {
        // Remove previous error bubble before retrying same clientRequestId
        setMessages((prev) => prev.filter((m) => !(m.isError && m.retryPayload?.clientRequestId === existingRequestId)));
      }

      const controller = new AbortController();
      abortRef.current = controller;

      const attemptTurn = async (tokenToUse: string): Promise<ConversationalTurnResponse> => {
        return streamConversationMessage(context.restaurantSlug, tokenToUse, {
          message: text,
          clientRequestId,
          signal: controller.signal,
          onStage: (stage) => {
            if (stage === 'validated') {
              setLoadingStage('Verifying prices & dietary safety...');
            }
          },
        });
      };

      try {
        let token = await ensureSession(controller.signal);
        let result: ConversationalTurnResponse;
        try {
          result = await attemptTurn(token);
        } catch (err) {
          if (err instanceof ConversationApiError && (err.status === 410 || err.status === 404)) {
            clearStoredSessionToken(context.restaurantSlug, context.menuId);
            setSessionToken(null);
            setPreferences(null);
            setMessages((prev) => prev.filter((m) => m.role === 'user' && m.text === text).slice(-1));
            setSessionNotice(
              'Your previous chat session expired and earlier preferences were cleared. A fresh conversation was started.'
            );
            const fresh = await createConversationSession(
              context.restaurantSlug,
              context.menuId,
              context.tableNumber,
              controller.signal
            );
            token = fresh.session_token;
            setSessionToken(token);
            result = await attemptTurn(token);
          } else {
            throw err;
          }
        }

        setPreferences(result.preferences);
        if ((result.safety_warnings ?? []).some((w) => w.toLowerCase().includes('updated during your session'))) {
          onMenuRevisionChanged?.();
        }

        setMessages((prev) => [
          ...prev,
          {
            id: `a-${++seqRef.current}`,
            role: 'assistant',
            text: result.message,
            createdAt: new Date().toISOString(),
            turnResponse: result,
          },
        ]);
      } catch (err) {
        if ((err as Error).name === 'AbortError') {
          setMessages((prev) => [
            ...prev,
            {
              id: `err-${++seqRef.current}`,
              role: 'assistant',
              text: 'Stopped waiting for a response. You can retry without duplicating your turn.',
              createdAt: new Date().toISOString(),
              isError: true,
              retryPayload: { message: text, clientRequestId },
            },
          ]);
        } else {
          let friendly = 'Could not reach Ask Palate right now. Please try again or browse the menu directly.';
          if (err instanceof ConversationApiError) {
            if (err.status === 429) {
              friendly = 'Too many requests in a short time. Please wait a moment and retry.';
            } else if (err.status === 503) {
              friendly = 'Our AI dining assistant is temporarily busy or quota-limited. You can retry or browse the menu directly.';
            } else if (err.detail) {
              friendly = err.detail;
            }
          }
          setMessages((prev) => [
            ...prev,
            {
              id: `err-${++seqRef.current}`,
              role: 'assistant',
              text: friendly,
              createdAt: new Date().toISOString(),
              isError: true,
              retryPayload: { message: text, clientRequestId },
            },
          ]);
        }
      } finally {
        sendingRef.current = false;
        abortRef.current = null;
        setIsSending(false);
        setLoadingStage(null);
      }
    },
    [
      isOnline,
      ensureSession,
      context.restaurantSlug,
      context.menuId,
      context.tableNumber,
      onMenuRevisionChanged,
    ]
  );

  // Trigger pending prompt from ShortlistSheet ("Ask Palate about shortlist")
  useEffect(() => {
    if (pendingPrompt && isOnline && !sendingRef.current) {
      onConsumePendingPrompt?.();
      void sendMessage(pendingPrompt);
    }
  }, [pendingPrompt, isOnline, onConsumePendingPrompt, sendMessage]);

  const handleStopWaiting = () => {
    abortRef.current?.abort();
  };

  const handleResetConversation = async () => {
    if (isSending) return;
    if (sessionToken && isOnline) {
      try {
        const resetSess = await resetOrEndConversation(context.restaurantSlug, sessionToken, false);
        setPreferences(resetSess.preferences);
        setMessages([]);
        return;
      } catch {
        clearStoredSessionToken(context.restaurantSlug, context.menuId);
      }
    }
    setSessionToken(null);
    setPreferences(null);
    setSessionNotice(null);
    setMessages([]);
  };

  return (
    <div className="mx-auto flex min-h-[78dvh] max-w-2xl flex-col px-4 py-3">
      <p className="mb-3 rounded-2xl bg-[#F2A93B]/15 px-3 py-2 text-xs font-semibold text-[var(--palate-ink)]">Recommendations only from {context.restaurantName}&apos;s live menu. Confirm allergens and availability with staff.</p>
      {/* Compact Context Bar */}
      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--palate-ink-muted)]">
          <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--palate-accent)]" />
          <span>AI Waiter · Live menu</span>
        </span>
        <div className="flex items-center gap-1.5">
          {shortlistCount > 0 && onOpenShortlist && (
            <button
              type="button"
              onClick={onOpenShortlist}
              className="inline-flex min-h-[32px] shrink-0 whitespace-nowrap items-center gap-1.5 rounded-full bg-[var(--palate-ink)] px-2.5 text-xs font-semibold text-[var(--palate-bg)]"
            >
              <ShoppingBag className="h-3 w-3 shrink-0 text-[var(--palate-accent)]" />
              Shortlist · {shortlistCount} {shortlistCount === 1 ? 'item' : 'items'}
              {shortlistTotalDisplay ? ` (${shortlistTotalDisplay})` : ''}
            </button>
          )}
          {messages.length > 0 && (
            <button
              type="button"
              onClick={handleResetConversation}
              disabled={isSending}
              className="inline-flex min-h-[32px] items-center gap-1 rounded-full border border-[var(--palate-border)] px-2.5 text-xs font-medium text-[var(--palate-ink-muted)] hover:text-[var(--palate-ink)] disabled:opacity-45"
            >
              <RotateCcw className="h-3 w-3" /> New Chat
            </button>
          )}
        </div>
      </div>

      {/* Session Expiry Notice */}
      {sessionNotice && (
        <div
          role="status"
          className="mb-2.5 flex items-start justify-between gap-2 rounded-2xl border border-amber-500/40 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-800 dark:text-amber-200"
        >
          <span className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>{sessionNotice}</span>
          </span>
          <button
            type="button"
            onClick={() => setSessionNotice(null)}
            className="shrink-0 font-semibold hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Offline Notice */}
      {!isOnline && (
        <div className="mb-3 flex items-start gap-2.5 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-200">
          <WifiOff className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <p className="font-semibold">You are offline</p>
            <p className="mt-0.5">
              Ask Palate requires an internet connection. Your cached menu and shortlist remain available on the Menu tab.
            </p>
          </div>
        </div>
      )}

      {/* Active Authoritative Preferences */}
      <ActivePreferencesBar
        preferences={preferences}
        currency={context.currency}
        disabled={isSending || !isOnline}
        onQuickPrompt={(p) => void sendMessage(p)}
        onResetSession={handleResetConversation}
      />

      {/* Conversation Thread */}
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto pb-6 scroll-pb-24">
        {restoring ? (
          <div className="space-y-3 py-6">
            <div className="h-14 animate-pulse rounded-2xl bg-[var(--palate-surface-muted)]" />
            <div className="h-24 animate-pulse rounded-2xl bg-[var(--palate-surface-muted)]" />
          </div>
        ) : messages.length === 0 ? (
          <div className="space-y-4 pt-3">
            <div className="rounded-3xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-4 space-y-1.5">
              <p className="text-sm font-semibold text-[var(--palate-ink)]">
                Ask {context.restaurantName}&apos;s AI Waiter
              </p>
              <p className="text-xs leading-relaxed text-[var(--palate-ink-muted)]">
                Tell me your group size, dietary needs, spice or flavour preferences, or total budget — every dish and price is verified against the live published menu.
              </p>
            </div>
            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
                Try asking
              </p>
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                {STARTERS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    disabled={!isOnline || isSending}
                    onClick={() => void sendMessage(prompt)}
                    className="min-h-[44px] rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-3.5 text-left text-sm text-[var(--palate-ink)] transition hover:border-[var(--palate-accent)] disabled:opacity-50"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          messages.map((msg) => {
            const turn = msg.turnResponse;
            return (
              <div
                key={msg.id}
                className={`flex flex-col ${msg.role === 'user' ? 'items-end' : 'items-start'} gap-2`}
              >
                <div
                  className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                    msg.role === 'user'
                      ? 'bg-[var(--palate-accent)] text-[var(--palate-accent-ink)]'
                      : msg.isError
                      ? 'border border-red-500/35 bg-red-500/8 text-[var(--palate-ink)]'
                      : 'border border-[var(--palate-border)] bg-[var(--palate-surface)] text-[var(--palate-ink)]'
                  }`}
                >
                  <p>{msg.text}</p>

                  {msg.isError && (
                    <div className="mt-2.5 flex flex-wrap gap-2">
                      {msg.retryPayload && (
                        <Button
                          type="button"
                          size="sm"
                          variant="primary"
                          disabled={!isOnline || isSending}
                          onClick={() =>
                            void sendMessage(
                              msg.retryPayload!.message,
                              msg.retryPayload!.clientRequestId
                            )
                          }
                        >
                          <RefreshCw className="h-3.5 w-3.5" /> Retry
                        </Button>
                      )}
                      <Button type="button" size="sm" variant="outline" onClick={onBackToMenu}>
                        Browse Menu
                      </Button>
                    </div>
                  )}
                </div>

                {turn && (
                  <div className="w-full max-w-[94%] space-y-2.5">
                    {(turn.safety_warnings?.length ?? 0) > 0 && (
                      <div className="rounded-xl border border-amber-500/30 bg-amber-500/8 px-3 py-2 text-xs text-amber-800 dark:text-amber-200 space-y-1">
                        {(turn.safety_warnings ?? []).map((w, i) => (
                          <p key={i} className="flex items-start gap-1.5">
                            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                            <span>{w}</span>
                          </p>
                        ))}
                      </div>
                    )}

                    {turn.budget_summary && <BudgetSummaryCardView summary={turn.budget_summary} />}

                    {turn.meal_combination && (
                      <MealCombinationCardView
                        meal={turn.meal_combination}
                        onAddMeal={onAddMeal}
                        onOpenDish={handleTrackedOpenDish}
                      />
                    )}

                    {turn.comparison && (
                      <DishComparisonCardView
                        comparison={turn.comparison}
                        onOpenDish={handleTrackedOpenDish}
                        onAddRecommendation={handleTrackedAddRecommendation}
                      />
                    )}

                    {!turn.meal_combination &&
                      !turn.comparison &&
                      (turn.recommendations?.length ?? 0) > 0 && (
                        <div className="space-y-2">
                          {(turn.recommendations ?? []).map((card, idx) => {
                            const key = `${card.item_id}:${card.variant_id ?? 'base'}`;
                            return (
                              <RecommendationCardItem
                                key={`${key}:${idx}`}
                                card={card}
                                added={addedItemKeys.has(key)}
                                onOpenDish={handleTrackedOpenDish}
                                onAddRecommendation={handleTrackedAddRecommendation}
                              />
                            );
                          })}
                        </div>
                      )}

                    {(turn.clarification_options?.length ?? 0) > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {(turn.clarification_options ?? []).map((opt) => (
                          <button
                            key={opt}
                            type="button"
                            disabled={!isOnline || isSending}
                            onClick={() => void sendMessage(opt)}
                            className="min-h-[34px] rounded-full border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3 py-1 text-xs font-medium text-[var(--palate-ink)] hover:border-[var(--palate-accent)] disabled:opacity-45"
                          >
                            {opt}
                          </button>
                        ))}
                      </div>
                    )}

                    {(turn.recommendations?.length ?? 0) === 0 &&
                      !turn.meal_combination &&
                      !turn.comparison &&
                      (turn.clarification_options?.length ?? 0) === 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          <button
                            type="button"
                            disabled={isSending}
                            onClick={handleResetConversation}
                            className="min-h-[34px] rounded-full border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3 py-1 text-xs font-medium text-[var(--palate-ink)] hover:border-[var(--palate-accent)]"
                          >
                            Start Fresh
                          </button>
                          <button
                            type="button"
                            onClick={onBackToMenu}
                            className="min-h-[34px] rounded-full border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3 py-1 text-xs font-medium text-[var(--palate-ink)] hover:border-[var(--palate-accent)]"
                          >
                            Browse Menu
                          </button>
                        </div>
                      )}
                  </div>
                )}
              </div>
            );
          })
        )}

        {isSending && (
          <div className="flex items-center justify-between gap-2 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] px-4 py-3 text-xs text-[var(--palate-ink-muted)]">
            <span className="inline-flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-[var(--palate-accent)]" />
              {loadingStage || 'Thinking...'}
            </span>
            <button
              type="button"
              onClick={handleStopWaiting}
              className="inline-flex items-center gap-1 rounded-lg border border-[var(--palate-border)] px-2.5 py-1 text-xs font-medium text-[var(--palate-ink)] hover:border-[var(--palate-accent)]"
            >
              <Square className="h-2.5 w-2.5 fill-current" /> Stop
            </button>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Auto-resizing IME-safe Composer */}
      {voiceNotice && <p role="status" className="mb-2 text-xs text-[var(--palate-ink-muted)]">{voiceNotice}</p>}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void sendMessage(input);
        }}
        className="safe-pb sticky bottom-0 flex items-end gap-2 border-t border-[var(--palate-border)] bg-[var(--palate-bg)] pt-3"
      >
        <label htmlFor={inputId} className="sr-only">
          Ask Palate about the menu
        </label>
        <textarea
          ref={textareaRef}
          id={inputId}
          rows={1}
          maxLength={600}
          value={input}
          disabled={!isOnline}
          onChange={(e) => {
            setInput(e.target.value);
            if (!CSS.supports?.('field-sizing', 'content')) {
              e.target.style.height = 'auto';
              e.target.style.height = `${Math.min(e.target.scrollHeight, 128)}px`;
            }
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              if (e.nativeEvent.isComposing || e.keyCode === 229) return;
              void sendMessage(input);
            }
          }}
          placeholder={
            isOnline
              ? `Ask about ${context.restaurantName}'s menu...`
              : 'Reconnect to ask Palate...'
          }
          className="min-h-[44px] max-h-32 w-full resize-none rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3.5 py-2.5 text-sm text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)] focus:border-[var(--palate-accent)] focus:outline-none [field-sizing:content] disabled:opacity-55"
        />
        <button type="button" aria-label={listening ? 'Stop voice input' : 'Start voice input'} disabled={!isOnline || isSending || transcribing}
          onClick={() => { void toggleVoiceInput(); }}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-[var(--palate-border)] bg-[#F2A93B] text-[var(--palate-ink)] disabled:opacity-50">{transcribing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Mic className="h-4 w-4" />}</button>
        <Button
          type="submit"
          size="icon"
          aria-label="Send message"
          disabled={!isOnline || isSending || !input.trim()}
          className="h-11 w-11 shrink-0"
        >
          <Send className="h-4 w-4" />
        </Button>
      </form>
    </div>
  );
}
