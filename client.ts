import { getAiSettings } from '../lib/aiSettings';

export interface ApiErrorPayload {
  code: string;
  message: string;
  details?: unknown;
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message || `Request failed (${status})`);
    this.status = status;
    this.code = payload.code || `http_${status}`;
    this.details = payload.details;
  }
}

let csrfToken: string | null = null;

export const API_BASE = ((import.meta as unknown as { env?: Record<string, string> }).env?.VITE_API_BASE_URL || '').replace(/\/$/, '');

export function apiUrl(path: string): string {
  if (!API_BASE) return path;
  return path.startsWith('/') ? `${API_BASE}${path}` : `${API_BASE}/${path}`;
}

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function getCsrfToken(): string | null {
  return csrfToken;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase();
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has('Content-Type') && method !== 'GET') {
    headers.set('Content-Type', 'application/json');
  }
  if (method !== 'GET' && method !== 'HEAD' && csrfToken) {
    headers.set('X-CSRF-Token', csrfToken);
  }
  const ai = getAiSettings();
  if (ai.model) {
    headers.set('X-Gemini-Model', ai.model);
  }
  if (ai.apiKey) {
    headers.set('X-Gemini-API-Key', ai.apiKey);
  }

  const res = await fetch(apiUrl(path), {
    ...init,
    method,
    headers,
    credentials: 'include',
  });

  if (!res.ok) {
    let payload: ApiErrorPayload = { code: `http_${res.status}`, message: res.statusText };
    try {
      const json = await res.json();
      if (json?.error) {
        payload = json.error;
      }
    } catch {
      // ignore non-json
    }
    throw new ApiClientError(res.status, payload);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export interface User {
  id: number;
  email: string;
  name: string;
  role: 'admin' | 'instructor' | 'student';
  created_at?: string | null;
}

export interface AuthResponse {
  user: User;
  csrf_token: string | null;
}
