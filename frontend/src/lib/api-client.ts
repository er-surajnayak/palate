import type { components } from './api-types';

export type ApiSchemas = components['schemas'];
export type RestaurantResponse = ApiSchemas['RestaurantResponse'];
export type MenuResponse = ApiSchemas['MenuResponse'];
export type RevisionSummaryResponse = ApiSchemas['RevisionSummaryResponse'];
export type RevisionDetailResponse = ApiSchemas['RevisionDetailResponse'];
export type RestaurantMenu = ApiSchemas['RestaurantMenu'];
export type MenuCategory = ApiSchemas['MenuCategory'];
export type MenuItem = ApiSchemas['MenuItem-Output'];
export type IngestionJobResponse = ApiSchemas['IngestionJobResponse'];
export type ChangeSetRecordResponse = ApiSchemas['ChangeSetRecordResponse'];
export type MenuChangeSet = ApiSchemas['MenuChangeSet'];
export type MenuChangeItem = ApiSchemas['MenuChangeItem'];
export type ChangeApplicationResult = ApiSchemas['ChangeApplicationResult'];
export type AuditLogResponse = ApiSchemas['AuditLogResponse'];
export type MembershipResponse = ApiSchemas['MembershipResponse'];
export type KitchenManagerResponse = ApiSchemas['KitchenManagerResponse'];
export type PublicMenuResponse = ApiSchemas['PublicMenuResponse'];
export type UserProfileResponse = ApiSchemas['UserProfileResponse'] & {
  account_role?: string;
};

export interface ChefRestaurantSummary {
  id: string;
  name: string;
  slug: string;
}

export interface ChefOrderItemResponse {
  id: string;
  item_id: string;
  item_name: string;
  quantity: number;
  variant_label?: string | null;
  addon_labels: string[];
  combo_labels: string[];
  specifications?: string | null;
  status: 'pending' | 'preparing' | 'completed' | 'rejected' | string;
  created_at: string;
  updated_at: string;
  preparing_at?: string | null;
  completed_at?: string | null;
  rejected_at?: string | null;
  rejection_reason?: string | null;
}

export interface ChefOrderResponse {
  id: string;
  restaurant_id: string;
  order_number: string;
  table_number: string;
  status: 'placed' | 'preparing' | 'kitchen_completed' | 'rejected' | 'closed' | string;
  is_active: boolean;
  customer_notes?: string | null;
  rejection_reason?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  preparing_at?: string | null;
  completed_at?: string | null;
  rejected_at?: string | null;
  closed_at?: string | null;
  closed_by?: string | null;
  items: ChefOrderItemResponse[];
}

export interface OwnerOrderItemResponse extends ChefOrderItemResponse {
  unit_price_minor: number;
  line_total_minor: number;
}

export interface OwnerOrderResponse extends ChefOrderResponse {
  currency: string;
  total_minor: number;
  items: OwnerOrderItemResponse[];
}

export interface PublicOrderItemPayload {
  item_id: string;
  quantity: number;
  variant_id?: string | null;
  addon_ids?: string[];
  combo_selections?: Record<string, string[]>;
  specifications?: string | null;
}

export interface PublicOrderCreatePayload {
  table_number: string;
  menu_id?: string | null;
  table_code?: string | null;
  customer_notes?: string | null;
  client_request_id?: string | null;
  items: PublicOrderItemPayload[];
}
export type TableResponse = ApiSchemas['TableResponse'];
export type PublicTableResolutionResponse = ApiSchemas['PublicTableResolutionResponse'];
export type RestaurantAnalyticsSummaryResponse = ApiSchemas['RestaurantAnalyticsSummaryResponse'];
export type TableAnalyticsSummary = ApiSchemas['TableAnalyticsSummary'];
export type DailyAnalyticsPoint = ApiSchemas['DailyAnalyticsPoint'];
export type StudioSessionResponse = ApiSchemas['StudioSessionResponse'];
export type StudioProposal = ApiSchemas['StudioProposal'];
export type StudioApplyResponse = ApiSchemas['StudioApplyResponse'];
export type StudioIngestResponse = ApiSchemas['StudioIngestResponse'];
export type TranscriptionResponse = ApiSchemas['TranscriptionResponse'];

export const API_BASE_URL = process.env.NEXT_PUBLIC_PALATE_STAGING === "true" ? "" :
  process.env.NEXT_PUBLIC_API_BASE_URL ||
  (typeof window !== 'undefined'
    ? `${window.location.protocol}//${window.location.hostname}:8000`
    : 'http://127.0.0.1:8000');

export class ApiError extends Error {
  status: number;
  detail: unknown;
  requestId?: string | null;

  constructor(status: number, message: string, detail?: unknown, requestId?: string | null) {
    super(message);
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
  }
}

type TokenGetter = () => string | null;
type UnauthorizedHandler = () => Promise<string | null>;

let _getToken: TokenGetter = () => null;
let _onUnauthorized: UnauthorizedHandler = async () => null;

export function configureApiAuth(
  getToken: TokenGetter,
  onUnauthorized: UnauthorizedHandler
): void {
  _getToken = getToken;
  _onUnauthorized = onUnauthorized;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit & {
    skipAuth?: boolean;
    isFormData?: boolean;
    onResponse?: (resp: Response) => void;
  } = {}
): Promise<T> {
  const {
    skipAuth = false,
    isFormData = false,
    onResponse,
    headers: customHeaders,
    ...rest
  } = options;

  const buildHeaders = (token: string | null): HeadersInit => {
    const h: Record<string, string> = {};
    if (!isFormData) {
      h['Content-Type'] = 'application/json';
    }
    if (!skipAuth && token) {
      h['Authorization'] = `Bearer ${token}`;
    }
    return { ...h, ...(customHeaders as Record<string, string> | undefined) };
  };

  const url = `${API_BASE_URL}${path}`;
  let resp = await fetch(url, { ...rest, headers: buildHeaders(_getToken()) });

  if (resp.status === 401 && !skipAuth) {
    const refreshedToken = await _onUnauthorized();
    if (refreshedToken) {
      resp = await fetch(url, { ...rest, headers: buildHeaders(refreshedToken) });
    }
  }

  if (onResponse) {
    onResponse(resp);
  }

  const text = await resp.text();
  let data: Record<string, unknown> | null = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!resp.ok) {
    const detail = data?.detail ?? data?.error ?? (text || resp.statusText);
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail);
    throw new ApiError(resp.status, msg, detail, (data?.request_id as string | null | undefined) ?? undefined);
  }

  return data as T;
}

export async function apiFetchBlob(
  path: string,
  options: RequestInit & { skipAuth?: boolean } = {}
): Promise<Blob> {
  const { skipAuth = false, headers: customHeaders, ...rest } = options;

  const buildHeaders = (token: string | null): HeadersInit => {
    const h: Record<string, string> = {};
    if (rest.body && typeof rest.body === 'string') {
      h['Content-Type'] = 'application/json';
    }
    if (!skipAuth && token) {
      h['Authorization'] = `Bearer ${token}`;
    }
    return { ...h, ...(customHeaders as Record<string, string> | undefined) };
  };

  const url = `${API_BASE_URL}${path}`;
  let resp = await fetch(url, { ...rest, headers: buildHeaders(_getToken()) });

  if (resp.status === 401 && !skipAuth) {
    const refreshedToken = await _onUnauthorized();
    if (refreshedToken) {
      resp = await fetch(url, { ...rest, headers: buildHeaders(refreshedToken) });
    }
  }

  if (!resp.ok) {
    const text = await resp.text();
    let detail: unknown = resp.statusText;
    try {
      const parsed = text ? JSON.parse(text) : null;
      detail = parsed?.detail ?? parsed?.error ?? resp.statusText;
    } catch {
      detail = text || resp.statusText;
    }
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail);
    throw new ApiError(resp.status, msg, detail);
  }

  return await resp.blob();
}

export async function streamAuthenticatedEvents(
  path: string,
  onEvent: (eventName: string, data: unknown) => void,
  signal: AbortSignal
): Promise<void> {
  const token = _getToken();
  const headers: Record<string, string> = { Accept: 'text/event-stream' };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const resp = await fetch(`${API_BASE_URL}${path}`, { headers, signal });
  if (!resp.ok || !resp.body) {
    throw new ApiError(resp.status, `Stream connection failed (${resp.status})`);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split('\n\n');
    buffer = chunks.pop() ?? '';

    for (const chunk of chunks) {
      const lines = chunk.split('\n');
      let eventName = 'message';
      const dataLines: string[] = [];
      for (const line of lines) {
        if (line.startsWith(':')) continue;
        if (line.startsWith('event:')) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith('data:')) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length > 0) {
        try {
          onEvent(eventName, JSON.parse(dataLines.join('\n')));
        } catch {
          // Ignore malformed event frame
        }
      }
    }
  }
}
