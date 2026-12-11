import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { api } from '@/services/api';

export interface NotificationItem {
  id: string;
  title: string;
  message: string;
  timestamp: string;
  read: boolean;
}

interface WorkspaceState {
  favorites: string[];
  recentTools: string[];
  sidebarCollapsed: boolean;
  notifications: NotificationItem[];
  commandPaletteOpen: boolean;
  setCommandPaletteOpen: (open: boolean) => void;
  toggleSidebar: () => void;
  syncFavoritesFromServer: (authenticated: boolean) => Promise<void>;
  toggleFavorite: (slug: string, authenticated: boolean) => Promise<void>;
  recordToolVisit: (slug: string) => void;
  pushNotification: (title: string, message: string) => void;
  markAllNotificationsRead: () => void;
}

export const useWorkspaceStore = create<WorkspaceState>()(
  persist(
    (set, get) => ({
      favorites: ['pdf-merge', 'pdf-compress', 'image-compress', 'spreadsheet-studio'],
      recentTools: [],
      sidebarCollapsed: false,
      notifications: [
        {
          id: 'welcome-1',
          title: 'Workspace Ready',
          message: 'Temporary uploaded files auto-expire after 60 minutes for privacy.',
          timestamp: new Date().toISOString(),
          read: false,
        },
      ],
      commandPaletteOpen: false,

      setCommandPaletteOpen: (open) => set({ commandPaletteOpen: open }),
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),

      syncFavoritesFromServer: async (authenticated) => {
        if (!authenticated) return;
        try {
          const res = await api.get<string[]>('/users/favorites');
          set({ favorites: res.data });
        } catch {
          // keep local fallback
        }
      },

      toggleFavorite: async (slug, authenticated) => {
        const current = get().favorites;
        const exists = current.includes(slug);
        const optimistic = exists ? current.filter((s) => s !== slug) : [slug, ...current];
        set({ favorites: optimistic });
        if (authenticated) {
          try {
            await api.post('/users/favorites/toggle', { tool_slug: slug });
          } catch {
            set({ favorites: current });
          }
        }
      },

      recordToolVisit: (slug) => {
        const next = [slug, ...get().recentTools.filter((s) => s !== slug)].slice(0, 12);
        set({ recentTools: next });
      },

      pushNotification: (title, message) => {
        const item: NotificationItem = {
          id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
          title,
          message,
          timestamp: new Date().toISOString(),
          read: false,
        };
        set({ notifications: [item, ...get().notifications].slice(0, 20) });
      },

      markAllNotificationsRead: () =>
        set({ notifications: get().notifications.map((n) => ({ ...n, read: true })) }),
    }),
    {
      name: 'officehub-workspace',
      partialize: (s) => ({
        favorites: s.favorites,
        recentTools: s.recentTools,
        sidebarCollapsed: s.sidebarCollapsed,
      }),
    },
  ),
);
