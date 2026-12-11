import { useCallback, useEffect, useRef, useState } from 'react';
import { api, API_BASE_URL, extractApiError, WS_BASE_URL } from '@/services/api';
import { useWorkspaceStore } from '@/stores/useWorkspaceStore';
import type { ProcessingJob, UploadedFileItem } from '@/types';

export interface RunJobParams {
  endpoint: string;
  files: File[];
  parameters?: Record<string, unknown>;
  toolName?: string;
}

export function useJobRunner() {
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'processing' | 'completed' | 'failed' | 'cancelled'>('idle');
  const [uploadProgress, setUploadProgress] = useState(0);
  const [jobProgress, setJobProgress] = useState(0);
  const [stageMessage, setStageMessage] = useState('');
  const [job, setJob] = useState<ProcessingJob | null>(null);
  const [uploadedFiles, setUploadedFiles] = useState<UploadedFileItem[]>([]);
  const [error, setError] = useState<string | null>(null);

  const wsRef = useRef<WebSocket | null>(null);
  const pollRef = useRef<number | null>(null);
  const pushNotification = useWorkspaceStore((s) => s.pushNotification);

  const cleanupStreams = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    if (pollRef.current) {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  useEffect(() => cleanupStreams, [cleanupStreams]);

  const attachWatchers = useCallback(
    (jobId: string, toolName?: string) => {
      cleanupStreams();

      const applyJobUpdate = (nextJob: ProcessingJob) => {
        setJob(nextJob);
        setJobProgress(nextJob.progress);
        setStageMessage(nextJob.stage_message);
        if (nextJob.status === 'completed') {
          setPhase('completed');
          cleanupStreams();
          if (toolName) pushNotification(`${toolName} finished`, 'Your output is ready to download.');
        } else if (nextJob.status === 'failed') {
          setPhase('failed');
          setError(nextJob.error_message || 'Processing failed.');
          cleanupStreams();
        } else if (nextJob.status === 'cancelled') {
          setPhase('cancelled');
          cleanupStreams();
        }
      };

      try {
        const ws = new WebSocket(`${WS_BASE_URL}/jobs/ws/${jobId}`);
        wsRef.current = ws;
        ws.onmessage = async (event) => {
          const msg = JSON.parse(event.data);
          setJobProgress(msg.progress ?? 0);
          setStageMessage(msg.stage_message ?? '');
          if (msg.status === 'completed' || msg.status === 'failed' || msg.status === 'cancelled') {
            const full = await api.get<ProcessingJob>(`/jobs/${jobId}`);
            applyJobUpdate(full.data);
          }
        };
      } catch {
        // Fallback to polling below
      }

      pollRef.current = window.setInterval(async () => {
        try {
          const res = await api.get<ProcessingJob>(`/jobs/${jobId}`);
          applyJobUpdate(res.data);
        } catch {
          // ignore transient poll error
        }
      }, 1500);
    },
    [cleanupStreams, pushNotification],
  );

  const runJob = useCallback(
    async ({ endpoint, files, parameters = {}, toolName }: RunJobParams): Promise<ProcessingJob | null> => {
      cleanupStreams();
      setError(null);
      setJob(null);
      setUploadProgress(0);
      setJobProgress(0);

      try {
        let fileIds: string[] = [];
        if (files.length > 0) {
          setPhase('uploading');
          setStageMessage(`Uploading ${files.length} file(s)...`);
          const form = new FormData();
          for (const file of files) {
            form.append('files', file);
          }
          const upRes = await api.post<UploadedFileItem[]>('/jobs/upload', form, {
            headers: { 'Content-Type': 'multipart/form-data' },
            onUploadProgress: (evt) => {
              if (evt.total) {
                setUploadProgress(Math.round((evt.loaded * 100) / evt.total));
              }
            },
          });
          setUploadedFiles(upRes.data);
          fileIds = upRes.data.map((f) => f.id);
        }

        setPhase('processing');
        setStageMessage('Running processing engine...');
        setJobProgress(15);

        const jobRes = await api.post<ProcessingJob>(endpoint, {
          file_ids: fileIds,
          parameters,
        });
        const created = jobRes.data;
        setJob(created);
        setJobProgress(created.progress);
        setStageMessage(created.stage_message);

        if (created.status === 'completed') {
          setPhase('completed');
          if (toolName) pushNotification(`${toolName} finished`, 'Your output is ready to download.');
          return created;
        }
        if (created.status === 'failed') {
          setPhase('failed');
          setError(created.error_message || 'Processing failed.');
          return created;
        }
        if (created.status === 'cancelled') {
          setPhase('cancelled');
          return created;
        }

        attachWatchers(created.id, toolName);
        return created;
      } catch (err) {
        setPhase('failed');
        setError(extractApiError(err));
        return null;
      }
    },
    [attachWatchers, cleanupStreams, pushNotification],
  );

  const cancel = useCallback(async () => {
    if (!job) return;
    try {
      const res = await api.post<ProcessingJob>(`/jobs/${job.id}/cancel`);
      setJob(res.data);
      setPhase('cancelled');
      cleanupStreams();
    } catch (err) {
      setError(extractApiError(err));
    }
  }, [cleanupStreams, job]);

  const reset = useCallback(() => {
    cleanupStreams();
    setPhase('idle');
    setUploadProgress(0);
    setJobProgress(0);
    setStageMessage('');
    setJob(null);
    setUploadedFiles([]);
    setError(null);
  }, [cleanupStreams]);

  const getDownloadUrl = (fileId: string, inline = false) =>
    `${API_BASE_URL}/jobs/files/${fileId}/download${inline ? '?inline=true' : ''}`;

  const getZipDownloadUrl = (jobId: string) => `${API_BASE_URL}/jobs/${jobId}/download-zip`;

  return {
    phase,
    uploadProgress,
    jobProgress,
    stageMessage,
    job,
    uploadedFiles,
    error,
    runJob,
    cancel,
    reset,
    getDownloadUrl,
    getZipDownloadUrl,
  };
}
