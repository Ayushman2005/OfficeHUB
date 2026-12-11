import { useQuery } from '@tanstack/react-query';
import { api } from '@/services/api';
import type { RuntimeCapabilities, ToolDefinition } from '@/types';

export function useToolCatalog() {
  return useQuery({
    queryKey: ['system', 'tools'],
    queryFn: async () => {
      const res = await api.get<{ tools: ToolDefinition[] }>('/system/tools');
      return res.data.tools;
    },
    staleTime: 60_000,
  });
}

export function useRuntimeCapabilities() {
  return useQuery({
    queryKey: ['system', 'capabilities'],
    queryFn: async () => {
      const res = await api.get<RuntimeCapabilities>('/system/capabilities');
      return res.data;
    },
    staleTime: 60_000,
  });
}
