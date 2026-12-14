import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useDropzone } from 'react-dropzone';
import { toast } from 'sonner';
import {
  Bot,
  FileCheck,
  HardDrive,
  History,
  Plus,
  Send,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { api, API_BASE_URL, extractApiError, getAccessToken } from '@/services/api';
import { useAuthStore } from '@/stores/useAuthStore';
import { useLoadingStore } from '@/stores/useLoadingStore';
import { Button } from '@/components/ui/Button';
import { OfficeHubSpinner } from '@/components/ui/LoadingScreen';
import { GoogleDriveModal } from '@/components/google/GoogleDriveModal';
import { Badge, Card } from '@/components/ui/Primitives';
import type { UploadedFileItem } from '@/types';

interface AIStatus {
  enabled: boolean;
  configured_providers: string[];
  default_provider: string;
  user_consent_granted: boolean;
  semantic_embeddings_available?: boolean;
}

interface Citation {
  file_id?: string;
  filename?: string;
  page: number;
  chunk_index: number;
  score: number;
  snippet: string;
}

interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
  citations?: Citation[];
  streaming?: boolean;
}

interface IndexedDoc {
  id: string;
  name: string;
  pages: number;
  chunks: number;
  ocr_pages: number;
  embedding_mode: string;
}

interface ConversationSummary {
  id: string;
  title: string;
  provider: string;
  model: string;
  source_file_id: string | null;
  created_at: string;
  updated_at?: string;
}

export function AIAssistantPage() {
  const authenticated = useAuthStore((s) => s.authenticated);
  const startLoading = useLoadingStore((s) => s.startLoading);
  const stopLoading = useLoadingStore((s) => s.stopLoading);
  const qc = useQueryClient();

  const [tab, setTab] = useState<'rag' | 'writing'>('rag');
  const [provider, setProvider] = useState('');
  const [indexedFiles, setIndexedFiles] = useState<IndexedDoc[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [question, setQuestion] = useState('');
  const [chatHistory, setChatHistory] = useState<ChatTurn[]>([]);
  const [busy, setBusy] = useState(false);

  const [writingTask, setWritingTask] = useState('summarize');
  const [writingInput, setWritingInput] = useState('');
  const [writingOpts, setWritingOpts] = useState('Tone: Executive / Language: English');
  const [writingOutput, setWritingOutput] = useState('');
  const [driveOpen, setDriveOpen] = useState(false);

  const { data: status } = useQuery({
    queryKey: ['ai', 'status', authenticated],
    enabled: authenticated,
    queryFn: async () => (await api.get<AIStatus>('/ai/status')).data,
  });

  const { data: conversations = [] } = useQuery({
    queryKey: ['ai', 'conversations', authenticated],
    enabled: authenticated,
    queryFn: async () => (await api.get<ConversationSummary[]>('/ai/conversations')).data,
  });

  const { getRootProps, getInputProps } = useDropzone({
    multiple: true,
    onDrop: async (accepted) => {
      if (!accepted.length) return;
      setBusy(true);
      try {
        const form = new FormData();
        accepted.forEach((file) => form.append('files', file));
        const up = await api.post<UploadedFileItem[]>('/jobs/upload', form, {
          headers: { 'Content-Type': 'multipart/form-data' },
        });
        const newlyIndexed: IndexedDoc[] = [];
        for (const uploaded of up.data) {
          const idx = await api.post('/ai/index-document', {
            file_id: uploaded.id,
            provider: provider || status?.default_provider || undefined,
            ocr_fallback: true,
          });
          newlyIndexed.push({
            id: uploaded.id,
            name: idx.data.filename,
            pages: idx.data.pages,
            chunks: idx.data.chunks_indexed,
            ocr_pages: idx.data.ocr_pages ?? 0,
            embedding_mode: idx.data.embedding_mode ?? 'local-hash',
          });
        }
        setIndexedFiles((prev) => {
          const existingIds = new Set(newlyIndexed.map((d) => d.id));
          return [...prev.filter((d) => !existingIds.has(d.id)), ...newlyIndexed];
        });
        toast.success(
          newlyIndexed.length === 1
            ? `Indexed ${newlyIndexed[0].chunks} chunks across ${newlyIndexed[0].pages} page(s).`
            : `Indexed ${newlyIndexed.length} documents for multi-doc RAG.`,
        );
      } catch (err) {
        toast.error(extractApiError(err));
      } finally {
        setBusy(false);
      }
    },
  });

  if (!authenticated) {
    return (
      <Card className="mx-auto max-w-xl space-y-4 py-12 text-center">
        <Bot className="mx-auto h-10 w-10 text-zinc-950 dark:text-white" />
        <h1 className="text-xl font-bold">Optional AI Office Assistant</h1>
        <p className="text-sm text-zinc-500">
          Sign in to chat across PDFs, slides, and scans using hybrid RAG citations, summarize reports, translate documents, or analyze resumes.
        </p>
        <Link
          to="/auth"
          className="inline-flex min-h-[42px] items-center rounded-xl bg-zinc-950 px-5 py-2 text-sm font-semibold text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200"
        >
          Sign In
        </Link>
      </Card>
    );
  }

  const grantConsent = async () => {
    try {
      await api.post('/ai/consent', { granted: true });
      qc.invalidateQueries({ queryKey: ['ai', 'status'] });
      toast.success('AI document consent saved.');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const revokeConsent = async () => {
    try {
      await api.post('/ai/consent', { granted: false });
      qc.invalidateQueries({ queryKey: ['ai', 'status'] });
      toast.success('AI consent revoked.');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const loadConversation = async (id: string) => {
    try {
      const res = await api.get(`/ai/conversations/${id}`);
      setConversationId(res.data.id);
      setChatHistory(
        (res.data.messages || []).map((m: { role: 'user' | 'assistant'; content: string; citations?: Citation[] }) => ({
          role: m.role,
          content: m.content,
          citations: m.citations || [],
        })),
      );
      setTab('rag');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const removeConversation = async (id: string) => {
    try {
      await api.delete(`/ai/conversations/${id}`);
      if (conversationId === id) {
        setConversationId(null);
        setChatHistory([]);
      }
      qc.invalidateQueries({ queryKey: ['ai', 'conversations'] });
      toast.success('Conversation deleted.');
    } catch (err) {
      toast.error(extractApiError(err));
    }
  };

  const startNewChat = () => {
    setConversationId(null);
    setChatHistory([]);
  };

  const sendRagChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim() || busy) return;
    const q = question.trim();
    setQuestion('');
    setChatHistory((h) => [
      ...h,
      { role: 'user', content: q },
      { role: 'assistant', content: '', citations: [], streaming: true },
    ]);
    setBusy(true);
    startLoading('Streaming AI response...');
    try {
      const token = getAccessToken();
      const resp = await fetch(`${API_BASE_URL}/ai/rag/chat/stream`, {
        method: 'POST',
        credentials: 'include',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          file_id: indexedFiles[0]?.id || null,
          file_ids: indexedFiles.map((f) => f.id),
          conversation_id: conversationId,
          question: q,
          provider: provider || status?.default_provider || null,
        }),
      });

      if (!resp.ok || !resp.body) {
        let message = 'AI request failed';
        try {
          const errJson = await resp.json();
          message = errJson?.error?.message || errJson?.detail || message;
        } catch {
          // ignore non-json body
        }
        throw new Error(message);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let streamError: string | null = null;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';

        for (const rawEvent of events) {
          let eventType = 'message';
          let dataLine = '';
          for (const line of rawEvent.split('\n')) {
            if (line.startsWith('event:')) eventType = line.slice(6).trim();
            else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
          }
          if (!dataLine) continue;
          const parsed = JSON.parse(dataLine);

          if (eventType === 'meta') {
            if (parsed.conversation_id) setConversationId(parsed.conversation_id);
            setChatHistory((h) =>
              h.map((turn, idx) =>
                idx === h.length - 1 ? { ...turn, citations: parsed.citations || [] } : turn,
              ),
            );
          } else if (eventType === 'delta' && parsed.text) {
            setChatHistory((h) =>
              h.map((turn, idx) =>
                idx === h.length - 1 ? { ...turn, content: turn.content + parsed.text } : turn,
              ),
            );
          } else if (eventType === 'done') {
            if (parsed.conversation_id) setConversationId(parsed.conversation_id);
            setChatHistory((h) =>
              h.map((turn, idx) =>
                idx === h.length - 1
                  ? {
                      role: 'assistant',
                      content: parsed.answer ?? turn.content,
                      citations: parsed.citations || turn.citations || [],
                      streaming: false,
                    }
                  : turn,
              ),
            );
          } else if (eventType === 'error') {
            streamError = parsed.message || 'AI provider error';
          }
        }
      }

      if (streamError) {
        throw new Error(streamError);
      }
      qc.invalidateQueries({ queryKey: ['ai', 'conversations'] });
    } catch (err) {
      setChatHistory((h) => {
        const last = h[h.length - 1];
        if (last?.role === 'assistant' && !last.content) {
          return h.slice(0, -1);
        }
        return h.map((turn, idx) => (idx === h.length - 1 ? { ...turn, streaming: false } : turn));
      });
      toast.error(err instanceof Error ? err.message : extractApiError(err));
    } finally {
      stopLoading();
      setBusy(false);
    }
  };

  const runWritingTask = async () => {
    setBusy(true);
    try {
      const res = await api.post('/ai/assist', {
        task: writingTask,
        content: writingInput,
        file_id: indexedFiles[0]?.id || null,
        options: { instruction: writingOpts },
        provider: provider || status?.default_provider,
      });
      setWritingOutput(res.data.output);
    } catch (err) {
      toast.error(extractApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-5 sm:space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between sm:gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight sm:text-2xl">AI Office Assistant</h1>
            <Badge tone="indigo">Hybrid RAG</Badge>
            {status?.semantic_embeddings_available && <Badge>Semantic Vectors</Badge>}
          </div>
          <p className="mt-1 text-sm text-zinc-500">
            Multi-document hybrid RAG with OCR fallback, live streaming citations, and writing assistance. API keys remain strictly server-side.
          </p>
        </div>

        <div className="no-scrollbar flex flex-wrap items-center gap-2 overflow-x-auto">
          <select
            value={provider || status?.default_provider || 'gemini'}
            onChange={(e) => setProvider(e.target.value)}
            className="h-10 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 text-xs font-medium"
          >
            <option value="gemini">Gemini</option>
            <option value="groq">Groq</option>
            <option value="openai">OpenAI Compatible</option>
          </select>
          <Button size="sm" variant={tab === 'rag' ? 'primary' : 'secondary'} onClick={() => setTab('rag')} className="shrink-0">
            Document RAG Chat
          </Button>
          <Button size="sm" variant={tab === 'writing' ? 'primary' : 'secondary'} onClick={() => setTab('writing')} className="shrink-0">
            Writing &amp; Analysis
          </Button>
        </div>
      </div>

      {/* Provider readiness notice */}
      {status && status.configured_providers.length === 0 && (
        <Card className="border-zinc-300 bg-zinc-100 text-xs text-zinc-900 dark:border-zinc-700 dark:bg-zinc-900 dark:text-zinc-200">
          No external LLM API keys are configured in <code className="font-mono">.env</code> yet (
          <code className="font-mono">GEMINI_API_KEY</code>, <code className="font-mono">GROQ_API_KEY</code>, or{' '}
          <code className="font-mono">OPENAI_API_KEY</code>). Local semantic + OCR indexing still works, and streaming generation activates automatically once configured.
        </Card>
      )}

      {/* Explicit Consent Gate */}
      {status && !status.user_consent_granted ? (
        <Card className="border-zinc-950/30 bg-zinc-100 dark:border-white/30 dark:bg-zinc-900">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-start gap-3">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-zinc-950 dark:text-white" />
              <div className="text-xs">
                <div className="font-semibold text-zinc-950 dark:text-white">Explicit AI Privacy Consent Required</div>
                <p className="mt-0.5 text-zinc-600 dark:text-zinc-300">
                  By enabling AI assistance, relevant document excerpts and prompts are sent to your selected server-configured provider. You may revoke consent anytime.
                </p>
              </div>
            </div>
            <Button size="sm" onClick={grantConsent}>
              I Consent — Enable AI
            </Button>
          </div>
        </Card>
      ) : (
        status && (
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-500">
            <span className="font-medium text-zinc-950 dark:text-white">✓ External AI processing consent granted</span>
            <button type="button" onClick={revokeConsent} className="font-medium text-zinc-700 hover:underline dark:text-zinc-300">
              Revoke AI Consent
            </button>
          </div>
        )
      )}

      {/* Multi-file Upload / Index zone */}
      <Card className="space-y-3">
        <div
          {...getRootProps()}
          className="cursor-pointer rounded-2xl border-2 border-dashed border-zinc-300 p-5 text-center text-xs transition-colors hover:border-zinc-950 touch-manipulation dark:border-zinc-700 dark:hover:border-white"
        >
          <input {...getInputProps()} />
          <span>
            Drop one or more PDFs, scanned images (OCR), PPTX, DOCX, XLSX, CSV, Markdown, or TXT files to index for RAG Q&amp;A
          </span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] text-zinc-500">Index Google Docs, Sheets, Slides, or PDFs directly:</span>
          <Button type="button" size="sm" variant="secondary" onClick={() => setDriveOpen(true)}>
            <HardDrive className="h-3.5 w-3.5" />
            Import from Google Drive
          </Button>
        </div>

        <GoogleDriveModal
          open={driveOpen}
          onClose={() => setDriveOpen(false)}
          multiple
          onImportComplete={async (_browserFiles, uploadedRecords) => {
            if (!uploadedRecords.length) return;
            setBusy(true);
            try {
              const newlyIndexed: IndexedDoc[] = [];
              for (const rec of uploadedRecords) {
                const idx = await api.post('/ai/index-document', {
                  file_id: rec.id,
                  provider: provider || status?.default_provider || undefined,
                  ocr_fallback: true,
                });
                newlyIndexed.push({
                  id: rec.id,
                  name: idx.data.filename,
                  pages: idx.data.pages,
                  chunks: idx.data.chunks_indexed,
                  ocr_pages: idx.data.ocr_pages ?? 0,
                  embedding_mode: idx.data.embedding_mode ?? 'local-hash',
                });
              }
              setIndexedFiles((prev) => {
                const existingIds = new Set(newlyIndexed.map((d) => d.id));
                return [...prev.filter((d) => !existingIds.has(d.id)), ...newlyIndexed];
              });
              toast.success(`Indexed ${newlyIndexed.length} Google Drive file(s) for RAG.`);
            } catch (err) {
              toast.error(extractApiError(err));
            } finally {
              setBusy(false);
            }
          }}
        />

        {indexedFiles.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {indexedFiles.map((doc) => (
              <div
                key={doc.id}
                className="flex max-w-full items-center gap-2 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] px-3 py-1.5 text-xs"
              >
                <FileCheck className="h-3.5 w-3.5 shrink-0" />
                <span className="max-w-[160px] truncate font-medium sm:max-w-[220px]">{doc.name}</span>
                <span className="text-[11px] text-zinc-500">
                  {doc.pages}p · {doc.chunks} chunks
                </span>
                {doc.ocr_pages > 0 && <Badge>OCR</Badge>}
                {doc.embedding_mode !== 'local-hash' && <Badge>Semantic</Badge>}
                <button
                  type="button"
                  onClick={() => setIndexedFiles((prev) => prev.filter((item) => item.id !== doc.id))}
                  className="ml-1 rounded p-0.5 text-zinc-400 hover:text-zinc-950 dark:hover:text-white"
                  aria-label={`Remove ${doc.name}`}
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}
      </Card>

      {tab === 'rag' ? (
        <div className="grid gap-4 lg:grid-cols-[240px_1fr]">
          {/* Recent Conversations */}
          <Card className="space-y-3 p-3.5 sm:p-4">
            <div className="flex items-center justify-between">
              <span className="flex items-center gap-1.5 text-xs font-semibold">
                <History className="h-3.5 w-3.5" />
                Sessions
              </span>
              <button
                type="button"
                onClick={startNewChat}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border-subtle)] px-2 py-1 text-[11px] font-medium hover:border-zinc-950 dark:hover:border-white"
              >
                <Plus className="h-3 w-3" />
                New
              </button>
            </div>
            <div className="max-h-52 space-y-1.5 overflow-y-auto lg:max-h-96">
              {conversations.length === 0 ? (
                <p className="py-4 text-center text-[11px] text-zinc-500">No saved conversations yet.</p>
              ) : (
                conversations.map((c) => (
                  <div
                    key={c.id}
                    className={`group flex items-center justify-between gap-1.5 rounded-xl px-2.5 py-2 text-xs transition-colors ${
                      conversationId === c.id
                        ? 'bg-zinc-950 text-white dark:bg-white dark:text-zinc-950'
                        : 'hover:bg-[var(--bg-muted)]'
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => loadConversation(c.id)}
                      className="min-w-0 flex-1 truncate text-left font-medium"
                      title={c.title}
                    >
                      {c.title}
                    </button>
                    <button
                      type="button"
                      onClick={() => removeConversation(c.id)}
                      className="shrink-0 opacity-60 hover:opacity-100"
                      aria-label="Delete conversation"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))
              )}
            </div>
          </Card>

          <Card className="space-y-4">
            <div className="max-h-96 space-y-3 overflow-y-auto pr-1">
              {chatHistory.length === 0 ? (
                <p className="py-8 text-center text-xs text-zinc-500">
                  Upload one or more documents above and ask a question to stream page-cited answers.
                </p>
              ) : (
                chatHistory.map((turn, idx) => (
                  <div
                    key={idx}
                    className={`rounded-2xl p-3.5 text-sm ${
                      turn.role === 'user'
                        ? 'ml-4 bg-zinc-950 text-white sm:ml-8 dark:bg-white dark:text-zinc-950'
                        : 'mr-4 bg-[var(--bg-muted)] text-zinc-950 sm:mr-8 dark:text-zinc-100'
                    }`}
                  >
                    <div className="whitespace-pre-wrap">
                      {turn.content || (turn.streaming ? 'Thinking...' : '')}
                    </div>
                    {turn.citations && turn.citations.length > 0 && (
                      <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-zinc-300/40 pt-2">
                        {turn.citations.map((c, ci) => (
                          <span
                            key={ci}
                            title={c.snippet}
                            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-[10px] font-semibold text-zinc-950 dark:text-white"
                          >
                            {indexedFiles.length > 1 && c.filename ? `${c.filename} · ` : ''}Page {c.page} ({Math.round(c.score * 100)}%)
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            <form onSubmit={sendRagChat} className="flex flex-col gap-2 sm:flex-row">
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask across your uploaded documents..."
                className="h-11 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-10 sm:text-sm"
              />
              <Button type="submit" disabled={busy} className="w-full sm:w-auto">
                {busy ? <OfficeHubSpinner size="sm" /> : <Send className="h-4 w-4" />}
                Ask
              </Button>
            </form>
          </Card>
        </div>
      ) : (
        <Card className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium">AI Task</label>
              <select
                value={writingTask}
                onChange={(e) => setWritingTask(e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              >
                <option value="summarize">PDF / Document Summarizer</option>
                <option value="grammar">Grammar Correction</option>
                <option value="rewrite">Text Rewriting</option>
                <option value="email_writer">Email Writer</option>
                <option value="meeting_notes">Meeting Notes Generator</option>
                <option value="translate">Document Translator</option>
                <option value="resume_analyzer">Resume Analyzer</option>
                <option value="cover_letter">Cover Letter Generator</option>
                <option value="spreadsheet_insights">Spreadsheet Insights</option>
                <option value="keywords">Keyword Extractor</option>
                <option value="classify">Document Classification</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium">Parameters / Target Language / Role</label>
              <input
                value={writingOpts}
                onChange={(e) => setWritingOpts(e.target.value)}
                className="h-10 w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-sm"
              />
            </div>
          </div>

          <textarea
            rows={6}
            value={writingInput}
            onChange={(e) => setWritingInput(e.target.value)}
            placeholder="Paste text here (or use the indexed/attached document above)..."
            className="w-full rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-sm"
          />

          <Button onClick={runWritingTask} disabled={busy}>
            {busy ? <OfficeHubSpinner size="sm" /> : <Sparkles className="h-4 w-4" />}
            Run AI Task
          </Button>

          {writingOutput && (
            <div className="whitespace-pre-wrap rounded-2xl border border-[var(--border-subtle)] bg-[var(--bg-muted)] p-4 text-sm">
              {writingOutput}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
