'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Mic,
  Pencil,
  RotateCcw,
  Square,
  Trash2,
  X,
} from 'lucide-react';
import { apiFetch, ApiError, type StudioProposal, type StudioSessionResponse } from '@/lib/api-client';
import { useToast } from '@/context/ToastContext';

type DictationLanguage = 'en' | 'hi' | 'hinglish';
type SheetPhase = 'capture' | 'parsing' | 'preview';

export interface ParsedVoiceChange {
  id: string;
  kind: 'new' | 'update';
  name: string;
  price?: string | null;
  priceHeard?: string | null;
  category?: string | null;
  dietary?: string | null;
  spice?: string | null;
  availability?: string | null;
  summary: string;
  status: 'accepted' | 'rejected';
  edited?: boolean;
  rawOp?: Record<string, unknown>;
}

const LANGUAGE_CHIPS: Array<{ id: DictationLanguage; label: string; apiLang?: string }> = [
  { id: 'en', label: 'English', apiLang: 'en' },
  { id: 'hi', label: 'हिन्दी', apiLang: 'hi' },
  { id: 'hinglish', label: 'Hinglish', apiLang: undefined },
];

function highlightEntities(text: string): React.ReactNode {
  const tokenRegex = /(₹\s?\d+(?:\.\d{1,2})?|\b(?:rupees|rs\.?)\s?\d+\b|\b(?:sold out|unavailable|out of stock|add|new|price|change|update|make|veg|non-veg|spicy|mild|hot)\b)/gi;
  const parts = text.split(tokenRegex);
  return parts.map((part, idx) => {
    if (tokenRegex.test(part)) {
      tokenRegex.lastIndex = 0;
      return (
        <mark
          key={idx}
          className="rounded-md bg-marigold/30 px-1 py-0.5 font-semibold text-espresso"
        >
          {part}
        </mark>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function slugifyId(text: string): string {
  return (
    text
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '_')
      .replace(/^_+|_+$/g, '') || `item_${Date.now()}`
  );
}

function proposalToChangeCards(proposal: StudioProposal): ParsedVoiceChange[] {
  const rawOps = (proposal.compiled_ops ?? []) as Array<Record<string, unknown>>;
  if (rawOps.length === 0) {
    return [];
  }
  return rawOps.map((op, index) => {
    const opType = String(op.op_type ?? op.type ?? 'update_item');
    const isNew = opType === 'create_item';
    const item = (op.item ?? op.payload ?? op) as Record<string, unknown>;
    const rawPrice = item.base_price ?? op.new_price ?? item.price ?? op.price;
    const priceStr = rawPrice != null && rawPrice !== '' ? String(rawPrice) : null;
    const avail = item.availability ?? op.availability;
    const availStr = avail ? String(avail) : null;
    const name = String(
      item.original_name ??
        op.new_original_name ??
        item.item_name ??
        item.name ??
        op.item_id ??
        `Change ${index + 1}`
    );
    return {
      id: `op-${index}`,
      kind: isNew ? 'new' : 'update',
      name,
      price: priceStr,
      priceHeard: priceStr ? `₹${priceStr}` : null,
      category: String(op.category_name ?? op.target_category_name ?? item.category_name ?? '') || null,
      dietary: item.dietary_type ? String(item.dietary_type) : null,
      spice: item.spice_level ? String(item.spice_level) : null,
      availability: availStr,
      summary: String(op.summary ?? op.note ?? `${isNew ? 'Add' : 'Update'} ${name}`),
      status: 'accepted',
      edited: false,
      rawOp: op,
    };
  });
}

function buildManualOpFromChange(chg: ParsedVoiceChange): Record<string, unknown> | null {
  const raw = chg.rawOp ?? {};
  const opType = String(raw.op_type ?? (chg.kind === 'new' ? 'create_item' : ''));

  if (opType === 'create_item' || chg.kind === 'new') {
    const baseItem = (raw.item ?? {}) as Record<string, unknown>;
    const cleanName = chg.name.trim();
    const numericPrice = chg.price != null && chg.price.trim() !== '' ? Number(chg.price) : null;
    return {
      op_type: 'create_item',
      category_name: String(raw.category_name ?? chg.category ?? 'General'),
      ...(raw.subcategory_name ? { subcategory_name: raw.subcategory_name } : {}),
      item: {
        ...baseItem,
        item_id: String(baseItem.item_id ?? slugifyId(cleanName)),
        original_name: cleanName,
        normalised_name: cleanName.toLowerCase(),
        base_price: numericPrice != null && Number.isFinite(numericPrice) ? numericPrice : baseItem.base_price ?? null,
        dietary_type: String(baseItem.dietary_type ?? chg.dietary ?? 'unknown'),
        availability: String(baseItem.availability ?? chg.availability ?? 'available'),
      },
    };
  }

  if (opType === 'update_price' && raw.item_id) {
    const numericPrice = chg.price != null && chg.price.trim() !== '' ? Number(chg.price) : Number(raw.new_price);
    return {
      op_type: 'update_price',
      item_id: String(raw.item_id),
      new_price: Number.isFinite(numericPrice) ? numericPrice : 0,
      ...(raw.variant_id ? { variant_id: raw.variant_id } : {}),
    };
  }

  if (opType === 'change_availability' && raw.item_id) {
    return {
      op_type: 'change_availability',
      item_id: String(raw.item_id),
      availability: String(chg.availability ?? raw.availability ?? 'unavailable'),
    };
  }

  if (opType === 'rename_item' && raw.item_id) {
    return {
      op_type: 'rename_item',
      item_id: String(raw.item_id),
      new_original_name: chg.name.trim(),
    };
  }

  return Object.keys(raw).length > 0 ? raw : null;
}

export function VoiceDictationSheet({
  open,
  restaurantId,
  menuId,
  onClose,
  onApplied,
  initialPhase,
  initialTranscript,
  initialChanges,
}: {
  open: boolean;
  restaurantId: string;
  menuId?: string | null;
  onClose: () => void;
  onApplied: () => void;
  initialPhase?: SheetPhase;
  initialTranscript?: string;
  initialChanges?: ParsedVoiceChange[];
}) {
  const { notify } = useToast();
  const [phase, setPhase] = useState<SheetPhase>(initialPhase ?? 'capture');
  const [lang, setLang] = useState<DictationLanguage>('hinglish');
  const [recording, setRecording] = useState(false);
  const [transcript, setTranscript] = useState(initialTranscript ?? '');
  const [editingTranscript, setEditingTranscript] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [proposal, setProposal] = useState<StudioProposal | null>(null);
  const [changes, setChanges] = useState<ParsedVoiceChange[]>(initialChanges ?? []);
  const [editingChangeId, setEditingChangeId] = useState<string | null>(null);
  const [applying, setApplying] = useState(false);

  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const lastParsedTranscriptRef = useRef<string>('');

  useEffect(() => {
    return () => {
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stop();
      }
    };
  }, []);

  const acceptedChanges = useMemo(
    () => changes.filter((c) => c.status === 'accepted'),
    [changes]
  );
  const acceptedCount = acceptedChanges.length;

  if (!open) return null;

  const startRecording = async () => {
    setErrorMsg(null);
    if (typeof window === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      setErrorMsg('Microphone recording is not supported in this browser. Type your dictation below instead.');
      setEditingTranscript(true);
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        if (blob.size > 0) {
          await transcribeAudio(blob);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setRecording(true);
    } catch {
      setErrorMsg('Microphone access was denied. You can edit or type your dictation instead.');
      setEditingTranscript(true);
    }
  };

  const stopRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
      mediaRecorderRef.current.stop();
    }
    setRecording(false);
  };

  const transcribeAudio = async (blob: Blob) => {
    setPhase('parsing');
    setErrorMsg(null);
    try {
      const fd = new FormData();
      fd.append('file', blob, 'dictation.webm');
      const selectedLang = LANGUAGE_CHIPS.find((l) => l.id === lang)?.apiLang;
      if (selectedLang) fd.append('language', selectedLang);

      const res = await apiFetch<{ text: string }>('/api/v1/audio/transcribe', {
        method: 'POST',
        isFormData: true,
        body: fd,
      });
      const heard = res.text.trim();
      const combined = transcript.trim() ? `${transcript.trim()} ${heard}` : heard;
      setTranscript(combined);
      await parseWithStudio(combined);
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : 'Could not transcribe audio. You can type or edit the transcript manually.'
      );
      setEditingTranscript(true);
      setPhase('capture');
    }
  };

  const parseWithStudio = async (text: string) => {
    const clean = text.trim();
    if (!clean) {
      setErrorMsg('Record or type a menu update first.');
      setPhase('capture');
      return;
    }

    // Avoid duplicate re-parse when user returns via "Say more" without adding new speech.
    if (proposal && clean === lastParsedTranscriptRef.current) {
      setPhase('preview');
      return;
    }

    setPhase('parsing');
    setErrorMsg(null);
    try {
      // Discard previous unapplied proposal before creating a fresh parse.
      if (sessionId && proposal?.proposal_id) {
        await apiFetch(
          `/api/v1/restaurants/${restaurantId}/studio/sessions/${sessionId}/proposals/${proposal.proposal_id}/reject`,
          { method: 'POST' }
        ).catch(() => {});
      }

      let sid = sessionId;
      if (!sid) {
        const created = await apiFetch<StudioSessionResponse>(
          `/api/v1/restaurants/${restaurantId}/studio/sessions`,
          {
            method: 'POST',
            body: JSON.stringify({ menu_id: menuId || null, title: 'Voice Dictation' }),
          }
        );
        sid = created.id;
        setSessionId(sid);
      }

      const updated = await apiFetch<StudioSessionResponse>(
        `/api/v1/restaurants/${restaurantId}/studio/sessions/${sid}/messages`,
        {
          method: 'POST',
          body: JSON.stringify({ message: clean, menu_id: menuId || null }),
        }
      );

      if (updated.pending_proposal) {
        const cards = proposalToChangeCards(updated.pending_proposal);
        if (cards.length === 0) {
          setErrorMsg('No structured menu changes were detected. Try mentioning dish names and prices clearly.');
          setPhase('capture');
          setEditingTranscript(true);
          return;
        }
        lastParsedTranscriptRef.current = clean;
        setProposal(updated.pending_proposal);
        setChanges(cards);
        setPhase('preview');
      } else {
        setErrorMsg('No structured menu changes were detected. Try mentioning dish names and prices clearly.');
        setPhase('capture');
        setEditingTranscript(true);
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : 'Could not parse dictation into menu changes.'
      );
      setPhase('capture');
    }
  };

  const handleApplyToDraft = async () => {
    setErrorMsg(null);
    if (!sessionId || !proposal?.proposal_id) {
      setErrorMsg('No parsed proposal is ready to save. Please review or re-parse your dictation.');
      return;
    }
    if (acceptedChanges.length === 0) {
      setErrorMsg('Accept at least one change to add to draft, or click Discard.');
      return;
    }

    const allAcceptedUnedited =
      acceptedChanges.length === changes.length && acceptedChanges.every((c) => !c.edited);

    setApplying(true);
    try {
      if (allAcceptedUnedited) {
        await apiFetch(
          `/api/v1/restaurants/${restaurantId}/studio/sessions/${sessionId}/proposals/${proposal.proposal_id}/apply`,
          { method: 'POST' }
        );
      } else {
        if (!menuId) {
          setErrorMsg('Select a menu before applying partial or edited voice changes.');
          setApplying(false);
          return;
        }
        const ops = acceptedChanges
          .map(buildManualOpFromChange)
          .filter((op): op is Record<string, unknown> => Boolean(op));
        if (ops.length === 0) {
          setErrorMsg('Could not compile accepted changes into menu operations.');
          setApplying(false);
          return;
        }

        // Apply ONLY the accepted/edited operations to the draft revision.
        await apiFetch(`/api/v1/restaurants/${restaurantId}/menus/${menuId}/operations`, {
          method: 'POST',
          body: JSON.stringify({
            expected_revision_number: Math.max(1, proposal.base_revision_number),
            change_reason: `Voice dictation (${acceptedChanges.length} of ${changes.length} accepted)`,
            operations: ops,
          }),
        });

        // Reject the superseded full server proposal so it isn't applied later.
        await apiFetch(
          `/api/v1/restaurants/${restaurantId}/studio/sessions/${sessionId}/proposals/${proposal.proposal_id}/reject`,
          { method: 'POST' }
        ).catch(() => {});
      }

      notify(
        'success',
        `Added ${acceptedChanges.length} ${acceptedChanges.length === 1 ? 'change' : 'changes'} to draft`,
        'Review and publish when ready.'
      );
      onApplied();
      onClose();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : 'Failed to apply changes to draft.');
    } finally {
      setApplying(false);
    }
  };

  const handleRejectAll = async () => {
    if (sessionId && proposal?.proposal_id) {
      apiFetch(
        `/api/v1/restaurants/${restaurantId}/studio/sessions/${sessionId}/proposals/${proposal.proposal_id}/reject`,
        { method: 'POST' }
      ).catch(() => {});
    }
    setProposal(null);
    setChanges([]);
    lastParsedTranscriptRef.current = '';
    setPhase('capture');
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Add by voice"
      className="fixed inset-0 z-50 flex items-end justify-center bg-espresso/50 backdrop-blur-xs sm:items-center sm:p-4"
    >
      <div className="flex h-full w-full flex-col bg-porcelain sm:h-auto sm:max-h-[90vh] sm:max-w-xl sm:rounded-3xl sm:border sm:border-border sm:shadow-2xl">
        {/* Top bar */}
        <div className="flex items-center justify-between border-b border-border px-5 py-4">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-marigold text-espresso">
              <Mic className="h-4 w-4" aria-hidden />
            </span>
            <div>
              <h2 className="font-display text-lg font-medium text-espresso">Add by voice</h2>
              <p className="text-[11px] font-medium text-text-muted">
                Just say it — Palate writes the draft
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label="Close voice sheet"
            onClick={() => {
              if (recording) stopRecording();
              onClose();
            }}
            className="inline-flex h-9 w-9 items-center justify-center rounded-full text-text-muted hover:bg-oat hover:text-espresso"
          >
            <X className="h-5 w-5" aria-hidden />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto px-5 py-6">
          {errorMsg && (
            <div
              role="alert"
              className="mb-5 rounded-2xl border border-paprika/40 bg-paprika/5 px-4 py-3 text-xs font-medium text-paprika"
            >
              {errorMsg}
            </div>
          )}

          {phase === 'capture' && (
            <div className="flex flex-col items-center space-y-6">
              {/* Language chips */}
              <div className="flex flex-wrap items-center justify-center gap-2">
                {LANGUAGE_CHIPS.map((chip) => {
                  const active = lang === chip.id;
                  return (
                    <button
                      key={chip.id}
                      type="button"
                      onClick={() => setLang(chip.id)}
                      className={`inline-flex min-h-9 items-center rounded-full px-4 text-xs font-semibold transition ${
                        active
                          ? 'bg-espresso text-porcelain'
                          : 'border border-border bg-surface text-text-muted hover:bg-oat hover:text-espresso'
                      }`}
                    >
                      {chip.label}
                    </button>
                  );
                })}
              </div>

              {/* Big marigold mic */}
              <div className="relative flex flex-col items-center py-4">
                {recording && (
                  <span
                    aria-hidden
                    className="absolute inset-0 m-auto h-32 w-32 animate-ping rounded-full bg-marigold/35"
                  />
                )}
                <button
                  type="button"
                  aria-label={recording ? 'Stop recording' : 'Start voice dictation'}
                  onClick={recording ? stopRecording : startRecording}
                  className="relative inline-flex h-24 w-24 items-center justify-center rounded-full bg-marigold text-espresso shadow-lg transition hover:brightness-95 active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-espresso"
                >
                  {recording ? (
                    <Square className="h-8 w-8 fill-espresso" aria-hidden />
                  ) : (
                    <Mic className="h-10 w-10" aria-hidden />
                  )}
                </button>

                {/* Waveform */}
                <div className="mt-5 flex h-7 items-center gap-1" aria-hidden>
                  {[40, 75, 100, 60, 85, 50, 95, 65, 45].map((h, idx) => (
                    <span
                      key={idx}
                      className={`w-1 rounded-full transition-all ${
                        recording ? 'animate-pulse bg-marigold' : 'bg-oat'
                      }`}
                      style={{
                        height: recording ? `${h}%` : '25%',
                        animationDelay: `${idx * 90}ms`,
                      }}
                    />
                  ))}
                </div>

                <p className="mt-3 text-center text-xs font-semibold text-text-muted">
                  {recording
                    ? 'Listening… tap Stop & review when done'
                    : 'Tap mic or dictate: "Add Paneer Tikka 280 veg, mark Cold Coffee sold out"'}
                </p>
              </div>

              {/* Live / editable transcript */}
              <div className="w-full rounded-2xl border border-border bg-surface p-4">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-[0.1em] text-text-muted">
                    Transcript
                  </span>
                  <button
                    type="button"
                    onClick={() => setEditingTranscript((prev) => !prev)}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-paprika hover:text-paprika-dark"
                  >
                    <Pencil className="h-3 w-3" aria-hidden />
                    {editingTranscript ? 'Done editing' : 'Edit transcript'}
                  </button>
                </div>

                {editingTranscript ? (
                  <textarea
                    aria-label="Dictation transcript"
                    rows={3}
                    value={transcript}
                    onChange={(e) => setTranscript(e.target.value)}
                    placeholder="e.g. Add Masala Dosa ₹140 south indian veg, mark Filter Coffee sold out"
                    className="w-full resize-none rounded-xl border border-border bg-porcelain p-3 text-sm text-espresso placeholder:text-text-muted/70 focus:border-marigold focus:outline-2 focus:outline-offset-1 focus:outline-marigold/40"
                  />
                ) : (
                  <p className="min-h-14 text-sm leading-6 text-espresso">
                    {transcript.trim() ? (
                      highlightEntities(transcript)
                    ) : (
                      <span className="text-text-muted/70">
                        Your words will appear here with dishes, prices, and statuses highlighted.
                      </span>
                    )}
                  </p>
                )}
              </div>
            </div>
          )}

          {phase === 'parsing' && (
            <div className="flex flex-col items-center justify-center py-14 text-center">
              <span
                aria-hidden
                className="h-10 w-10 animate-spin rounded-full border-3 border-oat border-t-marigold"
              />
              <p className="mt-5 font-display text-xl text-espresso">Parsing your menu…</p>
              <p className="mt-1.5 text-xs text-text-muted">
                Turning your dictation into draft changes with prices and tags.
              </p>
            </div>
          )}

          {phase === 'preview' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between gap-2 rounded-2xl bg-oat/55 px-4 py-3 text-xs text-espresso">
                <p className="truncate">
                  <span className="font-semibold">Heard:</span> {transcript}
                </p>
                <button
                  type="button"
                  onClick={() => setPhase('capture')}
                  className="shrink-0 font-semibold text-paprika hover:text-paprika-dark"
                >
                  Say more
                </button>
              </div>

              <div className="space-y-3">
                {changes.map((chg) => {
                  const isEditing = editingChangeId === chg.id;
                  const rejected = chg.status === 'rejected';

                  return (
                    <article
                      key={chg.id}
                      className={`rounded-2xl border p-4 transition ${
                        rejected
                          ? 'border-border/60 bg-oat/30 opacity-60'
                          : 'border-border bg-surface'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0 space-y-1.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`inline-flex rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-[0.06em] ${
                                chg.kind === 'new'
                                  ? 'bg-herb/15 text-herb'
                                  : 'bg-oat text-espresso'
                              }`}
                            >
                              {chg.kind === 'new' ? 'New dish' : 'Update dish'}
                            </span>
                            {chg.priceHeard && (
                              <span className="inline-flex rounded-full bg-marigold/25 px-2 py-0.5 text-[10px] font-semibold text-espresso">
                                Price heard as {chg.priceHeard}
                              </span>
                            )}
                            {chg.availability === 'unavailable' && (
                              <span className="inline-flex rounded-full bg-paprika/15 px-2 py-0.5 text-[10px] font-semibold text-paprika">
                                → Sold out
                              </span>
                            )}
                            {chg.edited && (
                              <span className="inline-flex rounded-full bg-oat px-2 py-0.5 text-[10px] font-semibold text-espresso">
                                Edited
                              </span>
                            )}
                          </div>

                          {isEditing ? (
                            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
                              <input
                                type="text"
                                value={chg.name}
                                onChange={(e) =>
                                  setChanges((prev) =>
                                    prev.map((c) =>
                                      c.id === chg.id
                                        ? { ...c, name: e.target.value, edited: true }
                                        : c
                                    )
                                  )
                                }
                                className="min-h-9 rounded-lg border border-border bg-porcelain px-3 text-sm text-espresso"
                              />
                              <input
                                type="text"
                                value={chg.price ?? ''}
                                placeholder="Price (₹)"
                                onChange={(e) =>
                                  setChanges((prev) =>
                                    prev.map((c) =>
                                      c.id === chg.id
                                        ? {
                                            ...c,
                                            price: e.target.value,
                                            priceHeard: e.target.value ? `₹${e.target.value}` : null,
                                            edited: true,
                                          }
                                        : c
                                    )
                                  )
                                }
                                className="min-h-9 rounded-lg border border-border bg-porcelain px-3 text-sm text-espresso"
                              />
                            </div>
                          ) : (
                            <>
                              <p className="text-base font-semibold text-espresso">
                                {chg.name}
                                {chg.price ? ` · ₹${chg.price}` : ''}
                              </p>
                              <p className="text-xs text-text-muted">
                                {[chg.category, chg.spice, chg.dietary]
                                  .filter(Boolean)
                                  .join(' · ') || chg.summary}
                              </p>
                            </>
                          )}
                        </div>

                        <div className="flex shrink-0 items-center gap-1">
                          <button
                            type="button"
                            aria-label={chg.status === 'accepted' ? 'Reject change' : 'Accept change'}
                            onClick={() =>
                              setChanges((prev) =>
                                prev.map((c) =>
                                  c.id === chg.id
                                    ? {
                                        ...c,
                                        status: c.status === 'accepted' ? 'rejected' : 'accepted',
                                      }
                                    : c
                                )
                              )
                            }
                            className={`inline-flex h-8 w-8 items-center justify-center rounded-full border transition ${
                              rejected
                                ? 'border-border bg-surface text-text-muted hover:text-herb'
                                : 'border-herb/40 bg-herb/10 text-herb hover:bg-herb/20'
                            }`}
                          >
                            {rejected ? (
                              <RotateCcw className="h-3.5 w-3.5" aria-hidden />
                            ) : (
                              <Check className="h-3.5 w-3.5" aria-hidden />
                            )}
                          </button>
                          <button
                            type="button"
                            aria-label="Edit change"
                            onClick={() => setEditingChangeId(isEditing ? null : chg.id)}
                            className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-border bg-porcelain text-text-muted hover:text-espresso"
                          >
                            <Pencil className="h-3.5 w-3.5" aria-hidden />
                          </button>
                          <button
                            type="button"
                            aria-label="Remove change"
                            onClick={() =>
                              setChanges((prev) => prev.filter((c) => c.id !== chg.id))
                            }
                            className="inline-flex h-8 w-8 items-center justify-center rounded-full text-text-muted hover:bg-paprika/10 hover:text-paprika"
                          >
                            <Trash2 className="h-3.5 w-3.5" aria-hidden />
                          </button>
                        </div>
                      </div>
                    </article>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-surface px-5 py-4 sm:rounded-b-3xl">
          {phase === 'capture' ? (
            <>
              <button
                type="button"
                onClick={() => {
                  if (recording) stopRecording();
                  onClose();
                }}
                className="inline-flex min-h-11 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  if (recording) {
                    stopRecording();
                  } else {
                    void parseWithStudio(transcript);
                  }
                }}
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full bg-marigold px-6 text-sm font-semibold text-espresso transition hover:brightness-95"
              >
                Stop &amp; review
              </button>
            </>
          ) : phase === 'preview' ? (
            <>
              <button
                type="button"
                onClick={handleRejectAll}
                className="inline-flex min-h-11 items-center rounded-full px-4 text-sm font-semibold text-text-muted hover:bg-oat hover:text-espresso"
              >
                Discard
              </button>
              <button
                type="button"
                disabled={applying || acceptedCount === 0}
                onClick={handleApplyToDraft}
                className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full bg-herb px-6 text-sm font-semibold text-white transition hover:brightness-95 disabled:opacity-50"
              >
                {applying
                  ? 'Saving to draft…'
                  : `Add ${acceptedCount} ${acceptedCount === 1 ? 'change' : 'changes'} to draft`}
              </button>
            </>
          ) : (
            <p className="w-full text-center text-xs text-text-muted">Confirm-before-save · draft only</p>
          )}
        </div>
      </div>
    </div>
  );
}
