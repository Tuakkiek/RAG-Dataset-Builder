// Typed API client connecting Frontend to FastAPI + ChromaDB Backend

import type { ChatAttachment, Citation, RelatedImage } from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, '');

export function resolveMediaUrl(url?: string): string {
  if (!url) return '';
  if (/^(https?:|blob:|data:)/i.test(url)) return url;
  if (API_BASE.startsWith('http://') || API_BASE.startsWith('https://')) {
    try {
      const origin = new URL(API_BASE).origin;
      return `${origin}${url.startsWith('/') ? url : `/${url}`}`;
    } catch {
      return url;
    }
  }
  return url;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

export interface ChatCompletionsResponse {
  requestId: string;
  answer: string;
  citations: Citation[];
  relatedImages?: RelatedImage[];
  attachments?: ChatAttachment[];
  suggestedFollowUps: string[];
  retrievalMeta?: {
    mode: string;
    executionTimeMs: number;
    chromaTextCount: number;
    chromaImageCount?: number;
    visionUsed?: boolean;
    filesCount?: number;
    imagesCount?: number;
  };
}

export interface StreamCallbacks {
  onStatus?: (text: string) => void;
  onMeta?: (meta: Omit<ChatCompletionsResponse, 'answer'>) => void;
  onDelta?: (deltaText: string) => void;
  onError?: (message: string) => void;
  onDone?: () => void;
}

async function consumeSseResponse(res: Response, callbacks: StreamCallbacks): Promise<void> {
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${res.status}: ${text}`);
  }
  const reader = res.body?.getReader();
  if (!reader) {
    throw new Error('Trình duyệt không hỗ trợ ReadableStream.');
  }

  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const dispatchBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (dataLines.length === 0) return;
    const rawData = dataLines.join('\n');
    try {
      const parsed = JSON.parse(rawData);
      if (eventName === 'status') {
        callbacks.onStatus?.(String(parsed.text || ''));
      } else if (eventName === 'meta') {
        callbacks.onMeta?.(parsed);
      } else if (eventName === 'delta') {
        if (parsed.text) callbacks.onDelta?.(String(parsed.text));
      } else if (eventName === 'error') {
        callbacks.onError?.(String(parsed.message || 'Lỗi streaming'));
      } else if (eventName === 'done') {
        callbacks.onDone?.();
      }
    } catch {
      // Ignore malformed keepalive frames
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (value) {
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() || '';
      for (const block of blocks) {
        if (block.trim()) dispatchBlock(block);
      }
    }
    if (done) {
      buffer += decoder.decode();
      if (buffer.trim()) dispatchBlock(buffer);
      break;
    }
  }
}

export const ragApi = {
  getReady: () =>
    requestJson<{
      status: string;
      database: string;
      rag_service: string;
      chroma_text_vectors: number;
      chroma_image_vectors: number;
      qwen_encoder: string;
    }>('/health/ready'),

  chatCompletion: (payload: {
    message: string;
    knowledgeScope: string;
    persona?: string;
    conversationHistory?: Array<{ sender: string; content: string }>;
    topK?: number;
  }) =>
    requestJson<ChatCompletionsResponse>('/chat/completions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  multimodalChat: async (formData: FormData): Promise<ChatCompletionsResponse> => {
    const res = await fetch(`${API_BASE}/portal/multimodal-chat`, {
      method: 'POST',
      credentials: 'include',
      body: formData,
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(`API ${res.status}: ${text}`);
    }
    return res.json() as Promise<ChatCompletionsResponse>;
  },

  streamChatCompletion: async (
    payload: {
      message: string;
      knowledgeScope: string;
      persona?: string;
      conversationHistory?: Array<{ sender: string; content: string }>;
      topK?: number;
    },
    callbacks: StreamCallbacks,
    signal?: AbortSignal,
  ): Promise<void> => {
    const res = await fetch(`${API_BASE}/chat/completions/stream`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    });
    await consumeSseResponse(res, callbacks);
  },

  streamMultimodalChat: async (
    formData: FormData,
    callbacks: StreamCallbacks,
    signal?: AbortSignal,
  ): Promise<void> => {
    const res = await fetch(`${API_BASE}/portal/multimodal-chat/stream`, {
      method: 'POST',
      credentials: 'include',
      body: formData,
      signal,
    });
    await consumeSseResponse(res, callbacks);
  },

  retrievalSearch: (payload: {
    query: string;
    topK?: number;
    knowledgeScope?: string;
    useParentContext?: boolean;
  }) =>
    requestJson<{
      query: string;
      mode: string;
      executionTimeMs: number;
      chromaTextCount: number;
      synthesizedAnswer: string;
      results: Array<{
        documentTitle: string;
        similarityScore: number;
        parentContent: string;
        inChroma: boolean;
        chunk: any;
      }>;
    }>('/retrieval/search', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getTopics: () =>
    requestJson<{
      totalDocuments: number;
      totalChunks: number;
      items: Array<{
        id: string;
        title: string;
        category: string;
        description: string;
        chunkCount: number;
        sampleQuestions: string[];
      }>;
    }>('/topics'),

  getQuizQuestions: (topic = 'ALL') =>
    requestJson<{ items: any[]; total: number }>(`/quiz/questions?topic=${encodeURIComponent(topic)}`),

  getAnalyticsOverview: () =>
    requestJson<{
      totalDocuments: number;
      totalPages: number;
      totalChunks: number;
      totalParents?: number;
      totalMathFormulas: number;
      totalTables: number;
      totalImages: number;
      chromaTextVectors?: number;
      chromaImageVectors?: number;
    }>('/analytics/overview'),

  getAnalyticsDistribution: () =>
    requestJson<{ items: any[] }>('/analytics/distribution'),

  getChunkHistogram: () =>
    requestJson<{ items: any[] }>('/analytics/chunk-size-histogram'),

  getDocuments: (params?: { q?: string; category?: string; language?: string; page?: number; limit?: number }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set('q', params.q);
    if (params?.category) sp.set('category', params.category);
    if (params?.language) sp.set('language', params.language);
    sp.set('page', String(params?.page ?? 1));
    sp.set('limit', String(params?.limit ?? 100));
    return requestJson<{ items: any[]; page: number; limit: number; total: number }>(`/documents?${sp.toString()}`);
  },

  previewDocument: (docId: string) =>
    requestJson<{
      document: any;
      markdown: string;
      markdownTruncated: boolean;
      structured: any;
    }>(`/documents/${encodeURIComponent(docId)}/preview`),

  getDocumentChunks: (docId: string, page = 1, limit = 40) =>
    requestJson<{ items: any[]; total: number; page: number; limit: number }>(
      `/documents/${encodeURIComponent(docId)}/chunks?page=${page}&limit=${limit}`,
    ),

  previewChunking: (payload: {
    documentId: string;
    strategy: string;
    maxTokens: number;
    overlapTokens: number;
    preserveMath: boolean;
    preserveTables: boolean;
  }) =>
    requestJson<{
      documentId: string;
      strategy: string;
      totalChunks: number;
      executionTimeMs: number;
      items: any[];
    }>('/chunking/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  applyChunking: (payload: {
    documentId: string;
    strategy: string;
    maxTokens: number;
    overlapTokens: number;
    preserveMath: boolean;
    preserveTables: boolean;
  }) =>
    requestJson<{ message: string; totalChunks: number; chromaStatus: string }>('/chunking/apply', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getChunks: (q = '', page = 1, limit = 30) => {
    const sp = new URLSearchParams({ q, page: String(page), limit: String(limit) });
    return requestJson<{ items: any[]; total: number; page: number; limit: number }>(`/chunks?${sp.toString()}`);
  },

  exportDownloadUrl: (kind: 'chunks-jsonl' | 'parents-jsonl' | 'stats-json') => `${API_BASE}/export/${kind}`,
};
