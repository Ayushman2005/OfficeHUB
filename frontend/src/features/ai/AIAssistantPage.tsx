import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useDropzone } from 'react-dropzone';
import { toast } from 'sonner';
import { Bot, FileCheck, Send, ShieldAlert, Sparkles } from 'lucide-react';
import { api, extractApiError } from '@/services/api';
import { useAuthStore } from '@/stores/useAuthStore';
import { Button } from '@/components/ui/Button';
import { OfficeHubSpinner } from '@/components/ui/LoadingScreen';
import { Badge, Card } from '@/components/ui/Primitives';
import type { UploadedFileItem } from '@/types';

interface AIStatus {
  enabled: boolean;
  configured_providers: string[];
  default_provider: string;
  user_consent_granted: boolean;
}

interface Citation {
  page: number;
  chunk_index: number;
  score: number;
  snippet: string;
}

interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
  citations?: Citation[];
}

export function AIAssistantPage() {
  const authenticated = useAuthStore((s) => s.authenticated);
  const qc = useQueryClient();

  const [tab, setTab] = useState<'rag' | 'writing'>('rag');
  const [provider, setProvider] = useState('');
  const [indexedFile, setIndexedFile] = useState<{ id: string; name: string; pages: number; chunks: number } | null>(null);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [question, setQuestion] = useState('');
  const [chatHistory, setChatHistory] = useState<ChatTurn[]>([]);
  const [busy, setBusy] = useState(false);

  const [writingTask, setWritingTask] = useState('summarize');
  const [writingInput, setWritingInput] = useState('');
  const [writingOpts, setWritingOpts] = useState('Tone: Executive / Language: English');
  const [writingOutput, setWritingOutput] = useState('');
  const [attachedFileId, setAttachedFileId] = useState<string | null>(null);

  const { data: status } = useQuery({
    queryKey: ['ai', 'status', authenticated],
    enabled: authenticated,
    queryFn: async () => (await api.get<AIStatus>('/ai/status')).data,
  });

  const { getRootProps, getInputProps } = useDropzone({
    multiple: false,
    onDrop: async (accepted) => {
      const f = accepted[0];
      if (!f) return;
      setBusy(true);
      try {
        const form = new FormData();
        form.append('files', f);
        const up = await api.post<UploadedFileItem[]>('/jobs/upload', form, {
          headers: { 'Content-Type': 'multipart/form-data' },
        });
        const fileId = up.data[0].id;
        setAttachedFileId(fileId);
        const idx = await api.post('/ai/index-document', { file_id: fileId });
        setIndexedFile({
          id: fileId,
          name: idx.data.filename,
          pages: idx.data.pages,
          chunks: idx.data.chunks_indexed,
        });
        setConversationId(null);
        setChatHistory([]);
        toast.success(`Indexed ${idx.data.chunks_indexed} chunks across ${idx.data.pages} page(s).`);
      } catch (err) {
        toast.error(extractApiError(err));
      } finally {
        setBusy(false);
      }
    },
  });

  if (!authenticated) {
    return (
      <Card className="mx-auto max-w-xl py-12 text-center space-y-4">
        <Bot className="mx-auto h-10 w-10 text-zinc-950 dark:text-white" />
        <h1 className="text-xl font-bold">Optional AI Office Assistant</h1>
        <p className="text-sm text-zinc-500">
          Sign in to chat with PDFs using page-cited RAG, summarize reports, translate documents, or analyze resumes.
        </p>
        <Link to="/auth" className="inline-flex min-h-[42px] items-center rounded-xl bg-zinc-950 px-5 py-2 text-sm font-semibold text-white hover:bg-zinc-800 dark:bg-white dark:text-zinc-950 dark:hover:bg-zinc-200">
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

  const sendRagChat = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    const q = question.trim();
    setQuestion('');
    setChatHistory((h) => [...h, { role: 'user', content: q }]);
    setBusy(true);
    try {
      const res = await api.post('/ai/rag/chat', {
        file_id: indexedFile?.id || null,
        conversation_id: conversationId,
        question: q,
        provider: provider || status?.default_provider,
      });
      setConversationId(res.data.conversation_id);
      setChatHistory((h) => [
        ...h,
        { role: 'assistant', content: res.data.answer, citations: res.data.citations },
      ]);
    } catch (err) {
      toast.error(extractApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const runWritingTask = async () => {
    setBusy(true);
    try {
      const res = await api.post('/ai/assist', {
        task: writingTask,
        content: writingInput,
        file_id: attachedFileId,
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
            <Badge tone="indigo">Optional RAG</Badge>
          </div>
          <p className="mt-1 text-sm text-zinc-500">
            Semantic chunking, vector retrieval with page citations, and document writing assistance. API keys remain strictly server-side.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 overflow-x-auto no-scrollbar">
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
          <code className="font-mono">OPENAI_API_KEY</code>). Local semantic indexing still works, and external generation activates automatically once configured.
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

      {/* Upload / Index zone */}
      <Card>
        <div
          {...getRootProps()}
          className="cursor-pointer rounded-2xl border-2 border-dashed border-zinc-300 p-5 text-center text-xs transition-colors hover:border-zinc-950 touch-manipulation dark:border-zinc-700 dark:hover:border-white"
        >
          <input {...getInputProps()} />
          {indexedFile ? (
            <div className="flex items-center justify-center gap-2 font-medium text-zinc-950 dark:text-white">
              <FileCheck className="h-4 w-4" />
              Indexed {indexedFile.name} ({indexedFile.pages} page(s), {indexedFile.chunks} semantic chunks)
            </div>
          ) : (
            <span>Drop a PDF, DOCX, XLSX, CSV, Markdown, or TXT file here to index for RAG Q&amp;A or analysis</span>
          )}
        </div>
      </Card>

      {tab === 'rag' ? (
        <Card className="space-y-4">
          <div className="max-h-96 space-y-3 overflow-y-auto pr-1">
            {chatHistory.length === 0 ? (
              <p className="py-8 text-center text-xs text-zinc-500">
                Upload a document above and ask a question to receive page-cited answers.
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
                  <div className="whitespace-pre-wrap">{turn.content}</div>
                  {turn.citations && turn.citations.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap gap-1.5 border-t border-zinc-300/40 pt-2">
                      {turn.citations.map((c, ci) => (
                        <span
                          key={ci}
                          title={c.snippet}
                          className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-0.5 text-[10px] font-semibold text-zinc-950 dark:text-white"
                        >
                          Page {c.page} ({Math.round(c.score * 100)}%)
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
              placeholder="Ask about your uploaded document..."
              className="h-11 flex-1 rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 text-base sm:h-10 sm:text-sm"
            />
            <Button type="submit" disabled={busy} className="w-full sm:w-auto">
              {busy ? <OfficeHubSpinner size="sm" /> : <Send className="h-4 w-4" />}
              Ask
            </Button>
          </form>
        </Card>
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
