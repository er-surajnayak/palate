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
export type PublicMenuResponse = ApiSchemas['PublicMenuResponse'];
export type UserProfileResponse = ApiSchemas['UserProfileResponse'];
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
  options: RequestInit & { skipAuth?: boolean; isFormData?: boolean } = {}
): Promise<T> {
  const { skipAuth = false, isFormData = false, headers: customHeaders, ...rest } = options;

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

  const text = await resp.text();
  const data = text ? JSON.parse(text) : null;

  if (!resp.ok) {
    const detail = data?.detail ?? data?.error ?? resp.statusText;
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail);
    throw new ApiError(resp.status, msg, detail, data?.request_id);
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
