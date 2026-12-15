import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { useLoadingStore } from '@/stores/useLoadingStore';

export function normalizeApiBaseUrl(raw?: string): string {
  const trimmed = (raw || '').trim().replace(/\/+$/, '');
  if (!trimmed) return '/api/v1';
  if (/^https?:\/\//i.test(trimmed)) {
    return /\/api\/v1$/i.test(trimmed) ? trimmed : `${trimmed}/api/v1`;
  }
  return trimmed;
}

export const API_BASE_URL = normalizeApiBaseUrl(import.meta.env.VITE_API_BASE_URL);

function deriveWsBaseUrl(): string {
  if (import.meta.env.VITE_WS_BASE_URL) return import.meta.env.VITE_WS_BASE_URL;
  if (API_BASE_URL.startsWith('http://') || API_BASE_URL.startsWith('https://')) {
    return API_BASE_URL.replace(/^http/i, 'ws');
  }
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws';
  const normalized = API_BASE_URL.startsWith('/') ? API_BASE_URL : `/${API_BASE_URL}`;
  return `${proto}://${window.location.host}${normalized}`;
}

export const WS_BASE_URL = deriveWsBaseUrl();

let accessTokenMemory: string | null = null;
let authFailureHandler: (() => void) | null = null;
let googleTokenGetter: (() => string | null) | null = null;
let googleAuthExpiredHandler: (() => void) | null = null;

export function setOnAuthFailure(handler: (() => void) | null): void {
  authFailureHandler = handler;
}

export function setGoogleTokenProvider(
  getter: (() => string | null) | null,
  onExpired?: (() => void) | null,
): void {
  googleTokenGetter = getter;
  googleAuthExpiredHandler = onExpired ?? null;
}

export function setAccessToken(token: string | null): void {
  accessTokenMemory = token;
}

export function getAccessToken(): string | null {
  return accessTokenMemory;
}

export const api = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  timeout: 120000,
});

interface TrackedRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
  _loadingTracked?: boolean;
}

api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    const trackedConfig = config as TrackedRequestConfig;
    if (!trackedConfig._loadingTracked) {
      trackedConfig._loadingTracked = true;
      useLoadingStore.getState().beginApiRequest();
    }
    if (accessTokenMemory) {
      config.headers.Authorization = `Bearer ${accessTokenMemory}`;
    }
    if (config.url?.startsWith('/google') && googleTokenGetter) {
      const gTok = googleTokenGetter();
      if (gTok && !config.headers['X-Google-Access-Token']) {
        config.headers['X-Google-Access-Token'] = gTok;
      }
    }
    return config;
  },
  (error) => Promise.reject(error),
);

function finalizeTrackedRequest(config: TrackedRequestConfig | undefined): void {
  if (config?._loadingTracked) {
    config._loadingTracked = false;
    useLoadingStore.getState().endApiRequest();
  }
}

let refreshPromise: Promise<string | null> | null = null;

api.interceptors.response.use(
  (response) => {
    finalizeTrackedRequest(response.config as TrackedRequestConfig | undefined);
    return response;
  },
  async (error: AxiosError) => {
    const original = error.config as TrackedRequestConfig | undefined;
    finalizeTrackedRequest(original);
    if (
      error.response?.status === 401 &&
      original?.url?.startsWith('/google')
    ) {
      googleAuthExpiredHandler?.();
      return Promise.reject(error);
    }
    if (
      error.response?.status === 401 &&
      original &&
      !original._retry &&
      !original.url?.includes('/auth/login') &&
      !original.url?.includes('/auth/refresh') &&
      !original.url?.includes('/auth/register') &&
      !original.url?.includes('/auth/guest') &&
      !original.url?.includes('/files/share/')
    ) {
      original._retry = true;
      if (!refreshPromise) {
        refreshPromise = axios
          .post(`${API_BASE_URL}/auth/refresh`, {}, { withCredentials: true })
          .then((res) => {
            const nextToken = res.data?.access_token as string | undefined;
            if (nextToken) {
              setAccessToken(nextToken);
              return nextToken;
            }
            return null;
          })
          .catch(() => {
            setAccessToken(null);
            authFailureHandler?.();
            return null;
          })
          .finally(() => {
            refreshPromise = null;
          });
      }
      const newToken = await refreshPromise;
      if (newToken) {
        original.headers.Authorization = `Bearer ${newToken}`;
        return api(original);
      }
    }
    return Promise.reject(error);
  },
);

export function extractApiError(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const body = err.response?.data as { error?: { message?: string }; detail?: string } | undefined;
    return body?.error?.message || body?.detail || err.message || 'Request failed';
  }
  if (err instanceof Error) return err.message;
  return 'An unexpected error occurred';
}
