import { useEffect, useState } from 'react';
import { api, API_BASE_URL } from '@/services/api';

function toRelativeApiPath(urlOrPath: string): string {
  if (API_BASE_URL && urlOrPath.startsWith(API_BASE_URL)) {
    return urlOrPath.slice(API_BASE_URL.length) || '/';
  }
  return urlOrPath;
}

function parseFilenameFromDisposition(headerVal: string | undefined): string | null {
  if (!headerVal) return null;
  const utfMatch = headerVal.match(/filename\*=UTF-8''([^;]+)/i);
  if (utfMatch?.[1]) {
    try {
      return decodeURIComponent(utfMatch[1]);
    } catch {
      return utfMatch[1];
    }
  }
  const quoted = headerVal.match(/filename="([^"]+)"/i) || headerVal.match(/filename=([^;]+)/i);
  return quoted?.[1]?.trim() || null;
}

/**
 * Download an authenticated or private API file via axios (carries Bearer token + 401 refresh).
 */
export async function downloadProtectedFile(urlOrPath: string, fallbackName: string): Promise<void> {
  const path = toRelativeApiPath(urlOrPath);
  const res = await api.get<Blob>(path, { responseType: 'blob' });
  const headerName = parseFilenameFromDisposition(res.headers['content-disposition'] as string | undefined);
  const blobUrl = URL.createObjectURL(res.data);
  const link = document.createElement('a');
  link.href = blobUrl;
  link.download = headerName || fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
}

/**
 * React 19 StrictMode-safe hook for rendering protected image URLs as Blob object URLs.
 */
export function useProtectedObjectUrl(urlOrPath: string | null | undefined): string | null {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!urlOrPath) {
      setObjectUrl(null);
      return;
    }
    let active = true;
    let createdUrl: string | null = null;
    const path = toRelativeApiPath(urlOrPath);

    api
      .get<Blob>(path, { responseType: 'blob' })
      .then((res) => {
        if (!active) return;
        createdUrl = URL.createObjectURL(res.data);
        setObjectUrl(createdUrl);
      })
      .catch(() => {
        if (active) setObjectUrl(null);
      });

    return () => {
      active = false;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [urlOrPath]);

  return objectUrl;
}
