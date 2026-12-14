import { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Download, Lock } from 'lucide-react';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { Button } from '@/components/ui/Button';
import { Card } from '@/components/ui/Primitives';
import { OfficeHubLogo } from '@/components/OfficeHubLogo';
import { LoadingScreen } from '@/components/ui/LoadingScreen';
import { formatBytes } from '@/utils/format';

interface ShareMeta {
  filename: string;
  size_bytes: number;
  password_protected: boolean;
  remaining_downloads: number;
  expires_at: string;
}

export function SharePage() {
  const { token = '' } = useParams<{ token: string }>();
  const [meta, setMeta] = useState<ShareMeta | null>(null);
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setError(null);
    setMeta(null);
    api
      .get<ShareMeta>(`/files/share/${token}`)
      .then((res) => setMeta(res.data))
      .catch((err) => setError(extractApiError(err)));
  }, [token]);

  const handleDownload = async () => {
    try {
      const res = await api.post(
        `/files/share/${token}/download`,
        { password },
        { responseType: 'blob' },
      );
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = meta?.filename || 'download';
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast.success('Download started');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  return (
    <div className="mx-auto flex min-h-[60vh] max-w-md items-center justify-center">
      <Card className="w-full space-y-4 p-5 text-center sm:p-6">
        <div className="flex justify-center">
          <OfficeHubLogo variant="horizontal" size="sm" />
        </div>
        <h1 className="text-lg font-bold">Secure Temporary File Share</h1>
        {error ? (
          <p className="text-sm font-medium text-zinc-950 dark:text-white">{error}</p>
        ) : meta ? (
          <>
            <div className="rounded-xl bg-[var(--bg-muted)] p-4 text-sm">
              <div className="font-semibold">{meta.filename}</div>
              <div className="mt-1 text-xs text-zinc-500">
                {formatBytes(meta.size_bytes)} · {meta.remaining_downloads} download(s) remaining
              </div>
            </div>
            {meta.password_protected && (
              <div className="relative">
                <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter share password"
                  className="h-11 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] pl-9 pr-3 text-base outline-none focus:border-zinc-950 sm:h-10 sm:text-sm dark:focus:border-white"
                />
              </div>
            )}
            <Button onClick={handleDownload} className="w-full">
              <Download className="h-4 w-4" />
              Download File
            </Button>
          </>
        ) : (
          <LoadingScreen
            title="Loading shared file..."
            subtitle="Checking link metadata & download quota"
            className="min-h-[180px] py-4"
          />
        )}
      </Card>
    </div>
  );
}
