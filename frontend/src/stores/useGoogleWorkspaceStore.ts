import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import { api, extractApiError, setGoogleTokenProvider } from '@/services/api';
import { connectGoogleWorkspace, connectGoogleWorkspaceWithClientId } from '@/services/firebase';
import type { FirebaseWebConfig } from '@/types';

interface GoogleWorkspaceState {
  accessToken: string | null;
  email: string;
  displayName: string;
  expiresAt: number;
  connecting: boolean;
  isConnected: () => boolean;
  getValidToken: () => string | null;
  connect: () => Promise<string>;
  ensureConnected: () => Promise<string>;
  disconnect: () => void;
}

export const useGoogleWorkspaceStore = create<GoogleWorkspaceState>()(
  persist(
    (set, get) => ({
      accessToken: null,
      email: '',
      displayName: '',
      expiresAt: 0,
      connecting: false,

      isConnected: () => {
        const { accessToken, expiresAt } = get();
        return Boolean(accessToken && expiresAt > Date.now() + 15_000);
      },

      getValidToken: () => {
        const { accessToken, expiresAt } = get();
        if (!accessToken || expiresAt <= Date.now() + 15_000) {
          return null;
        }
        return accessToken;
      },

      connect: async () => {
        set({ connecting: true });
        try {
          let clientId = (import.meta.env.VITE_GOOGLE_CLIENT_ID as string | undefined)?.trim() || '';
          let scopes: string[] | undefined;
          if (!clientId) {
            try {
              const gCfg = await api.get<{ client_id: string; scopes: string[] }>('/google/config');
              clientId = (gCfg.data.client_id || '').trim();
              scopes = gCfg.data.scopes;
            } catch {
              // fallback to Firebase OAuth if backend google/config unavailable
            }
          }

          let grant;
          if (clientId) {
            grant = await connectGoogleWorkspaceWithClientId(clientId, scopes);
          } else {
            let serverCfg: FirebaseWebConfig | null = null;
            try {
              const cfgRes = await api.get<{ enabled: boolean; config: FirebaseWebConfig | null }>('/auth/firebase/config');
              serverCfg = cfgRes.data.config;
            } catch {
              // fallback to frontend env Firebase config
            }
            grant = await connectGoogleWorkspace(serverCfg);
          }

          set({
            accessToken: grant.accessToken,
            email: grant.email,
            displayName: grant.displayName,
            expiresAt: grant.expiresAt,
            connecting: false,
          });
          return grant.accessToken;
        } catch (err) {
          set({ connecting: false });
          throw new Error(extractApiError(err));
        }
      },

      ensureConnected: async () => {
        const existing = get().getValidToken();
        if (existing) return existing;
        return await get().connect();
      },

      disconnect: () => {
        set({ accessToken: null, email: '', displayName: '', expiresAt: 0, connecting: false });
      },
    }),
    {
      name: 'officehub-google-workspace',
      storage: createJSONStorage(() => sessionStorage),
      partialize: (state) => ({
        accessToken: state.accessToken,
        email: state.email,
        displayName: state.displayName,
        expiresAt: state.expiresAt,
      }),
    },
  ),
);

setGoogleTokenProvider(
  () => useGoogleWorkspaceStore.getState().getValidToken(),
  () => useGoogleWorkspaceStore.getState().disconnect(),
);
