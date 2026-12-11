import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useToolCatalog } from '@/hooks/useCatalog';
import { useJobRunner } from '@/hooks/useJobRunner';
import { ToolWorkspace } from '@/components/ToolWorkspace';
import { Card, Skeleton } from '@/components/ui/Primitives';
import { PdfToolStudio } from '@/features/pdf/PdfToolStudio';
import { ImageToolStudio } from '@/features/image/ImageToolStudio';
import { DocumentToolStudio } from '@/features/document/DocumentToolStudio';
import { SpreadsheetToolStudio } from '@/features/spreadsheet/SpreadsheetToolStudio';
import { FilesToolStudio } from '@/features/files/FilesToolStudio';
import { MediaToolStudio } from '@/features/media/MediaToolStudio';
import { InstantProductivityPage } from '@/features/productivity/InstantProductivityTools';
import { WorkspacePage } from '@/features/productivity/WorkspacePage';
import { AIAssistantPage } from '@/features/ai/AIAssistantPage';

export function ToolRouterPage() {
  const { slug = '' } = useParams<{ slug: string }>();
  const { data: catalog = [], isLoading } = useToolCatalog();
  const runner = useJobRunner();
  const [files, setFiles] = useState<File[]>([]);

  if (isLoading) {
    return (
      <div className="mx-auto max-w-5xl space-y-4">
        <Skeleton className="h-12 w-64" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  const tool = catalog.find((t) => t.slug === slug);
  if (!tool) {
    return (
      <Card className="mx-auto max-w-xl py-12 text-center">
        <h2 className="text-lg font-semibold">Tool not found</h2>
        <p className="mt-1 text-sm text-slate-500">The requested tool slug "{slug}" does not exist.</p>
      </Card>
    );
  }

  if (tool.category === 'pdf') {
    return <PdfToolStudio tool={tool} />;
  }
  if (tool.category === 'image') {
    return <ImageToolStudio tool={tool} />;
  }
  if (tool.category === 'document') {
    return <DocumentToolStudio tool={tool} />;
  }
  if (tool.category === 'spreadsheet') {
    return <SpreadsheetToolStudio tool={tool} />;
  }
  if (tool.category === 'files') {
    return <FilesToolStudio tool={tool} />;
  }
  if (tool.category === 'media') {
    return <MediaToolStudio tool={tool} />;
  }
  if (tool.category === 'productivity') {
    if (tool.slug === 'todo-planner') return <WorkspacePage initialTab="tasks" />;
    if (tool.slug === 'notes-workspace') return <WorkspacePage initialTab="notes" />;
    if (tool.slug === 'expense-tracker') return <WorkspacePage initialTab="expenses" />;
    return <InstantProductivityPage tool={tool} />;
  }
  if (tool.category === 'ai') {
    return <AIAssistantPage />;
  }

  return (
    <ToolWorkspace
      tool={tool}
      runner={runner}
      files={files}
      setFiles={setFiles}
      onExecute={() =>
        runner.runJob({
          endpoint: `/${tool.category}/run/${tool.slug}`,
          files,
          toolName: tool.name,
        })
      }
    />
  );
}
