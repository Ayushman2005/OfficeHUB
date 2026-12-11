import { useState, type ReactNode } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Bell,
  Bot,
  Briefcase,
  ChevronLeft,
  ChevronRight,
  Clock,
  FileText,
  Film,
  FolderArchive,
  Grid2X2,
  HardDrive,
  Image as ImageIcon,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Search,
  Settings,
  ShieldCheck,
  Star,
  Sun,
  Table2,
  User as UserIcon,
  Workflow,
  X,
} from 'lucide-react';
import { useAuthStore } from '@/stores/useAuthStore';
import { useThemeStore } from '@/stores/useThemeStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import { formatBytes } from '@/utils/format';
import { CommandPalette } from '@/components/CommandPalette';
import { OfficeHubLogo } from '@/components/OfficeHubLogo';

const NAV_ITEMS = [
  { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
  { label: 'All Tools', to: '/tools', icon: Grid2X2 },
  { label: 'PDF Tools', to: '/category/pdf', icon: FileText },
  { label: 'Image Tools', to: '/category/image', icon: ImageIcon },
  { label: 'Document Tools', to: '/category/document', icon: FileText },
  { label: 'Excel Tools', to: '/category/spreadsheet', icon: Table2 },
  { label: 'File Tools', to: '/category/files', icon: FolderArchive },
  { label: 'Audio and Video', to: '/category/media', icon: Film },
  { label: 'Productivity', to: '/category/productivity', icon: Briefcase },
  { label: 'AI Assistant', to: '/tools/ai-assistant', icon: Bot },
  { label: 'My Workspace', to: '/workspace', icon: Workflow },
  { label: 'Recent Files', to: '/recent-files', icon: Clock },
  { label: 'Favorites', to: '/favorites', icon: Star },
  { label: 'Settings', to: '/settings', icon: Settings },
];

export function AppShell({ children }: { children: ReactNode }) {
  const collapsed = useWorkspaceStore((s) => s.sidebarCollapsed);
  const toggleSidebar = useWorkspaceStore((s) => s.toggleSidebar);
  const setPaletteOpen = useWorkspaceStore((s) => s.setCommandPaletteOpen);
  const notifications = useWorkspaceStore((s) => s.notifications);
  const markAllRead = useWorkspaceStore((s) => s.markAllNotificationsRead);

  const { user, authenticated, logout } = useAuthStore();
  const { resolved, setMode } = useThemeStore();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [searchInput, setSearchInput] = useState('');
  const navigate = useNavigate();

  const unreadCount = notifications.filter((n) => !n.read).length;

  const handleGlobalSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (searchInput.trim()) {
      navigate(`/tools?q=${encodeURIComponent(searchInput.trim())}`);
    } else {
      setPaletteOpen(true);
    }
  };

  const renderNavLinks = (onClick?: () => void, forceExpanded = false) => {
    const isCollapsed = forceExpanded ? false : collapsed;
    return (
      <nav className="flex-1 space-y-1 overflow-y-auto px-2.5 py-3">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === '/tools' || item.to === '/dashboard'}
              onClick={onClick}
              title={isCollapsed ? item.label : undefined}
              className={({ isActive }) =>
                `flex min-h-[42px] items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition-colors touch-manipulation ${
                  isActive
                    ? 'bg-zinc-950 text-white dark:bg-white dark:text-zinc-950'
                    : 'text-zinc-600 hover:bg-zinc-100 hover:text-zinc-950 dark:text-zinc-400 dark:hover:bg-zinc-900 dark:hover:text-white'
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {!isCollapsed && <span className="truncate">{item.label}</span>}
            </NavLink>
          );
        })}

        {user?.role === 'admin' && (
          <NavLink
            to="/admin"
            onClick={onClick}
            className={({ isActive }) =>
              `mt-2 flex min-h-[42px] items-center gap-3 rounded-xl border border-[var(--border-subtle)] px-3 py-2 text-sm font-medium transition-colors touch-manipulation ${
                isActive
                  ? 'border-zinc-950 bg-zinc-950 text-white dark:border-white dark:bg-white dark:text-zinc-950'
                  : 'text-zinc-700 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-900'
              }`
            }
          >
            <ShieldCheck className="h-4 w-4 shrink-0" />
            {!isCollapsed && <span className="truncate">Admin Console</span>}
          </NavLink>
        )}
      </nav>
    );
  };

  return (
    <div className="flex min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <CommandPalette />

      {/* Desktop Sidebar */}
      <aside
        className={`sticky top-0 hidden h-screen shrink-0 flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] transition-all duration-200 lg:flex ${
          collapsed ? 'w-[72px]' : 'w-64'
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-[var(--border-subtle)] px-3">
          <Link to="/dashboard" className="flex items-center overflow-hidden">
            {collapsed ? (
              <OfficeHubLogo variant="mark" size="sm" />
            ) : (
              <OfficeHubLogo variant="horizontal" showSubtitle size="sm" />
            )}
          </Link>
          <button
            type="button"
            onClick={toggleSidebar}
            className="rounded-lg p-1.5 text-zinc-400 transition-colors hover:bg-zinc-100 hover:text-zinc-950 dark:hover:bg-zinc-900 dark:hover:text-white"
            aria-label="Toggle sidebar"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {renderNavLinks()}
      </aside>

      {/* Smooth Slide-over Mobile Drawer */}
      <AnimatePresence>
        {mobileMenuOpen && (
          <div className="fixed inset-0 z-50 flex lg:hidden">
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.16 }}
              className="fixed inset-0 bg-black/60 backdrop-blur-[2px]"
              onClick={() => setMobileMenuOpen(false)}
            />
            <motion.div
              initial={{ x: '-100%' }}
              animate={{ x: 0 }}
              exit={{ x: '-100%' }}
              transition={{ type: 'spring', stiffness: 420, damping: 38 }}
              className="relative z-10 flex h-full w-[82vw] max-w-[300px] flex-col border-r border-[var(--border-subtle)] bg-[var(--bg-surface)] pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)] shadow-2xl"
            >
              <div className="flex h-14 items-center justify-between border-b border-[var(--border-subtle)] px-4">
                <Link to="/dashboard" onClick={() => setMobileMenuOpen(false)}>
                  <OfficeHubLogo variant="horizontal" size="sm" />
                </Link>
                <button
                  type="button"
                  onClick={() => setMobileMenuOpen(false)}
                  className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl text-zinc-600 active:bg-zinc-100 dark:text-zinc-300 dark:active:bg-zinc-900"
                  aria-label="Close navigation"
                >
                  <X className="h-5 w-5" />
                </button>
              </div>
              {renderNavLinks(() => setMobileMenuOpen(false), true)}
            </motion.div>
          </div>
        )}
      </AnimatePresence>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Navigation */}
        <header className="glass-panel sticky top-0 z-30 flex h-14 items-center justify-between gap-2 border-b border-[var(--border-subtle)] px-3 sm:h-16 sm:gap-3 sm:px-6">
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="flex min-h-[42px] min-w-[42px] items-center justify-center rounded-xl text-zinc-700 hover:bg-zinc-100 lg:hidden dark:text-zinc-200 dark:hover:bg-zinc-900"
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>

            <Link to="/dashboard" className="shrink-0 lg:hidden">
              <OfficeHubLogo variant="horizontal" size="sm" />
            </Link>

            <form onSubmit={handleGlobalSearch} className="relative hidden sm:block sm:w-72 md:w-96">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
              <input
                type="search"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="Search 60+ tools or press Ctrl + K..."
                className="h-9 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] pl-9 pr-16 text-sm outline-none transition-colors focus:border-zinc-950 dark:focus:border-white"
              />
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-1.5 py-0.5 text-[10px] font-medium text-zinc-500"
              >
                Ctrl+K
              </button>
            </form>
          </div>

          <div className="flex shrink-0 items-center gap-1 sm:gap-2.5">
            {/* Storage usage indicator */}
            <Link
              to="/recent-files"
              className="hidden items-center gap-1.5 rounded-xl border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs text-zinc-600 transition-colors hover:border-zinc-950 md:flex dark:text-zinc-300 dark:hover:border-white"
              title="Temporary storage (60-min retention)"
            >
              <HardDrive className="h-3.5 w-3.5 text-zinc-900 dark:text-zinc-100" />
              <span>{formatBytes(user?.storage_used_bytes ?? 0)}</span>
            </Link>

            {/* Theme toggle */}
            <button
              type="button"
              onClick={() => setMode(resolved === 'dark' ? 'light' : 'dark')}
              className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-xl text-zinc-700 transition-colors hover:bg-zinc-100 dark:text-zinc-200 dark:hover:bg-zinc-900"
              aria-label="Switch theme"
            >
              {resolved === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>

            {/* Notifications */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setNotifOpen(!notifOpen);
                  if (!notifOpen) markAllRead();
                }}
                className="relative flex min-h-[40px] min-w-[40px] items-center justify-center rounded-xl text-zinc-700 transition-colors hover:bg-zinc-100 dark:text-zinc-200 dark:hover:bg-zinc-900"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-zinc-950 dark:bg-white" />
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-1.5rem)] rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 shadow-xl">
                  <div className="mb-2 flex items-center justify-between text-xs font-semibold">
                    <span>Notifications</span>
                    <button type="button" onClick={() => setNotifOpen(false)} className="text-zinc-400 hover:text-zinc-900 dark:hover:text-white">
                      Close
                    </button>
                  </div>
                  <div className="max-h-64 space-y-2 overflow-y-auto">
                    {notifications.map((n) => (
                      <div key={n.id} className="rounded-xl bg-[var(--bg-muted)] p-2.5 text-xs">
                        <div className="font-medium">{n.title}</div>
                        <div className="mt-0.5 text-zinc-500 dark:text-zinc-400">{n.message}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Auth / User Profile */}
            {authenticated && user ? (
              <div className="flex items-center gap-1 sm:gap-2">
                <Link
                  to="/settings"
                  className="flex min-h-[40px] items-center gap-2 rounded-xl border border-[var(--border-subtle)] px-2.5 py-1.5 text-xs font-medium transition-colors hover:border-zinc-950 dark:hover:border-white"
                >
                  <UserIcon className="h-3.5 w-3.5 text-zinc-900 dark:text-zinc-100" />
                  <span className="hidden max-w-[120px] truncate sm:inline">{user.full_name || user.email}</span>
                </Link>
                <button
                  type="button"
                  onClick={() => logout()}
                  className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-xl text-zinc-500 transition-colors hover:bg-zinc-100 hover:text-zinc-950 dark:hover:bg-zinc-900 dark:hover:text-white"
                  aria-label="Log out"
                >
                  <LogOut className="h-4 w-4" />
                </button>
              </div>
            ) : (
              <Link
                to="/auth"
                className="flex min-h-[38px] items-center rounded-xl bg-zinc-950 px-3.5 py-1.5 text-xs font-semibold text-white transition-colors hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
              >
                Sign In
              </Link>
            )}
          </div>
        </header>

        <main className="flex-1 px-3.5 pt-4 pb-24 sm:p-6 lg:p-8">{children}</main>
      </div>

      {/* Fixed Mobile Bottom Tab Bar */}
      <nav
        aria-label="Mobile quick navigation"
        className="glass-panel fixed inset-x-0 bottom-0 z-40 flex items-stretch justify-around border-t border-[var(--border-subtle)] pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        <NavLink
          to="/dashboard"
          end
          className={({ isActive }) =>
            `flex min-h-[54px] flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium touch-manipulation ${
              isActive ? 'font-semibold text-zinc-950 dark:text-white' : 'text-zinc-500 dark:text-zinc-400'
            }`
          }
        >
          <LayoutDashboard className="h-4 w-4" />
          <span>Home</span>
        </NavLink>
        <NavLink
          to="/tools"
          end
          className={({ isActive }) =>
            `flex min-h-[54px] flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium touch-manipulation ${
              isActive ? 'font-semibold text-zinc-950 dark:text-white' : 'text-zinc-500 dark:text-zinc-400'
            }`
          }
        >
          <Grid2X2 className="h-4 w-4" />
          <span>Tools</span>
        </NavLink>
        <button
          type="button"
          onClick={() => setPaletteOpen(true)}
          className="flex min-h-[54px] flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-zinc-500 active:text-zinc-950 dark:text-zinc-400 dark:active:text-white touch-manipulation"
        >
          <Search className="h-4 w-4" />
          <span>Search</span>
        </button>
        <NavLink
          to="/favorites"
          className={({ isActive }) =>
            `flex min-h-[54px] flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium touch-manipulation ${
              isActive ? 'font-semibold text-zinc-950 dark:text-white' : 'text-zinc-500 dark:text-zinc-400'
            }`
          }
        >
          <Star className="h-4 w-4" />
          <span>Saved</span>
        </NavLink>
        <button
          type="button"
          onClick={() => setMobileMenuOpen(true)}
          className="flex min-h-[54px] flex-1 flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-zinc-500 active:text-zinc-950 dark:text-zinc-400 dark:active:text-white touch-manipulation"
        >
          <Menu className="h-4 w-4" />
          <span>Menu</span>
        </button>
      </nav>
    </div>
  );
}
