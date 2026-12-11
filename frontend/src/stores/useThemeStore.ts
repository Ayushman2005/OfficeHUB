import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export type ThemeMode = 'light' | 'dark' | 'system';

interface ThemeState {
  mode: ThemeMode;
  resolved: 'light' | 'dark';
  setMode: (mode: ThemeMode) => void;
  applyTheme: () => void;
}

function resolveTheme(mode: ThemeMode): 'light' | 'dark' {
  if (mode === 'light' || mode === 'dark') return mode;
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set, get) => ({
      mode: 'system',
      resolved: 'light',
      setMode: (mode) => {
        const resolved = resolveTheme(mode);
        document.documentElement.classList.toggle('dark', resolved === 'dark');
        set({ mode, resolved });
      },
      applyTheme: () => {
        const resolved = resolveTheme(get().mode);
        document.documentElement.classList.toggle('dark', resolved === 'dark');
        set({ resolved });
      },
    }),
    { name: 'officehub-theme' },
  ),
);
