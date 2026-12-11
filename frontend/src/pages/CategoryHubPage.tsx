import { useMemo, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { Search, Star } from 'lucide-react';
import { useToolCatalog } from '@/hooks/useCatalog';
import { useAuthStore } from '@/stores/useAuthStore';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import { fuzzyScore } from '@/utils/format';
import { Badge, Card, Skeleton } from '@/components/ui/Primitives';

const CATEGORY_LABELS: Record<string, { title: string; subtitle: string }> = {
  all: { title: 'All OfficeHub Tools', subtitle: 'Every document, image, data, file, media, productivity, and AI tool in one suite.' },
  pdf: { title: 'PDF Tools', subtitle: 'Organize, convert, optimize, secure, annotate, OCR, and compare PDFs.' },
  image: { title: 'Image Tools', subtitle: 'Convert, edit, remove backgrounds, compress, and inspect images.' },
  document: { title: 'Document Tools', subtitle: 'View, edit, compare, convert, and generate resumes, invoices, letters, and certificates.' },
  spreadsheet: { title: 'Excel & Data Tools', subtitle: 'Inspect, clean, transform, analyze statistics, and chart XLSX/CSV/JSON data.' },
  files: { title: 'File Management Tools', subtitle: 'Compress/extract ZIPs safely, verify checksums, detect duplicates, and share securely.' },
  media: { title: 'Audio & Video Tools', subtitle: 'Powered by FFmpeg for real audio extraction, trimming, compression, GIFs, and scaling.' },
  productivity: { title: 'Everyday Productivity', subtitle: 'Tasks, planner, notes, sticky board, expenses, timers, and instant utilities.' },
  ai: { title: 'AI Office Assistant', subtitle: 'Optional consent-gated RAG document chat, summarization, and writing tools.' },
};

export function CategoryHubPage() {
  const { category } = useParams<{ category?: string }>();
  const [searchParams] = useSearchParams();
  const initialQuery = searchParams.get('q') || '';
  const [query, setQuery] = useState(initialQuery);
  const { data: tools = [], isLoading } = useToolCatalog();
  const favorites = useWorkspaceStore((s) => s.favorites);
  const toggleFavorite = useWorkspaceStore((s) => s.toggleFavorite);
  const authenticated = useAuthStore((s) => s.authenticated);

  const activeCategory = category || 'all';
  const header = CATEGORY_LABELS[activeCategory] || CATEGORY_LABELS.all;

  const filtered = useMemo(() => {
    const byCat = activeCategory === 'all' ? tools : tools.filter((t) => t.category === activeCategory);
    if (!query.trim()) return byCat;
    return byCat
      .map((t) => ({ t, score: fuzzyScore(query, `${t.name} ${t.description} ${t.category}`) }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .map((x) => x.t);
  }, [activeCategory, query, tools]);

  return (
    <div className="mx-auto max-w-7xl space-y-5 sm:space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between sm:gap-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight sm:text-2xl">{header.title}</h1>
          <p className="mt-1 text-sm text-zinc-500 dark:text-zinc-400">{header.subtitle}</p>
        </div>
        <div className="relative w-full sm:w-72">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter tools..."
            className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] pl-9 pr-3 text-base outline-none transition-colors focus:border-zinc-950 sm:h-10 sm:text-sm dark:focus:border-white"
          />
        </div>
      </div>

      {isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
          {[1, 2, 3, 4, 5, 6].map((i) => (
            <Skeleton key={i} className="h-32" />
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <Card className="py-12 text-center text-sm text-zinc-500">
          No tools matched "{query}". Try another search keyword.
        </Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 sm:gap-4 lg:grid-cols-3">
          {filtered.map((tool) => {
            const isFav = favorites.includes(tool.slug);
            return (
              <div key={tool.slug} className="bento-card flex flex-col justify-between p-4 sm:p-5">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <Link
                      to={`/tools/${tool.slug}`}
                      className="text-base font-semibold text-zinc-950 hover:underline dark:text-white"
                    >
                      {tool.name}
                    </Link>
                    <button
                      type="button"
                      onClick={() => toggleFavorite(tool.slug, authenticated)}
                      className="flex min-h-[36px] min-w-[36px] items-center justify-center rounded-lg text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-900"
                      aria-label={`Toggle favorite ${tool.name}`}
                    >
                      <Star className={`h-4 w-4 ${isFav ? 'fill-zinc-950 text-zinc-950 dark:fill-white dark:text-white' : ''}`} />
                    </button>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-zinc-600 dark:text-zinc-400">{tool.description}</p>
                </div>

                <div className="mt-4 flex items-center justify-between pt-2">
                  <div className="flex flex-wrap gap-1.5">
                    <Badge tone="indigo">{tool.category}</Badge>
                    {tool.supports_client_local && <Badge tone="emerald">Instant</Badge>}
                    {tool.experimental && <Badge tone="amber">Experimental</Badge>}
                  </div>
                  <Link
                    to={`/tools/${tool.slug}`}
                    className="inline-flex min-h-[36px] items-center px-1 text-xs font-semibold text-zinc-950 hover:underline dark:text-white"
                  >
                    Open →
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
