import { create } from 'zustand';

interface LoadingState {
  apiRequests: number;
  manualTasks: number;
  activeLabel: string | null;
  beginApiRequest: () => void;
  endApiRequest: () => void;
  startLoading: (label?: string) => void;
  stopLoading: () => void;
}

export const useLoadingStore = create<LoadingState>((set) => ({
  apiRequests: 0,
  manualTasks: 0,
  activeLabel: null,
  beginApiRequest: () =>
    set((state) => ({ apiRequests: state.apiRequests + 1 })),
  endApiRequest: () =>
    set((state) => ({ apiRequests: Math.max(0, state.apiRequests - 1) })),
  startLoading: (label) =>
    set((state) => ({
      manualTasks: state.manualTasks + 1,
      activeLabel: label ?? state.activeLabel,
    })),
  stopLoading: () =>
    set((state) => {
      const nextTasks = Math.max(0, state.manualTasks - 1);
      return {
        manualTasks: nextTasks,
        activeLabel: nextTasks === 0 ? null : state.activeLabel,
      };
    }),
}));
