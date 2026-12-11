import '@testing-library/jest-dom/vitest';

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
