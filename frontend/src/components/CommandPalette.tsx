import { useEffect, useMemo, useState } from 'react';
import { Command } from 'cmdk';
import { useNavigate } from 'react-router-dom';
import { ArrowRight, Calendar, HardDrive, Moon, Search, Sun, Workflow, X } from 'lucide-react';
import { useToolCatalog } from '@/hooks/useCatalog';
import { useGoogleWorkspaceStore } from '@/stores/useGoogleWorkspaceStore';
import { useThemeStore } from '@/stores/useThemeStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import { fuzzyScore } from '@/utils/format';

export function CommandPalette() {
  const open = useWorkspaceStore((s) => s.commandPaletteOpen);
  const setOpen = useWorkspaceStore((s) => s.setCommandPaletteOpen);
  const [query, setQuery] = useState('');
  const navigate = useNavigate();
  const { data: tools = [] } = useToolCatalog();
  const { resolved, setMode } = useThemeStore();
  const connectGoogle = useGoogleWorkspaceStore((s) => s.connect);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setOpen(!open);
      } else if (e.key === 'Escape' && open) {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, setOpen]);

  const filteredTools = useMemo(() => {
    if (!query.trim()) return tools.slice(0, 12);
    return tools
      .map((t) => ({ tool: t, score: fuzzyScore(query, `${t.name} ${t.category} ${t.description}`) }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 14)
      .map((x) => x.tool);
  }, [query, tools]);

  if (!open) return null;

  const go = (path: string) => {
    setOpen(false);
    setQuery('');
    navigate(path);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 px-3 pt-4 backdrop-blur-xs sm:px-4 sm:pt-[12vh]"
      onClick={() => setOpen(false)}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-zinc-200 bg-white shadow-2xl dark:border-zinc-800 dark:bg-zinc-950"
        onClick={(e) => e.stopPropagation()}
      >
        <Command shouldFilter={false}>
          <div className="flex items-center border-b border-zinc-200 px-3 sm:px-4 dark:border-zinc-800">
            <Search className="mr-3 h-4 w-4 shrink-0 text-zinc-400" />
            <Command.Input
              autoFocus
              value={query}
              onValueChange={setQuery}
              placeholder="Search tools, actions, or pages..."
              className="h-12 w-full bg-transparent text-base sm:text-sm text-zinc-950 outline-none placeholder:text-zinc-400 dark:text-white"
            />
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="ml-2 flex h-9 w-9 items-center justify-center rounded-lg text-zinc-500 hover:bg-zinc-100 sm:hidden dark:hover:bg-zinc-900"
              aria-label="Close search"
            >
              <X className="h-4 w-4" />
            </button>
            <kbd className="hidden rounded border border-zinc-300 px-1.5 py-0.5 text-[10px] text-zinc-500 sm:inline-block dark:border-zinc-700">
              ESC
            </kbd>
          </div>
          <Command.List className="max-h-[70vh] overflow-y-auto p-2 sm:max-h-96">
            <Command.Empty className="py-8 text-center text-sm text-zinc-500">
              No matching tools found.
            </Command.Empty>

            <Command.Group heading="Tools" className="px-2 py-1 text-xs font-medium text-zinc-400">
              {filteredTools.map((tool) => (
                <Command.Item
                  key={tool.slug}
                  value={tool.slug}
                  onSelect={() => go(`/tools/${tool.slug}`)}
                  className="flex min-h-[46px] cursor-pointer items-center justify-between rounded-xl px-3 py-2 text-sm text-zinc-800 aria-selected:bg-zinc-950 aria-selected:text-white dark:text-zinc-200 dark:aria-selected:bg-white dark:aria-selected:text-zinc-950"
                >
                  <div className="min-w-0">
                    <div className="font-medium">{tool.name}</div>
                    <div className="line-clamp-1 text-xs opacity-65">{tool.description}</div>
                  </div>
                  <div className="ml-3 flex shrink-0 items-center gap-2">
                    <span className="rounded-md border border-current/20 px-2 py-0.5 text-[10px] uppercase tracking-wide opacity-80">
                      {tool.category}
                    </span>
                    <ArrowRight className="h-3.5 w-3.5 opacity-60" />
                  </div>
                </Command.Item>
              ))}
            </Command.Group>

            <Command.Group heading="Quick Actions" className="mt-2 px-2 py-1 text-xs font-medium text-zinc-400">
              <Command.Item
                onSelect={() => {
                  setMode(resolved === 'dark' ? 'light' : 'dark');
                  setOpen(false);
                }}
                className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-sm text-zinc-800 aria-selected:bg-zinc-950 aria-selected:text-white dark:text-zinc-200 dark:aria-selected:bg-white dark:aria-selected:text-zinc-950"
              >
                {resolved === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
                Toggle {resolved === 'dark' ? 'Light' : 'Dark'} Theme
              </Command.Item>
              <Command.Item
                onSelect={() => go('/workflows')}
                className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-sm text-zinc-800 aria-selected:bg-zinc-950 aria-selected:text-white dark:text-zinc-200 dark:aria-selected:bg-white dark:aria-selected:text-zinc-950"
              >
                <Workflow className="h-4 w-4" />
                Open Multi-Step Workflows
              </Command.Item>
              <Command.Item
                onSelect={() => go('/workspace')}
                className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-sm text-zinc-800 aria-selected:bg-zinc-950 aria-selected:text-white dark:text-zinc-200 dark:aria-selected:bg-white dark:aria-selected:text-zinc-950"
              >
                <Calendar className="h-4 w-4" />
                Open Planner &amp; Google Calendar
              </Command.Item>
              <Command.Item
                onSelect={() => {
                  setOpen(false);
                  connectGoogle().catch(() => {});
                }}
                className="flex min-h-[44px] cursor-pointer items-center gap-2 rounded-xl px-3 py-2 text-sm text-zinc-800 aria-selected:bg-zinc-950 aria-selected:text-white dark:text-zinc-200 dark:aria-selected:bg-white dark:aria-selected:text-zinc-950"
              >
                <HardDrive className="h-4 w-4" />
                Connect Google Drive &amp; Calendar
              </Command.Item>
            </Command.Group>
          </Command.List>
        </Command>
      </div>
    </div>
  );
}
