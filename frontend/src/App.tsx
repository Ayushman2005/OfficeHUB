import { useEffect, lazy, Suspense } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'sonner';
import { ErrorBoundary } from '@/components/ErrorBoundary';
import { AppShell } from '@/layouts/AppShell';
import { setOnAuthFailure } from '@/services/api';
import { setOnLogout, useAuthStore } from '@/stores/useAuthStore';
import { useThemeStore } from '@/stores/useThemeStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import { Skeleton } from '@/components/ui/Primitives';

const DashboardPage = lazy(() => import('@/pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const CategoryHubPage = lazy(() => import('@/pages/CategoryHubPage').then((m) => ({ default: m.CategoryHubPage })));
const ToolRouterPage = lazy(() => import('@/pages/ToolRouterPage').then((m) => ({ default: m.ToolRouterPage })));
const AuthPage = lazy(() => import('@/pages/AuthPage').then((m) => ({ default: m.AuthPage })));
const SettingsPage = lazy(() => import('@/pages/SettingsPage').then((m) => ({ default: m.SettingsPage })));
const RecentFilesPage = lazy(() =>
  import('@/pages/RecentAndFavoritesPages').then((m) => ({ default: m.RecentFilesPage })),
);
const FavoritesPage = lazy(() =>
  import('@/pages/RecentAndFavoritesPages').then((m) => ({ default: m.FavoritesPage })),
);
const SharePage = lazy(() => import('@/pages/SharePage').then((m) => ({ default: m.SharePage })));
const WorkspacePage = lazy(() =>
  import('@/features/productivity/WorkspacePage').then((m) => ({ default: m.WorkspacePage })),
);
const AdminPage = lazy(() => import('@/pages/AdminPage').then((m) => ({ default: m.AdminPage })));

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false },
  },
});

function BootstrapWrapper({ children }: { children: React.ReactNode }) {
  const initializeAuth = useAuthStore((s) => s.initialize);
  const clearAuthState = useAuthStore((s) => s.clearAuthState);
  const authenticated = useAuthStore((s) => s.authenticated);
  const applyTheme = useThemeStore((s) => s.applyTheme);
  const syncFavorites = useWorkspaceStore((s) => s.syncFavoritesFromServer);

  useEffect(() => {
    setOnAuthFailure(() => {
      clearAuthState();
      queryClient.clear();
    });
    setOnLogout(() => {
      queryClient.clear();
    });
    return () => {
      setOnAuthFailure(null);
      setOnLogout(null);
    };
  }, [clearAuthState]);

  useEffect(() => {
    applyTheme();
    initializeAuth();
  }, [applyTheme, initializeAuth]);

  useEffect(() => {
    syncFavorites(authenticated);
  }, [authenticated, syncFavorites]);

  return <>{children}</>;
}

function RoutedErrorShell() {
  const location = useLocation();
  return (
    <ErrorBoundary resetKey={location.pathname}>
      <AppShell>
        <ErrorBoundary resetKey={`${location.pathname}${location.search}`}>
          <Suspense
            fallback={
              <div className="mx-auto max-w-5xl space-y-4">
                <Skeleton className="h-12 w-72" />
                <Skeleton className="h-64" />
              </div>
            }
          >
            <Routes>
              <Route path="/" element={<Navigate to="/dashboard" replace />} />
              <Route path="/dashboard" element={<DashboardPage />} />
              <Route path="/tools" element={<CategoryHubPage />} />
              <Route path="/category/:category" element={<CategoryHubPage />} />
              <Route path="/tools/:slug" element={<ToolRouterPage />} />
              <Route path="/auth" element={<AuthPage />} />
              <Route path="/verify-email" element={<AuthPage />} />
              <Route path="/reset-password" element={<AuthPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="/recent-files" element={<RecentFilesPage />} />
              <Route path="/favorites" element={<FavoritesPage />} />
              <Route path="/share/:token" element={<SharePage />} />
              <Route path="/workspace" element={<WorkspacePage />} />
              <Route path="/workflows" element={<WorkspacePage initialTab="workflows" />} />
              <Route path="/admin" element={<AdminPage />} />
              <Route path="*" element={<Navigate to="/dashboard" replace />} />
            </Routes>
          </Suspense>
        </ErrorBoundary>
      </AppShell>
    </ErrorBoundary>
  );
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <BootstrapWrapper>
          <Toaster richColors position="top-right" />
          <RoutedErrorShell />
        </BootstrapWrapper>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
