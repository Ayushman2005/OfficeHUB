import { useState } from 'react';
import { HardDriveUpload } from 'lucide-react';
import { toast } from 'sonner';
import { api, extractApiError } from '@/services/api';
import { useGoogleWorkspaceStore } from '@/stores/useGoogleWorkspaceStore';
import { Button } from '@/components/ui/Button';

interface GoogleDriveExportButtonProps {
  fileId: string;
  filename?: string;
  size?: 'sm' | 'md';
  variant?: 'secondary' | 'ghost' | 'primary';
  className?: string;
}

export function GoogleDriveExportButton({
  fileId,
  filename,
  size = 'sm',
  variant = 'secondary',
  className,
}: GoogleDriveExportButtonProps) {
  const ensureConnected = useGoogleWorkspaceStore((s) => s.ensureConnected);
  const [saving, setSaving] = useState(false);

  const handleExport = async () => {
    setSaving(true);
    try {
      await ensureConnected();
      const res = await api.post<{ name: string; web_view_link?: string | null }>('/google/drive/export', {
        file_id: fileId,
        custom_name: filename,
      });
      toast.success(`Saved "${res.data.name}" to Google Drive`, {
        action: res.data.web_view_link
          ? {
              label: 'Open',
              onClick: () => window.open(res.data.web_view_link!, '_blank', 'noopener,noreferrer'),
            }
          : undefined,
      });
    } catch (err) {
      toast.error(extractApiError(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Button
      type="button"
      size={size}
      variant={variant}
      loading={saving}
      onClick={handleExport}
      className={className}
      title="Upload directly to your Google Drive"
    >
      {!saving && <HardDriveUpload className="h-3.5 w-3.5" />}
      Save to Drive
    </Button>
  );
}
