'use client';

import React, { useRef, useState } from 'react';
import { ArrowLeft, Info, Send, Sparkles } from 'lucide-react';
import type { AskPalateContext, AskPalateMessage } from '@/lib/customer/ask-palate-contracts';
import { Badge, Button } from './ui';

const STARTERS = [
  'What vegetarian dishes are under ₹200?',
  'Compare popular starters for sharing',
  'Suggest a meal combo within ₹400',
  'Which dishes have no declared dairy allergens?',
];

export function AskPalateView({
  context,
  onBackToMenu,
}: {
  context: AskPalateContext;
  onBackToMenu: () => void;
}) {
  const [messages, setMessages] = useState<AskPalateMessage[]>([]);
  const [input, setInput] = useState('');
  const seqRef = useRef(0);

  const sendPrompt = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    const now = new Date().toISOString();
    const userSeq = ++seqRef.current;
    const noticeSeq = ++seqRef.current;
    const userMsg: AskPalateMessage = {
      id: `u-${userSeq}`,
      role: 'user',
      text: trimmed,
      createdAt: now,
    };
    const noticeMsg: AskPalateMessage = {
      id: `s-${noticeSeq}`,
      role: 'system_notice',
      text: `Ask Palate AI is currently under development for ${context.restaurantName} and will connect in Phase 4. Please use the Menu tab to search, filter by dietary/budget, and shortlist dishes directly.`,
      createdAt: now,
      clarificationOptions: ['Browse Menu Filters'],
    };
    setMessages((prev) => [...prev, userMsg, noticeMsg]);
    setInput('');
  };

  return (
    <div className="mx-auto flex min-h-[75dvh] max-w-2xl flex-col px-4 py-4">
      <div className="mb-4 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={onBackToMenu}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--palate-ink-muted)] hover:text-[var(--palate-ink)]"
        >
          <ArrowLeft className="h-4 w-4" /> Back to Menu
        </button>
        <Badge className="bg-[var(--palate-accent)]/12 text-[var(--palate-accent)]">
          <Sparkles className="h-3 w-3" /> Ask Palate · Preview
        </Badge>
      </div>

      <div className="mb-4 rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-4 text-xs text-[var(--palate-ink-muted)] flex items-start gap-2.5">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-[var(--palate-accent)]" />
        <div>
          <p className="font-semibold text-[var(--palate-ink)]">
            Conversational Dining Assistant (Under Development — Phase 4)
          </p>
          <p className="mt-0.5">
            This interface is ready for {context.restaurantName} ({context.currency}
            {context.tableNumber ? ` · Table ${context.tableNumber}` : ''}). Live AI recommendations are not connected yet.
          </p>
        </div>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto pb-4">
        {messages.length === 0 ? (
          <div className="space-y-3 pt-4">
            <p className="text-xs font-semibold uppercase tracking-wider text-[var(--palate-ink-muted)]">
              Suggested Starters
            </p>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {STARTERS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => sendPrompt(prompt)}
                  className="rounded-2xl border border-[var(--palate-border)] bg-[var(--palate-surface)] p-3.5 text-left text-sm text-[var(--palate-ink)] transition hover:border-[var(--palate-accent)]"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm ${
                  msg.role === 'user'
                    ? 'bg-[var(--palate-accent)] text-[var(--palate-accent-ink)]'
                    : 'border border-[var(--palate-border)] bg-[var(--palate-surface)] text-[var(--palate-ink)]'
                }`}
              >
                <p>{msg.text}</p>
                {msg.clarificationOptions && msg.clarificationOptions.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {msg.clarificationOptions.map((opt) => (
                      <Button key={opt} type="button" size="sm" variant="outline" onClick={onBackToMenu}>
                        {opt}
                      </Button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))
        )}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          sendPrompt(input);
        }}
        className="safe-pb sticky bottom-0 flex items-center gap-2 border-t border-[var(--palate-border)] bg-[var(--palate-bg)] pt-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={`Ask about ${context.restaurantName}'s menu...`}
          aria-label="Ask Palate"
          className="h-11 flex-1 rounded-xl border border-[var(--palate-border)] bg-[var(--palate-surface)] px-3.5 text-sm text-[var(--palate-ink)] placeholder:text-[var(--palate-ink-muted)] focus:border-[var(--palate-accent)] focus:outline-none"
        />
        <Button type="submit" size="icon" aria-label="Send message" disabled={!input.trim()}>
          <Send className="h-4 w-4" />
        </Button>
      </form>
    </div>
  );
}
