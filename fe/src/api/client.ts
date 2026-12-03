// Typed API client connecting Frontend to FastAPI + ChromaDB Backend

const API_BASE = '/api/v1';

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
  citations: Array<{
    id: string;
    chunkId: string;
    documentTitle: string;
    pageNumber: number;
    snippet: string;
    similarityScore: number;
  }>;
  suggestedFollowUps: string[];
  retrievalMeta?: {
    mode: string;
    executionTimeMs: number;
    chromaTextCount: number;
  };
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
    conversationHistory?: Array<{ sender: string; content: string }>;
    topK?: number;
  }) =>
    requestJson<ChatCompletionsResponse>('/chat/completions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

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
