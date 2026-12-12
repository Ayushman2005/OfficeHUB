import { useEffect, useState } from 'react';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { useJobRunner } from '@/hooks/useJobRunner';
import { useProtectedObjectUrl } from '@/utils/download';
import type { ToolDefinition } from '@/types';

export function MediaToolStudio({ tool }: { tool: ToolDefinition }) {
  const runner = useJobRunner();
  const [files, setFiles] = useState<File[]>([]);
  const [params, setParams] = useState<Record<string, unknown>>({
    format: 'mp3',
    bitrate: '192k',
    crf: 28,
    audio_bitrate: '96k',
    start_time: '0',
    end_time: '5',
    fps: 12,
    width: 480,
    timestamp: '00:00:01',
    resolution: '720p',
  });

  useEffect(() => {
    setFiles([]);
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool.slug]);

  const setField = (k: string, v: unknown) => setParams((p) => ({ ...p, [k]: v }));

  const renderOptions = () => {
    switch (tool.slug) {
      case 'media-extract-audio':
      case 'media-audio-convert':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Output Audio Format</label>
              <select
                value={String(params.format)}
                onChange={(e) => setField('format', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="mp3">MP3</option>
                <option value="wav">WAV (Lossless)</option>
                <option value="aac">AAC</option>
                <option value="ogg">OGG Vorbis</option>
                <option value="flac">FLAC</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Audio Bitrate</label>
              <select
                value={String(params.bitrate)}
                onChange={(e) => setField('bitrate', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="128k">128 kbps</option>
                <option value="192k">192 kbps</option>
                <option value="320k">320 kbps</option>
              </select>
            </div>
          </div>
        );
      case 'media-compress':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Video Quality CRF ({String(params.crf)})</label>
              <input
                type="range"
                min={18}
                max={36}
                value={Number(params.crf)}
                onChange={(e) => setField('crf', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Audio Bitrate (for audio inputs)</label>
              <select
                value={String(params.audio_bitrate)}
                onChange={(e) => setField('audio_bitrate', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="64k">64 kbps</option>
                <option value="96k">96 kbps</option>
                <option value="128k">128 kbps</option>
              </select>
            </div>
          </div>
        );
      case 'media-trim':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Start Time (sec or HH:MM:SS)</label>
              <input
                value={String(params.start_time)}
                onChange={(e) => setField('start_time', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">End Time (sec or HH:MM:SS)</label>
              <input
                value={String(params.end_time)}
                onChange={(e) => setField('end_time', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'media-gif':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">GIF FPS ({String(params.fps)})</label>
              <input
                type="range"
                min={5}
                max={25}
                value={Number(params.fps)}
                onChange={(e) => setField('fps', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Width (px)</label>
              <input
                type="number"
                min={160}
                max={960}
                value={Number(params.width)}
                onChange={(e) => setField('width', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'media-thumbnail':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">Capture Timestamp (HH:MM:SS)</label>
            <input
              value={String(params.timestamp)}
              onChange={(e) => setField('timestamp', e.target.value)}
              className="h-10 w-full max-w-xs rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
        );
      case 'media-resolution':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">Target Resolution</label>
            <select
              value={String(params.resolution)}
              onChange={(e) => setField('resolution', e.target.value)}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              <option value="1080p">1080p (1920×1080)</option>
              <option value="720p">720p (1280×720)</option>
              <option value="480p">480p (854×480)</option>
              <option value="360p">360p (640×360)</option>
            </select>
          </div>
        );
      default:
        return null;
    }
  };

  const thumbOut = runner.job?.output_files?.[0];
  const isImageOut = thumbOut?.mime_type?.startsWith('image/');
  const thumbPreviewUrl = useProtectedObjectUrl(
    isImageOut && thumbOut ? runner.getDownloadUrl(thumbOut.id, true) : null,
  );

  return (
    <ToolWorkspace
      tool={tool}
      runner={runner}
      files={files}
      setFiles={setFiles}
      onExecute={() =>
        runner.runJob({
          endpoint: `/media/run/${tool.slug}`,
          files,
          parameters: params,
          toolName: tool.name,
        })
      }
      beforeAfterSlot={
        isImageOut && thumbOut && thumbPreviewUrl ? (
          <img
            src={thumbPreviewUrl}
            alt={thumbOut.original_filename}
            className="mx-auto max-h-64 rounded-xl border border-[var(--border-subtle)] shadow"
          />
        ) : undefined
      }
    >
      {renderOptions()}
    </ToolWorkspace>
  );
}
