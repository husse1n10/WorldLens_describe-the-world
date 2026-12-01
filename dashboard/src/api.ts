export interface Capabilities {
  webrtc: boolean;
  webrtc_turn: boolean;
  retention_minutes?: number;
  admin_assistance?: boolean;
}

export interface AuthMode { mode: 'accounts' | 'legacy' }
export interface Account { username: string; role: string }
export interface AccountLogin extends Account { access_token: string }
export interface Login extends Account { token: string; accountMode: boolean }

export interface Session {
  id: string;
  owner?: string;
  created_at: string;
  stopped_at: string | null;
  streaming: boolean;
  question_audio?: boolean;
  admin_audio?: boolean;
  processed_frames: number;
  selected_frames: number;
  message: string;
}

export interface SessionAccess {
  id: string;
  consent: string;
  streaming: boolean;
  can_manage: boolean;
}

export interface Capture {
  id: string;
  status: string;
  mode: string;
  captured_at: string;
  expires_at: string | null;
  result: {description?: string; text?: string; ocr_text?: string[]} | null;
}

export interface Question {
  id: string;
  question: string;
  answer: string;
  language?: 'en' | 'fr' | 'ar';
  analysis_id: string | null;
  created_at: string;
  expires_at: string;
}

export interface Items<T> { items: T[] }

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

export function expiresLater(value: string | null, now = Date.now()) {
  return value === null || Date.parse(value) > now;
}

export function isAccessError(error: unknown) {
  return error instanceof ApiError && [401, 403, 404].includes(error.status);
}

export function errorText(error: unknown) {
  return error instanceof ApiError ? error.message : 'Connection unavailable. Try again.';
}

export async function api<T>(
  path: string, {token, body, method, signal, timeoutMs}: {
    token?: string;
    body?: unknown;
    method?: 'POST' | 'DELETE';
    signal?: AbortSignal;
    timeoutMs?: number;
  } = {},
): Promise<T> {
  const response = await request(path, {token, body, method, signal, timeoutMs});
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

export async function image(id: string, token: string, signal: AbortSignal) {
  const response = await request(`/analyses/${encodeURIComponent(id)}/image`, {token, signal});
  const blob = await response.blob();
  if (!blob.type.startsWith('image/')) throw new ApiError(502, 'The server returned an invalid photo.');
  return blob;
}

export async function previewFrame(id: string, token: string, signal: AbortSignal) {
  const response = await request(`${sessionPath(id)}/preview-frame`, {token, signal});
  if (response.status === 204) return null;
  const frame = await response.blob();
  if (frame.type !== 'image/jpeg') throw new ApiError(502, 'The server returned an invalid preview frame.');
  return frame;
}

export async function liveQuestionAudio(id: string, token: string, signal: AbortSignal) {
  const response = await request(`${sessionPath(id)}/live-question-audio`, {token, signal, timeoutMs: null});
  if (!response.body) throw new ApiError(502, 'The phone microphone stream is unavailable.');
  return response.body;
}

async function request(path: string, {token, body, method, signal, timeoutMs = 15_000}: {
  token?: string;
  body?: unknown;
  method?: string;
  signal?: AbortSignal;
  timeoutMs?: number | null;
}) {
  const timeout = timeoutMs === null ? undefined : AbortSignal.timeout(timeoutMs);
  const response = await fetch(path, {
    method, signal: signal && timeout ? AbortSignal.any([signal, timeout]) : signal ?? timeout,
    cache: 'no-store',
    headers: {
      ...(token ? {Authorization: `Bearer ${token}`} : {}),
      ...(body === undefined ? {} : {'Content-Type': 'application/json'}),
    },
    ...(body === undefined ? {} : {body: JSON.stringify(body)}),
  });
  if (!response.ok) {
    const issue = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      typeof issue?.detail === 'string' ? issue.detail : `WorldLens returned ${response.status}.`,
    );
  }
  return response;
}

export function sessionPath(id: string) {
  return `/sessions/${encodeURIComponent(id)}`;
}

export function displayTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? 'Time unavailable' : date.toLocaleTimeString([], {
    hour: 'numeric', minute: '2-digit',
  });
}

export function displayDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? 'Date unavailable' : date.toLocaleDateString([], {
    month: 'short', day: 'numeric',
  });
}
