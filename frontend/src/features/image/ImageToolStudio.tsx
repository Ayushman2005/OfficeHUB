import { useEffect, useState } from 'react';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { useJobRunner } from '@/hooks/useJobRunner';
import { useProtectedObjectUrl } from '@/utils/download';
import type { ToolDefinition } from '@/types';
import { BeforeAfterSlider } from './BeforeAfterSlider';

export function ImageToolStudio({ tool }: { tool: ToolDefinition }) {
  const runner = useJobRunner();
  const [files, setFiles] = useState<File[]>([]);
  const [params, setParams] = useState<Record<string, unknown>>({
    target_format: 'png',
    quality: 80,
    target_size_kb: '',
    width: 800,
    height: 600,
    percent: '',
    keep_aspect: true,
    x: 0,
    y: 0,
    angle: 90,
    flip_horizontal: false,
    flip_vertical: false,
    brightness: 1.0,
    contrast: 1.0,
    saturation: 1.0,
    blur: 0,
    sharpen: 1.0,
    filter: 'none',
    text: 'OfficeHub',
    opacity: 0.5,
    font_size: 36,
    color: '#FFFFFF',
    position: 'bottom-right',
    radius: 36,
    replace_bg_color: '',
    strip_exif: true,
    preset: 'us_2x2',
    printable_sheet: true,
    data: 'https://officehub.local',
    fill_color: '#09090b',
    back_color: '#ffffff',
    barcode_type: 'code128',
    value: 'OFFICEHUB-2026',
    count: 6,
    columns: 2,
    gap: 16,
    bg_color: '#FFFFFF',
    sensitivity: 15,
    scale: 2,
    denoise: true,
  });

  useEffect(() => {
    setFiles([]);
    runner.reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool.slug]);

  const setField = (k: string, v: unknown) => setParams((prev) => ({ ...prev, [k]: v }));
  const noFileNeeded = tool.slug === 'qr-generator' || tool.slug === 'barcode-generator';

  const [originalPreviewUrl, setOriginalPreviewUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!files[0] || !files[0].type.startsWith('image/')) {
      setOriginalPreviewUrl(null);
      return;
    }
    const created = URL.createObjectURL(files[0]);
    setOriginalPreviewUrl(created);
    return () => {
      URL.revokeObjectURL(created);
    };
  }, [files]);

  const outFile = runner.job?.output_files?.[0];
  const isImageOutput = outFile?.mime_type?.startsWith('image/');
  const processedPreviewUrl = useProtectedObjectUrl(
    isImageOutput && outFile ? runner.getDownloadUrl(outFile.id, true) : null,
  );

  const handleExecute = () => {
    const cleanedParams = { ...params };
    if (cleanedParams.target_size_kb === '') delete cleanedParams.target_size_kb;
    if (cleanedParams.percent === '') delete cleanedParams.percent;
    runner.runJob({
      endpoint: `/image/run/${tool.slug}`,
      files,
      parameters: cleanedParams,
      toolName: tool.name,
    });
  };

  const renderOptions = () => {
    switch (tool.slug) {
      case 'image-convert':
        return (
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Target Format</label>
              <select
                value={String(params.target_format)}
                onChange={(e) => setField('target_format', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="png">PNG</option>
                <option value="jpg">JPG / JPEG</option>
                <option value="webp">WebP</option>
                <option value="bmp">BMP</option>
                <option value="tiff">TIFF</option>
                <option value="ico">ICO Favicon</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Quality ({String(params.quality)}%)</label>
              <input
                type="range"
                min={20}
                max={100}
                value={Number(params.quality)}
                onChange={(e) => setField('quality', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
          </div>
        );
      case 'image-crop':
        return (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(['x', 'y', 'width', 'height'] as const).map((k) => (
              <div key={k}>
                <label className="mb-1 block text-xs font-medium uppercase">{k} (px)</label>
                <input
                  type="number"
                  min={0}
                  value={Number(params[k])}
                  onChange={(e) => setField(k, Number(e.target.value))}
                  className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
              </div>
            ))}
          </div>
        );
      case 'image-resize':
        return (
          <div className="grid gap-3 sm:grid-cols-4">
            <div>
              <label className="mb-1 block text-xs font-medium">Width (px)</label>
              <input
                type="number"
                value={Number(params.width)}
                onChange={(e) => setField('width', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Height (px)</label>
              <input
                type="number"
                value={Number(params.height)}
                onChange={(e) => setField('height', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Or Scale (%)</label>
              <input
                type="number"
                placeholder="e.g. 50"
                value={String(params.percent)}
                onChange={(e) => setField('percent', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <label className="flex items-center gap-2 pt-6 text-xs font-medium">
              <input
                type="checkbox"
                checked={Boolean(params.keep_aspect)}
                onChange={(e) => setField('keep_aspect', e.target.checked)}
              />
              Preserve aspect ratio
            </label>
          </div>
        );
      case 'image-rotate-flip':
        return (
          <div className="flex flex-wrap items-center gap-5">
            <div>
              <label className="mb-1 block text-xs font-medium">Rotate Angle (°)</label>
              <input
                type="number"
                value={Number(params.angle)}
                onChange={(e) => setField('angle', Number(e.target.value))}
                className="h-10 w-28 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <label className="flex items-center gap-2 pt-4 text-xs font-medium">
              <input
                type="checkbox"
                checked={Boolean(params.flip_horizontal)}
                onChange={(e) => setField('flip_horizontal', e.target.checked)}
              />
              Flip Horizontal
            </label>
            <label className="flex items-center gap-2 pt-4 text-xs font-medium">
              <input
                type="checkbox"
                checked={Boolean(params.flip_vertical)}
                onChange={(e) => setField('flip_vertical', e.target.checked)}
              />
              Flip Vertical
            </label>
          </div>
        );
      case 'image-adjust':
        return (
          <div className="grid gap-4 sm:grid-cols-3">
            {[
              { k: 'brightness', label: 'Brightness', min: 0.2, max: 2.0, step: 0.1 },
              { k: 'contrast', label: 'Contrast', min: 0.2, max: 2.0, step: 0.1 },
              { k: 'saturation', label: 'Saturation', min: 0.0, max: 2.0, step: 0.1 },
              { k: 'blur', label: 'Blur Radius', min: 0, max: 12, step: 0.5 },
              { k: 'sharpen', label: 'Sharpen', min: 0.5, max: 3.0, step: 0.1 },
            ].map((item) => (
              <div key={item.k}>
                <label className="mb-1 block text-xs font-medium">
                  {item.label}: {String(params[item.k])}
                </label>
                <input
                  type="range"
                  min={item.min}
                  max={item.max}
                  step={item.step}
                  value={Number(params[item.k])}
                  onChange={(e) => setField(item.k, Number(e.target.value))}
                  className="w-full accent-zinc-950 dark:accent-white"
                />
              </div>
            ))}
            <div>
              <label className="mb-1 block text-xs font-medium">Preset Filter</label>
              <select
                value={String(params.filter)}
                onChange={(e) => setField('filter', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="none">None</option>
                <option value="grayscale">Grayscale</option>
                <option value="sepia">Sepia</option>
                <option value="warm">Warm</option>
                <option value="cool">Cool</option>
                <option value="invert">Invert</option>
                <option value="emboss">Emboss</option>
              </select>
            </div>
          </div>
        );
      case 'image-watermark':
        return (
          <div className="grid gap-3 sm:grid-cols-4">
            <input
              value={String(params.text)}
              onChange={(e) => setField('text', e.target.value)}
              placeholder="Watermark text"
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
            <select
              value={String(params.position)}
              onChange={(e) => setField('position', e.target.value)}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            >
              <option value="bottom-right">Bottom Right</option>
              <option value="bottom-left">Bottom Left</option>
              <option value="top-right">Top Right</option>
              <option value="top-left">Top Left</option>
              <option value="center">Center</option>
            </select>
            <input
              type="color"
              value={String(params.color)}
              onChange={(e) => setField('color', e.target.value)}
              className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1"
            />
            <input
              type="number"
              min={12}
              max={120}
              value={Number(params.font_size)}
              onChange={(e) => setField('font_size', Number(e.target.value))}
              className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
            />
          </div>
        );
      case 'image-rounded':
        return (
          <div>
            <label className="mb-1 block text-xs font-medium">Corner Radius ({String(params.radius)} px)</label>
            <input
              type="range"
              min={8}
              max={240}
              value={Number(params.radius)}
              onChange={(e) => setField('radius', Number(e.target.value))}
              className="w-full max-w-sm accent-zinc-950 dark:accent-white"
            />
          </div>
        );
      case 'image-bg-remove':
        return (
          <div className="flex flex-wrap items-center gap-4">
            <div>
              <label className="mb-1 block text-xs font-medium">
                Optional Solid Replacement Background (leave blank for transparent PNG)
              </label>
              <div className="flex items-center gap-2">
                <input
                  value={String(params.replace_bg_color)}
                  onChange={(e) => setField('replace_bg_color', e.target.value)}
                  placeholder="#FFFFFF or blank"
                  className="h-10 w-44 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
                />
                {Boolean(params.replace_bg_color) && (
                  <button
                    type="button"
                    onClick={() => setField('replace_bg_color', '')}
                    className="text-xs font-medium text-zinc-950 hover:underline dark:text-white"
                  >
                    Make Transparent
                  </button>
                )}
              </div>
            </div>
          </div>
        );
      case 'image-compress':
        return (
          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Quality ({String(params.quality)}%)</label>
              <input
                type="range"
                min={15}
                max={95}
                value={Number(params.quality)}
                onChange={(e) => setField('quality', Number(e.target.value))}
                className="mt-2 w-full accent-zinc-950 dark:accent-white"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Target Size KB (Optional)</label>
              <input
                type="number"
                placeholder="e.g. 120"
                value={String(params.target_size_kb)}
                onChange={(e) => setField('target_size_kb', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Output Format</label>
              <select
                value={String(params.target_format)}
                onChange={(e) => setField('target_format', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="keep">Keep Original</option>
                <option value="jpeg">JPEG</option>
                <option value="webp">WebP</option>
                <option value="png">PNG</option>
              </select>
            </div>
          </div>
        );
      case 'passport-photo':
        return (
          <div className="flex flex-wrap items-center gap-5">
            <div>
              <label className="mb-1 block text-xs font-medium">Standard Size</label>
              <select
                value={String(params.preset)}
                onChange={(e) => setField('preset', e.target.value)}
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="us_2x2">US Passport (2×2 in)</option>
                <option value="eu_35x45">EU / UK / India (35×45 mm)</option>
                <option value="visa_50x50">Visa Square (50×50 mm)</option>
              </select>
            </div>
            <label className="flex items-center gap-2 pt-4 text-xs font-medium">
              <input
                type="checkbox"
                checked={Boolean(params.printable_sheet)}
                onChange={(e) => setField('printable_sheet', e.target.checked)}
              />
              Also generate 4×6 printable sheet
            </label>
          </div>
        );
      case 'qr-generator':
        return (
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="sm:col-span-3">
              <label className="mb-1 block text-xs font-medium">Text or URL to encode</label>
              <input
                value={String(params.data)}
                onChange={(e) => setField('data', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Foreground</label>
              <input
                type="color"
                value={String(params.fill_color)}
                onChange={(e) => setField('fill_color', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] p-1"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Background</label>
              <input
                type="color"
                value={String(params.back_color)}
                onChange={(e) => setField('back_color', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] p-1"
              />
            </div>
          </div>
        );
      case 'barcode-generator':
        return (
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">Symbology</label>
              <select
                value={String(params.barcode_type)}
                onChange={(e) => setField('barcode_type', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="code128">Code 128</option>
                <option value="ean13">EAN-13 (12-13 digits)</option>
                <option value="ean8">EAN-8 (7-8 digits)</option>
                <option value="upca">UPC-A (11-12 digits)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Barcode Value</label>
              <input
                value={String(params.value)}
                onChange={(e) => setField('value', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>
        );
      case 'image-enhance':
        return (
          <div className="flex flex-wrap items-center gap-5">
            <div>
              <label className="mb-1 block text-xs font-medium">Upscale Factor</label>
              <select
                value={Number(params.scale)}
                onChange={(e) => setField('scale', Number(e.target.value))}
                className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value={2}>2× Resolution</option>
                <option value={3}>3× Resolution</option>
                <option value={4}>4× Resolution</option>
              </select>
            </div>
            <label className="flex items-center gap-2 pt-4 text-xs font-medium">
              <input
                type="checkbox"
                checked={Boolean(params.denoise)}
                onChange={(e) => setField('denoise', e.target.checked)}
              />
              Apply noise reduction
            </label>
          </div>
        );
      case 'image-collage':
        return (
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-xs font-medium">Columns</label>
              <input
                type="number"
                min={1}
                max={6}
                value={Number(params.columns)}
                onChange={(e) => setField('columns', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Gap (px)</label>
              <input
                type="number"
                min={0}
                max={60}
                value={Number(params.gap)}
                onChange={(e) => setField('gap', Number(e.target.value))}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Background</label>
              <input
                type="color"
                value={String(params.bg_color)}
                onChange={(e) => setField('bg_color', e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] p-1"
              />
            </div>
          </div>
        );
      default:
        return null;
    }
  };

  const renderResultExtras = () => {
    const meta = runner.job?.result_metadata;

    return (
      <div className="space-y-4">
        {originalPreviewUrl && isImageOutput && outFile && processedPreviewUrl && (
          <BeforeAfterSlider
            beforeUrl={originalPreviewUrl}
            afterUrl={processedPreviewUrl}
          />
        )}

        {!originalPreviewUrl && isImageOutput && outFile && processedPreviewUrl && (
          <div className="rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-4 text-center">
            <img
              src={processedPreviewUrl}
              alt={outFile.original_filename}
              className="mx-auto max-h-64 rounded-xl shadow"
            />
          </div>
        )}

        {Array.isArray(meta?.swatches) && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 md:grid-cols-6">
            {(meta.swatches as Array<{ hex: string; percent: number }>).map((sw) => (
              <div key={sw.hex} className="overflow-hidden rounded-xl border border-[var(--border-subtle)] text-center text-xs">
                <div className="h-12" style={{ backgroundColor: sw.hex }} />
                <div className="p-1.5 font-mono font-semibold">{sw.hex}</div>
                <div className="pb-1.5 text-[10px] text-zinc-500">{sw.percent}%</div>
              </div>
            ))}
          </div>
        )}

        {typeof meta?.text === 'string' && (
          <pre className="max-h-60 overflow-auto rounded-xl bg-zinc-950 p-3 text-xs text-zinc-100">
            {meta.text || '(No text recognized)'}
          </pre>
        )}

        {Array.isArray(meta?.decoded) && (
          <div className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-3 text-xs text-zinc-950 dark:text-white">
            <div className="font-semibold">Decoded QR Payloads:</div>
            <ul className="mt-1 list-disc pl-5">
              {(meta.decoded as string[]).map((d, i) => (
                <li key={i} className="break-all font-mono">
                  {d}
                </li>
              ))}
            </ul>
          </div>
        )}

        {Array.isArray(meta?.files) && (
          <pre className="max-h-60 overflow-auto rounded-xl bg-zinc-950 p-3 text-xs text-zinc-200">
            {JSON.stringify(meta.files, null, 2)}
          </pre>
        )}
      </div>
    );
  };

  return (
    <ToolWorkspace
      tool={tool}
      runner={runner}
      files={files}
      setFiles={setFiles}
      requireFiles={!noFileNeeded}
      onExecute={handleExecute}
      beforeAfterSlot={renderResultExtras()}
    >
      {renderOptions()}
    </ToolWorkspace>
  );
}
