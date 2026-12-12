import { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import workerSrc from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut } from 'lucide-react';
import { Button } from '@/components/ui/Button';

pdfjsLib.GlobalWorkerOptions.workerSrc = workerSrc;

async function readFileAsArrayBuffer(file: File): Promise<ArrayBuffer> {
  if (typeof file.arrayBuffer === 'function') {
    return file.arrayBuffer();
  }
  return new Response(file).arrayBuffer();
}

export function BrowserPdfViewer({ file }: { file: File }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [pageNum, setPageNum] = useState(1);
  const [numPages, setNumPages] = useState(0);
  const [scale, setScale] = useState(1.2);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let loadedDoc: pdfjsLib.PDFDocumentProxy | null = null;
    setError(null);
    readFileAsArrayBuffer(file).then(async (buf) => {
      if (!active) return;
      try {
        const doc = await pdfjsLib.getDocument({ data: buf }).promise;
        if (!active) {
          await doc.destroy();
          return;
        }
        loadedDoc = doc;
        setPdfDoc(doc);
        setNumPages(doc.numPages);
        setPageNum(1);
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : 'Unable to preview PDF in browser.');
      }
    });
    return () => {
      active = false;
      if (loadedDoc) {
        void loadedDoc.destroy();
      }
    };
  }, [file]);

  useEffect(() => {
    if (!pdfDoc || !canvasRef.current) return;
    let cancelled = false;
    let renderTask: pdfjsLib.RenderTask | null = null;
    pdfDoc.getPage(pageNum).then((page) => {
      if (cancelled || !canvasRef.current) return;
      const viewport = page.getViewport({ scale });
      const canvas = canvasRef.current;
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      const ctx = canvas.getContext('2d');
      if (ctx) {
        renderTask = page.render({ canvasContext: ctx, viewport });
        renderTask.promise.catch(() => {
          // ignore cancelled render errors
        });
      }
    });
    return () => {
      cancelled = true;
      renderTask?.cancel();
    };
  }, [pdfDoc, pageNum, scale]);

  if (error) {
    return <p className="rounded-xl border border-zinc-950 bg-zinc-100 p-3 text-xs text-zinc-950 dark:border-white dark:bg-zinc-900 dark:text-white">{error}</p>;
  }
  if (!pdfDoc) return null;

  return (
    <div className="space-y-3 rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5">
          <Button
            size="sm"
            variant="secondary"
            disabled={pageNum <= 1}
            onClick={() => setPageNum((p) => Math.max(1, p - 1))}
          >
            <ChevronLeft className="h-4 w-4" />
          </Button>
          <span className="px-2 text-xs font-medium">
            Page {pageNum} / {numPages}
          </span>
          <Button
            size="sm"
            variant="secondary"
            disabled={pageNum >= numPages}
            onClick={() => setPageNum((p) => Math.min(numPages, p + 1))}
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
        </div>
        <div className="flex items-center gap-1.5">
          <Button size="sm" variant="secondary" onClick={() => setScale((s) => Math.max(0.6, s - 0.2))}>
            <ZoomOut className="h-3.5 w-3.5" />
          </Button>
          <span className="text-xs font-medium">{Math.round(scale * 100)}%</span>
          <Button size="sm" variant="secondary" onClick={() => setScale((s) => Math.min(2.4, s + 0.2))}>
            <ZoomIn className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      <div className="max-h-[540px] overflow-auto rounded-xl bg-white p-2 text-center dark:bg-zinc-950">
        <canvas ref={canvasRef} className="mx-auto max-w-full shadow" />
      </div>
    </div>
  );
}

export function SignaturePad({ onChange }: { onChange: (dataUrl: string) => void }) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const drawing = useRef(false);

  const getPos = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const canvas = e.currentTarget;
    const rect = canvas.getBoundingClientRect();
    const scaleX = rect.width ? canvas.width / rect.width : 1;
    const scaleY = rect.height ? canvas.height / rect.height : 1;
    return {
      x: (e.clientX - rect.left) * scaleX,
      y: (e.clientY - rect.top) * scaleY,
    };
  };

  const handleDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    drawing.current = true;
    const ctx = canvasRef.current?.getContext('2d');
    if (!ctx) return;
    const { x, y } = getPos(e);
    ctx.beginPath();
    ctx.moveTo(x, y);
  };

  const handleMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!drawing.current) return;
    const ctx = canvasRef.current?.getContext('2d');
    if (!ctx) return;
    const { x, y } = getPos(e);
    ctx.lineWidth = 2.4;
    ctx.lineCap = 'round';
    ctx.strokeStyle = '#09090b';
    ctx.lineTo(x, y);
    ctx.stroke();
  };

  const handleUp = () => {
    drawing.current = false;
    if (canvasRef.current) {
      onChange(canvasRef.current.toDataURL('image/png'));
    }
  };

  const clearPad = () => {
    const canvas = canvasRef.current;
    const ctx = canvas?.getContext('2d');
    if (canvas && ctx) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      onChange('');
    }
  };

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium">Draw Electronic Signature</span>
        <button type="button" onClick={clearPad} className="font-medium text-zinc-950 hover:underline dark:text-white">
          Clear Canvas
        </button>
      </div>
      <canvas
        ref={canvasRef}
        width={420}
        height={130}
        onPointerDown={handleDown}
        onPointerMove={handleMove}
        onPointerUp={handleUp}
        onPointerLeave={handleUp}
        className="w-full max-w-md touch-none rounded-xl border border-zinc-300 bg-white dark:border-zinc-700"
      />
    </div>
  );
}

export function PageReorderGrid({
  file,
  order,
  setOrder,
}: {
  file: File;
  order: number[];
  setOrder: (next: number[]) => void;
}) {
  const [thumbs, setThumbs] = useState<string[]>([]);
  const [dragIdx, setDragIdx] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    readFileAsArrayBuffer(file).then(async (buf) => {
      if (!active) return;
      let doc: pdfjsLib.PDFDocumentProxy | null = null;
      try {
        doc = await pdfjsLib.getDocument({ data: buf }).promise;
        const count = Math.min(doc.numPages, 32);
        const imgs: string[] = [];
        for (let i = 1; i <= count; i++) {
          if (!active) break;
          const page = await doc.getPage(i);
          const vp = page.getViewport({ scale: 0.35 });
          const canvas = document.createElement('canvas');
          canvas.width = vp.width;
          canvas.height = vp.height;
          const ctx = canvas.getContext('2d');
          if (ctx) {
            await page.render({ canvasContext: ctx, viewport: vp }).promise;
            imgs.push(canvas.toDataURL('image/png'));
          }
        }
        if (active) {
          setThumbs(imgs);
          setOrder(Array.from({ length: doc.numPages }, (_, i) => i + 1));
        }
      } catch {
        // ignore thumbnail preview failures
      } finally {
        if (doc) void doc.destroy();
      }
    });
    return () => {
      active = false;
    };
  }, [file, setOrder]);

  if (!order.length) return null;

  const moveItem = (from: number, to: number) => {
    if (from === to || to < 0 || to >= order.length) return;
    const copy = [...order];
    const [moved] = copy.splice(from, 1);
    copy.splice(to, 0, moved);
    setOrder(copy);
  };

  return (
    <div className="space-y-2">
      <div className="text-xs font-medium text-zinc-500">
        Drag and drop or use arrows to reorder pages ({order.length} pages)
      </div>
      <div className="grid grid-cols-3 gap-3 sm:grid-cols-5 md:grid-cols-6">
        {order.map((pageNum, idx) => (
          <div
            key={`${pageNum}-${idx}`}
            draggable
            onDragStart={() => setDragIdx(idx)}
            onDragOver={(e) => e.preventDefault()}
            onDrop={() => {
              if (dragIdx !== null) moveItem(dragIdx, idx);
              setDragIdx(null);
            }}
            className="cursor-grab rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 text-center shadow-sm hover:border-zinc-950 active:cursor-grabbing dark:hover:border-white"
          >
            {thumbs[pageNum - 1] ? (
              <img src={thumbs[pageNum - 1]} alt={`Page ${pageNum}`} className="mx-auto h-24 object-contain" />
            ) : (
              <div className="flex h-24 items-center justify-center text-xs text-zinc-400">Page {pageNum}</div>
            )}
            <div className="mt-1 flex items-center justify-between gap-1 text-[11px] font-semibold">
              <button
                type="button"
                disabled={idx === 0}
                onClick={() => moveItem(idx, idx - 1)}
                className="rounded px-1.5 py-0.5 text-zinc-500 hover:bg-zinc-100 disabled:opacity-30 dark:hover:bg-zinc-900"
                aria-label={`Move page ${pageNum} earlier`}
              >
                ←
              </button>
              <span>P{pageNum}</span>
              <button
                type="button"
                disabled={idx === order.length - 1}
                onClick={() => moveItem(idx, idx + 1)}
                className="rounded px-1.5 py-0.5 text-zinc-500 hover:bg-zinc-100 disabled:opacity-30 dark:hover:bg-zinc-900"
                aria-label={`Move page ${pageNum} later`}
              >
                →
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
