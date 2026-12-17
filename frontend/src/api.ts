export const prefix = '/api/v1';

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(prefix + path, {
    ...options,
    credentials: 'same-origin',
    headers: {
      Accept: 'application/json',
      ...(options.body && typeof options.body === 'string' ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers,
    },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    const detail = data.error?.message ?? data.detail ?? data.message;
    throw new ApiError(response.status, typeof detail === 'string' ? detail : `Request failed (${response.status}). Check your inputs and try again.`);
  }
  return response.status === 204 ? undefined as T : response.json();
}

export function post<T>(path: string, data?: object | FormData): Promise<T> {
  return api<T>(path, { method: 'POST', body: data instanceof FormData ? data : data && JSON.stringify(data) });
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : 'The request could not be completed.';
}

export type EntityId = number;
export type MinorUnits = number | string;
export const merchantPath = (id: EntityId) => `/merchants/${id}`;
export const runPath = (id: EntityId) => `/runs/${id}`;
export const payoutPath = (id: EntityId, payout: string) => `${runPath(id)}/payouts/${encodeURIComponent(payout)}`;
export const exportPath = (id: EntityId) => `${prefix}/evidence/${id}/export`;

const grouping = new Intl.NumberFormat('en-IN');
const timestamp = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
});

export function amount(value: bigint | number | string | null | undefined, symbol = '₹'): string {
  if (value == null) return '—';
  const minor = BigInt(value);
  const absolute = minor < 0n ? -minor : minor;
  const decimals = absolute % 100n;
  return `${minor < 0n ? '−' : ''}${symbol}${grouping.format(absolute / 100n)}${decimals ? `.${decimals.toString().padStart(2, '0')}` : ''}`;
}

export function date(value: string | null | undefined) {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? value : timestamp.format(parsed);
}

export function label(value: string) {
  const text = value.toLowerCase().replaceAll('_', ' ');
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export interface User { id: EntityId; email: string }
export interface Merchant { id: EntityId; ref: string; name: string; source_label: string }
export interface Snapshot { id: EntityId; label: string; incomplete: boolean; source_label: string; created_at: string; run_id: EntityId | null }
export interface Overview { payout_count: number; matched_count: number; case_count: number; difference_minor: MinorUnits; expected_minor: MinorUnits; bank_minor: MinorUnits }
export interface Payout { payout_id: string; expected_minor: MinorUnits; bank_minor: MinorUnits | null; difference_minor: MinorUnits | null; status: string; rationale: string; currency: string; event_at: string | null }
export interface EvidenceRow { id: EntityId; business_id: string; amount_minor: MinorUnits; currency: string; occurred_at: string; filename: string; row_number: number; line_start: number; line_end: number; sha256: string; event_type: string | null; raw: Record<string, string | null> }
export interface PayoutDetail extends Payout { snapshot_id: EntityId; source_label: string; rule_version: string; evidence_bundle_id: EntityId; events: EvidenceRow[]; bank: EvidenceRow[]; case_id: EntityId | null; groups: {event_type: string; amount_minor: MinorUnits}[]; }
export interface CaseNote { id: EntityId; body: string; created_at: string; author?: string; kind?: string }
export interface Case { id: EntityId; kind: string; subject_ref: string; status: string; summary: string; notes?: CaseNote[] }
export interface Import { id: EntityId; filename: string; source: string; status: string; total_rows: number; invalid_rows: number; duplicate_rows: number; conflict_rows: number; job_id: EntityId; created_at: string; file_error: string | null }
export interface ImportRow { row_number: number; line_start: number; line_end: number; outcome: string; error: string | null; raw: Record<string, string | null>; record_id: EntityId | null }
export interface Job { id: EntityId; state: string; error_message: string | null; result: unknown; processed: number; total: number | null }
export interface Document { id: EntityId; title: string; version: number; source_type: string; original_name: string; sha256: string; effective_from: string | null; status: string; error: string | null; embedding_status: string; created_at: string }
export interface Citation { chunk_id: EntityId; document_version_id: EntityId; title: string; locator: string; excerpt: string; source_type: string; url: string; score: number }
export interface Passage { id: EntityId; title: string; version: number; source_type: string; locator: string; text: string; sha256: string }
export interface Answer { answer: string; verified_facts: Record<string, unknown>; unresolved_items: string[]; citations: Citation[]; applied_filters: Record<string, unknown>; evidence_bundle_id: EntityId | null; model: string | null; mode: string; ai_available: boolean }
export interface Message { id: EntityId; question: string; response: Answer; created_at: string }
export interface Conversation { id: EntityId; snapshot_id: EntityId; payout_id: string | null; ai_available: boolean }
