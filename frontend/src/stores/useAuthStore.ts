import { create } from 'zustand';
import { api, extractApiError, setAccessToken } from '@/services/api';
import { signInWithFirebaseGoogle, signOutFirebaseIfInitialized } from '@/services/firebase';
import type { FirebaseWebConfig, User } from '@/types';

interface AuthState {
  user: User | null;
  authenticated: boolean;
  guestSessionId: string | null;
  loading: boolean;
  initialized: boolean;
  initialize: () => Promise<void>;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string, fullName: string) => Promise<string | null>;
  loginWithFirebaseGoogle: (
    mode: 'login' | 'register',
    serverConfig?: FirebaseWebConfig | null,
  ) => Promise<{ isNewUser: boolean }>;
  logout: () => Promise<void>;
  setUser: (user: User | null) => void;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: null,
  authenticated: false,
  guestSessionId: null,
  loading: false,
  initialized: false,

  initialize: async () => {
    set({ loading: true });
    try {
      const res = await api.get('/auth/me');
      if (res.data.authenticated && res.data.user) {
        set({
          user: res.data.user,
          authenticated: true,
          guestSessionId: null,
          initialized: true,
          loading: false,
        });
      } else {
        let guestId = res.data.guest_session_id as string | null;
        if (!guestId) {
          const g = await api.post('/auth/guest');
          guestId = g.data.guest_session_id;
        }
        set({
          user: null,
          authenticated: false,
          guestSessionId: guestId,
          initialized: true,
          loading: false,
        });
      }
    } catch {
      set({ initialized: true, loading: false });
    }
  },

  login: async (email, password) => {
    set({ loading: true });
    try {
      const res = await api.post('/auth/login', { email, password });
      setAccessToken(res.data.access_token);
      set({ user: res.data.user, authenticated: true, loading: false });
    } catch (err) {
      set({ loading: false });
      throw new Error(extractApiError(err));
    }
  },

  register: async (email, password, fullName) => {
    set({ loading: true });
    try {
      const res = await api.post('/auth/register', { email, password, full_name: fullName });
      setAccessToken(res.data.access_token);
      set({ user: res.data.user, authenticated: true, loading: false });
      return (res.data.verification_token_preview as string | null) ?? null;
    } catch (err) {
      set({ loading: false });
      throw new Error(extractApiError(err));
    }
  },

  loginWithFirebaseGoogle: async (mode, serverConfig) => {
    set({ loading: true });
    try {
      const idToken = await signInWithFirebaseGoogle(serverConfig);
      const res = await api.post('/auth/firebase/google', { id_token: idToken, mode });
      setAccessToken(res.data.access_token);
      set({ user: res.data.user, authenticated: true, loading: false });
      return { isNewUser: Boolean(res.data.is_new_user) };
    } catch (err) {
      set({ loading: false });
      throw new Error(extractApiError(err));
    }
  },

  logout: async () => {
    try {
      await api.post('/auth/logout');
      await signOutFirebaseIfInitialized();
    } finally {
      setAccessToken(null);
      set({ user: null, authenticated: false });
    }
  },

  setUser: (user) => set({ user, authenticated: Boolean(user) }),
}));
