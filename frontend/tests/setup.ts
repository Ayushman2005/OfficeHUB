import '@testing-library/jest-dom/vitest';
import type { AxiosResponse, InternalAxiosRequestConfig } from 'axios';
import { api } from '@/services/api';

api.defaults.adapter = async (config: InternalAxiosRequestConfig): Promise<AxiosResponse> => {
  const url = config.url || '';
  if (url.includes('/system/tools')) {
    return { data: { tools: [] }, status: 200, statusText: 'OK', headers: {}, config };
  }
  if (url.includes('/system/capabilities')) {
    return {
      data: {
        google_oauth_enabled: false,
        firebase_auth_enabled: false,
        firebase_web_config: null,
        ai_enabled: false,
        ai_providers: [],
        ocr_engine: 'rapidocr',
        ffmpeg_source: 'imageio-ffmpeg',
        office_pdf_engine: 'reportlab',
        retention_minutes: 60,
        max_upload_size_mb: 100,
      },
      status: 200,
      statusText: 'OK',
      headers: {},
      config,
    };
  }
  return { data: {}, status: 200, statusText: 'OK', headers: {}, config };
};

const storageMap = new Map<string, string>();
const memoryStorage: Storage = {
  get length() {
    return storageMap.size;
  },
  clear: () => storageMap.clear(),
  getItem: (key) => storageMap.get(key) ?? null,
  key: (idx) => Array.from(storageMap.keys())[idx] ?? null,
  removeItem: (key) => {
    storageMap.delete(key);
  },
  setItem: (key, val) => {
    storageMap.set(key, String(val));
  },
};

Object.defineProperty(globalThis, 'localStorage', { value: memoryStorage, writable: true });
Object.defineProperty(window, 'localStorage', { value: memoryStorage, writable: true });

Object.defineProperty(window, 'matchMedia', {
  writable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  }),
});

class MockResizeObserver {
  observe() {}
  unobserve() {}
  disconnect() {}
}

globalThis.ResizeObserver = MockResizeObserver as unknown as typeof ResizeObserver;
