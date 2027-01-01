import { API_BASE_URL, type ApiSchemas } from '@/lib/api-client';

export type ConversationSessionResponse = ApiSchemas['ConversationSessionResponse'];
export type TranscriptionResponse = ApiSchemas['TranscriptionResponse'];
export type ConversationalTurnResponse = ApiSchemas['ConversationalTurnResponse'];
export type DiningPreferences = ApiSchemas['DiningPreferences'];
export type RecommendationCardData = ApiSchemas['RecommendationCard'];
export type DishComparisonCardData = ApiSchemas['DishComparisonCard'];
export type MealCombinationCardData = ApiSchemas['MealCombinationCard'];
export type BudgetSummaryCardData = ApiSchemas['BudgetSummaryCard'];

export class ConversationApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

interface StoredSessionRef {
  sessionToken: string;
  expiresAt: string;
}

function getSessionStorageKey(slug: string, menuId: string): string {
  return `palate:chat-session:${slug}:${menuId}`;
}

export function readStoredSessionToken(slug: string, menuId: string): string | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.sessionStorage.getItem(getSessionStorageKey(slug, menuId));
    if (!raw) return null;
    const parsed = JSON.parse(raw) as StoredSessionRef;
    const expMs = Date.parse(parsed.expiresAt);
    if (!parsed.sessionToken || !Number.isFinite(expMs) || expMs <= Date.now()) {
      window.sessionStorage.removeItem(getSessionStorageKey(slug, menuId));
      return null;
    }
    return parsed.sessionToken;
  } catch {
    return null;
  }
}

export function writeStoredSessionToken(
  slug: string,
  menuId: string,
  sessionToken: string,
  expiresAt: string
): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.setItem(
      getSessionStorageKey(slug, menuId),
      JSON.stringify({ sessionToken, expiresAt } satisfies StoredSessionRef)
    );
  } catch {
    // Ignore storage quota errors in restricted browsing modes
  }
}

export function clearStoredSessionToken(slug: string, menuId: string): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.removeItem(getSessionStorageKey(slug, menuId));
  } catch {
    // Ignore
  }
}

async function parseErrorResponse(resp: Response): Promise<ConversationApiError> {
  let detail = resp.statusText || 'Request failed';
  try {
    const data = (await resp.json()) as { detail?: unknown; error?: unknown };
    if (typeof data?.detail === 'string') {
      detail = data.detail;
    } else if (data?.detail) {
      detail = JSON.stringify(data.detail);
    } else if (typeof data?.error === 'string') {
      detail = data.error;
    }
  } catch {
    // Non-JSON error body
  }
  return new ConversationApiError(resp.status, detail);
}

export async function createConversationSession(
  slug: string,
  menuId: string,
  tableNumber?: string | null,
  signal?: AbortSignal
): Promise<ConversationSessionResponse> {
  const resp = await fetch(
    `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(slug)}/conversations`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        menu_id: menuId,
        table_number: tableNumber ?? null,
      }),
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
      signal,
    }
  );
  if (!resp.ok) throw await parseErrorResponse(resp);
  const data = (await resp.json()) as ConversationSessionResponse;
  writeStoredSessionToken(slug, menuId, data.session_token, data.expires_at);
  return data;
}

export async function getConversationSession(
  slug: string,
  sessionToken: string,
  signal?: AbortSignal
): Promise<ConversationSessionResponse> {
  const resp = await fetch(
    `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(slug)}/conversations/session`,
    {
      method: 'GET',
      headers: { 'X-Palate-Session-Token': sessionToken },
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
      signal,
    }
  );
  if (!resp.ok) throw await parseErrorResponse(resp);
  return (await resp.json()) as ConversationSessionResponse;
}

export async function resetOrEndConversation(
  slug: string,
  sessionToken: string,
  end: boolean = false
): Promise<ConversationSessionResponse> {
  const resp = await fetch(
    `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(slug)}/conversations/session?end=${end ? 'true' : 'false'}`,
    {
      method: 'DELETE',
      headers: { 'X-Palate-Session-Token': sessionToken },
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
    }
  );
  if (!resp.ok) throw await parseErrorResponse(resp);
  return (await resp.json()) as ConversationSessionResponse;
}

/**
 * Guest Whisper transcription. Auth is the Ask Palate conversation session
 * (same header as conversation turns); the backend also accepts the table
 * order session. Audio is transcribed in memory server-side, never stored.
 */
export async function transcribeGuestAudio(
  slug: string,
  sessionToken: string,
  audio: Blob,
  options: { tableNumber?: string | null; language?: string; signal?: AbortSignal } = {}
): Promise<TranscriptionResponse> {
  const ext = audio.type.includes('mp4') || audio.type.includes('m4a')
    ? 'm4a'
    : audio.type.includes('ogg')
      ? 'ogg'
      : audio.type.includes('wav')
        ? 'wav'
        : 'webm';
  const form = new FormData();
  form.append('file', audio, `voice.${ext}`);
  if (options.tableNumber) form.append('table_number', options.tableNumber);
  if (options.language) form.append('language', options.language);
  const resp = await fetch(
    `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(slug)}/audio/transcribe`,
    {
      method: 'POST',
      headers: { 'X-Palate-Session-Token': sessionToken },
      body: form,
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
      signal: options.signal,
    }
  );
  if (!resp.ok) throw await parseErrorResponse(resp);
  return (await resp.json()) as TranscriptionResponse;
}

export async function streamConversationMessage(
  slug: string,
  sessionToken: string,
  options: {
    message: string;
    clientRequestId: string;
    signal?: AbortSignal;
    onStage?: (stage: string) => void;
  }
): Promise<ConversationalTurnResponse> {
  const resp = await fetch(
    `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(slug)}/conversations/messages/stream`,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Palate-Session-Token': sessionToken,
      },
      body: JSON.stringify({
        message: options.message,
        client_request_id: options.clientRequestId,
      }),
      cache: 'no-store',
      referrerPolicy: 'no-referrer',
      signal: options.signal,
    }
  );

  if (!resp.ok) {
    throw await parseErrorResponse(resp);
  }

  if (!resp.body) {
    // Fallback to non-streaming JSON endpoint if ReadableStream is unavailable
    const jsonResp = await fetch(
      `${API_BASE_URL}/api/v1/public/restaurants/${encodeURIComponent(slug)}/conversations/messages`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-Palate-Session-Token': sessionToken,
        },
        body: JSON.stringify({
          message: options.message,
          client_request_id: options.clientRequestId,
        }),
        cache: 'no-store',
        referrerPolicy: 'no-referrer',
        signal: options.signal,
      }
    );
    if (!jsonResp.ok) throw await parseErrorResponse(jsonResp);
    return (await jsonResp.json()) as ConversationalTurnResponse;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  const currentEvent = 'message';
  let validatedTurn: ConversationalTurnResponse | null = null;

  const processBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = currentEvent;
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const payloadStr = dataLines.join('\n');
    try {
      const parsed = JSON.parse(payloadStr) as Record<string, unknown>;
      if (eventName === 'status' && typeof parsed.stage === 'string') {
        options.onStage?.(parsed.stage);
      } else if (eventName === 'validated_response') {
        validatedTurn = parsed as unknown as ConversationalTurnResponse;
      }
    } catch {
      // Ignore malformed keepalive chunks
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? '';
    for (const part of parts) {
      if (part.trim()) processBlock(part);
    }
  }
  if (buffer.trim()) {
    processBlock(buffer);
  }

  if (!validatedTurn) {
    throw new ConversationApiError(502, 'Response stream ended before a validated answer arrived.');
  }
  return validatedTurn;
}
