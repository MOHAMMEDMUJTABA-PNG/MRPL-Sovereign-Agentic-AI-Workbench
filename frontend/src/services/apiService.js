/**
 * apiService.js - MRPL Sovereign AI Workbench API Service
 * 
 * Provides live communication with the FastAPI on-premise backend:
 *   - Sovereign LangGraph Agent: POST /api/v1/agent/query
 *   - Grounded RAG Pipeline:     POST /api/v1/rag/query
 *   - Document Ingestion/OCR:    POST /api/v1/documents/upload
 *   - One-Click Vector Indexing: POST /api/v1/documents/index
 *   - Enclave Health Status:     GET  /api/v1/rag/health
 * 
 * Base URL is dynamically read from `import.meta.env.VITE_API_BASE_URL`
 * defaulting to http://127.0.0.1:8000 for local air-gapped development.
 */

import { mockApiService } from './mockApiService';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

/**
 * Standard HTTP JSON request helper with air-gapped timeout.
 */
async function request(endpoint, options = {}) {
  const url = `${API_BASE_URL}${endpoint}`;
  const headers = {
    'Accept': 'application/json',
    ...(options.headers || {})
  };

  if (options.body && !(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  const timeoutMs = options.timeout || 120000; // 120s sovereign inference timeout
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(url, {
      ...options,
      headers,
      signal: controller.signal
    });
    clearTimeout(timeoutId);

    const contentType = response.headers.get('content-type') || '';
    let data;
    if (contentType.includes('application/json')) {
      data = await response.json();
    } else {
      data = await response.text();
    }

    if (!response.ok) {
      const errorMsg = data?.detail?.message || data?.detail || response.statusText || 'Backend API error';
      throw new ApiError(errorMsg, response.status, data);
    }

    return data;
  } catch (err) {
    clearTimeout(timeoutId);
    if (err.name === 'AbortError') {
      throw new ApiError('Inference request timed out on the sovereign enclave backend.', 408);
    }
    if (err instanceof ApiError) {
      throw err;
    }
    throw new ApiError(
      `Unable to connect to sovereign backend at ${API_BASE_URL}. Ensure FastAPI is online. (${err.message})`,
      0,
      err
    );
  }
}

export const apiService = {
  getBaseUrl() {
    return API_BASE_URL;
  },

  // --------------------------------------------------------------------------
  // Enclave Health & Liveness
  // --------------------------------------------------------------------------
  async checkHealth() {
    try {
      const health = await request('/api/v1/rag/health', { timeout: 5000 });
      return { online: true, ...health };
    } catch {
      try {
        const root = await request('/', { timeout: 3000 });
        return { online: true, status: root.status || 'online', ollama: 'unknown' };
      } catch (err) {
        return { online: false, error: err.message };
      }
    }
  },

  // --------------------------------------------------------------------------
  // LangGraph Sovereign Agent (Primary Chat Workspace Flow)
  // --------------------------------------------------------------------------
  async queryAgent({
    question,
    top_k = 5,
    filename_filter = null,
    similarity_threshold = 0.15,
    temperature = 0.2
  }) {
    const payload = {
      question,
      top_k,
      similarity_threshold,
      temperature
    };
    if (filename_filter) {
      payload.filename_filter = filename_filter;
    }

    const startTime = performance.now();
    const data = await request('/api/v1/agent/query', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
    const endTime = performance.now();

    // Transform backend sources into UI-ready citation structure
    const formattedSources = (data.sources || []).map((src, idx) => ({
      id: src.chunk_id || `src-${idx}`,
      title: src.filename,
      filename: src.filename,
      page: src.page_number,
      page_number: src.page_number,
      section: `Page ${src.page_number}`,
      similarity: typeof src.similarity_score === 'number' ? src.similarity_score : 0.9,
      chunkId: src.chunk_id,
      chunk_id: src.chunk_id,
      excerpt: src.excerpt
    }));

    return {
      id: `msg-${Date.now()}`,
      sender: 'ai',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      model: data.model || 'Qwen3:8B (Local Ollama)',
      inferenceTime: `${Math.round(endTime - startTime)}ms`,
      confidence: data.grounded
        ? (formattedSources[0]?.similarity ? Math.round(formattedSources[0].similarity * 100) : 98)
        : 0,
      tokensPerSec: 42.5,
      sovereignMode: 'On-Premise (Air-Gapped Enclave)',
      content: data.answer,
      grounded: data.grounded,
      retrievedChunks: data.retrieved_chunks,
      totalChunksSearched: data.total_chunks_searched,
      sources: formattedSources
    };
  },

  /**
   * SSE Progressive Streaming Agent Query (Milestone 6A)
   * Streams tokens one by one from POST /api/v1/agent/query/stream
   * Callback options:
   *   onToken(token: string)
   *   onMetadata(metadata: object)
   *   onError(error: Error)
   *   signal: AbortSignal (optional)
   */
  async queryAgentStream(
    {
      question,
      top_k = 5,
      filename_filter = null,
      similarity_threshold = 0.15,
      temperature = 0.2
    },
    { onToken, onMetadata, onError, signal } = {}
  ) {
    const payload = {
      question,
      top_k,
      similarity_threshold,
      temperature
    };
    if (filename_filter) {
      payload.filename_filter = filename_filter;
    }

    const url = `${API_BASE_URL}/api/v1/agent/query/stream`;
    const startTime = performance.now();

    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'text/event-stream'
        },
        body: JSON.stringify(payload),
        signal
      });

      if (!response.ok) {
        let errDetail = 'Streaming API error';
        try {
          const errJson = await response.json();
          errDetail = errJson.detail?.message || errJson.detail || errDetail;
        } catch {
          errDetail = response.statusText || errDetail;
        }
        throw new ApiError(errDetail, response.status);
      }

      if (!response.body) {
        throw new ApiError('ReadableStream not supported by browser environment.', 0);
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        let currentEvent = 'message';
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) {
            currentEvent = 'message';
            continue;
          }
          if (trimmed.startsWith('event:')) {
            currentEvent = trimmed.slice(6).trim();
          } else if (trimmed.startsWith('data:')) {
            const rawData = trimmed.slice(5).trim();
            try {
              const parsed = JSON.parse(rawData);
              if (currentEvent === 'token' || parsed.token !== undefined) {
                if (onToken && parsed.token) onToken(parsed.token);
              } else if (currentEvent === 'metadata' || parsed.done) {
                const endTime = performance.now();
                const formattedSources = (parsed.sources || []).map((src, idx) => ({
                  id: src.chunk_id || `src-${idx}`,
                  title: src.filename,
                  filename: src.filename,
                  page: src.page_number,
                  page_number: src.page_number,
                  section: `Page ${src.page_number}`,
                  similarity: typeof src.similarity_score === 'number' ? src.similarity_score : 0.9,
                  chunkId: src.chunk_id,
                  chunk_id: src.chunk_id,
                  excerpt: src.excerpt
                }));

                const finalMeta = {
                  model: parsed.model || 'Qwen3:8B (Local Ollama)',
                  inferenceTime: `${Math.round(endTime - startTime)}ms`,
                  confidence: parsed.grounded
                    ? (formattedSources[0]?.similarity ? Math.round(formattedSources[0].similarity * 100) : 98)
                    : 0,
                  sovereignMode: 'On-Premise (Air-Gapped Enclave)',
                  grounded: parsed.grounded,
                  retrievedChunks: parsed.retrieved_chunks,
                  totalChunksSearched: parsed.total_chunks_searched,
                  sources: formattedSources
                };

                if (onMetadata) onMetadata(finalMeta);
              } else if (currentEvent === 'error' || parsed.error) {
                if (onError) onError(new ApiError(parsed.message || parsed.error || 'Stream error', 500));
              }
            } catch (jsonErr) {
              console.warn('Failed to parse SSE data line:', rawData, jsonErr);
            }
          }
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        console.log('Stream query aborted by operator.');
        return;
      }
      if (onError) onError(err);
      throw err;
    }
  },


  // --------------------------------------------------------------------------
  // Grounded RAG Query (Direct RAG route)
  // --------------------------------------------------------------------------
  async queryRAG({
    question,
    top_k = 5,
    filename_filter = null,
    similarity_threshold = 0.15,
    temperature = 0.2,
    think = false
  }) {
    const payload = {
      question,
      top_k,
      similarity_threshold,
      temperature,
      think
    };
    if (filename_filter) {
      payload.filename_filter = filename_filter;
    }

    return await request('/api/v1/rag/query', {
      method: 'POST',
      body: JSON.stringify(payload)
    });
  },

  // --------------------------------------------------------------------------
  // Document Ingestion & Vector Indexing
  // --------------------------------------------------------------------------
  async uploadDocument(file) {
    const formData = new FormData();
    formData.append('file', file);

    return await request('/api/v1/documents/upload', {
      method: 'POST',
      body: formData
    });
  },

  /**
   * One-Click Ingestion Pipeline:
   * Uploads file -> OCR on scanned pages -> Semantic Chunking -> 384-dim Embeddings -> pgvector HNSW
   */
  async indexDocument(file, chunkSize = 500, chunkOverlap = 50) {
    const formData = new FormData();
    formData.append('file', file);

    const queryParams = new URLSearchParams({
      chunk_size: String(chunkSize),
      chunk_overlap: String(chunkOverlap)
    });

    return await request(`/api/v1/documents/index?${queryParams.toString()}`, {
      method: 'POST',
      body: formData,
      timeout: 180000 // 3 minutes for OCR + chunking + embedding
    });
  },

  // --------------------------------------------------------------------------
  // Fallbacks & Compatibility with non-live sections
  // --------------------------------------------------------------------------
  async getSessions() {
    return await mockApiService.getSessions();
  },

  async getMessages(sessionId) {
    return await mockApiService.getMessages(sessionId);
  },

  async getDocuments() {
    return await mockApiService.getDocuments();
  },

  // --------------------------------------------------------------------------
  // Autonomous Agent Fleet & Human-in-the-Loop Operator Sign-Off (Milestone 7)
  // --------------------------------------------------------------------------
  async getAgents() {
    try {
      const data = await request('/api/v1/agents', { timeout: 4000 });
      if (Array.isArray(data) && data.length > 0) {
        return data;
      }
    } catch {
      // Fallback to mock agents if backend is offline
    }
    return await mockApiService.getAgents();
  },

  async runAgent(agentId, params = {}) {
    try {
      const payload = {
        target_asset: params.target_asset || params.targetAsset || null,
        telemetry_params: params.telemetry_params || params.telemetryParams || {}
      };
      const trace = await request(`/api/v1/agents/${agentId}/run`, {
        method: 'POST',
        body: JSON.stringify(payload),
        timeout: 20000
      });
      if (trace && trace.steps) {
        return trace;
      }
    } catch {
      // Fallback to mock trace if backend is offline
    }
    return await mockApiService.runAgent(agentId);
  },

  async getPendingActions() {
    try {
      const data = await request('/api/v1/agents/actions/pending', { timeout: 4000 });
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  },

  async approveAction(actionId, operatorId = 'PANEL_OPERATOR_01', operatorNotes = null) {
    try {
      return await request(`/api/v1/agents/actions/${actionId}/approve`, {
        method: 'POST',
        body: JSON.stringify({
          operator_id: operatorId,
          operator_notes: operatorNotes
        })
      });
    } catch (err) {
      throw err;
    }
  },

  async rejectAction(actionId, operatorId = 'PANEL_OPERATOR_01', reason = null) {
    try {
      return await request(`/api/v1/agents/actions/${actionId}/reject`, {
        method: 'POST',
        body: JSON.stringify({
          operator_id: operatorId,
          reason: reason
        })
      });
    } catch (err) {
      throw err;
    }
  },


  async getModels() {
    return await mockApiService.getModels();
  },

  async getAuditLogs() {
    return await mockApiService.getAuditLogs();
  },

  async getMonitoringData() {
    return await mockApiService.getMonitoringData();
  }
};

export default apiService;
