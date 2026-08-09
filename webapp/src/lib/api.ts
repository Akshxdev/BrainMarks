// BrainMarks API client — talks to the local backend (default :8008).
// Remote mode (P2-G1/G2): VITE_API_BASE at build, else localStorage
// "brainmarks.apiBase" (set via Admin), else localhost. If a token is stored
// in "brainmarks.token", every request carries `Authorization: Bearer <token>`.
import type { components } from "./api.generated"

export const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) ??
  (localStorage.getItem("brainmarks.apiBase") as string | null) ??
  "http://127.0.0.1:8008"

export function setApiToken(token: string | null) {
  if (token) localStorage.setItem("brainmarks.token", token)
  else localStorage.removeItem("brainmarks.token")
}

export function getApiToken(): string | null {
  return localStorage.getItem("brainmarks.token")
}

export function authHeaders(): HeadersInit {
  const token = getApiToken()
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function bmFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { ...authHeaders(), ...(init?.headers ?? {}) },
  })
}

export type Schemas = components["schemas"]
export type CreateBookmarkPayload = Schemas["CreateBookmarkRequest"]
export type UpdateConfigPayload = Schemas["UpdateConfigRequest"]
export type SearchPayload = Schemas["SearchRequest"]
export type SearchFilters = Schemas["SearchFilters"]

export type Health = {
  status: string
  version: string
  privacy_mode: string
  provider?: string
  llm_model: string
  embedding_model: string
  llm_base_url: string
  embedding_ready?: boolean
}

export type Bookmark = {
  id: string
  url: string
  title?: string | null
  description?: string | null
  folder_path?: string | null
  source_type?: string | null
  status: string
  http_status?: number | null
  tags?: string[] | null
  is_scanned?: boolean | null
  archived_at?: string | null
  created_at?: string
  source?: {
    raw_html?: string
    extracted_text?: string
    char_count?: number
    is_truncated?: boolean
  } | null
}

export type McpServerConfig = {
  name: string
  command?: string | null
  args?: string[]
  url?: string | null
  auth_token?: string | null
  enabled: boolean
}

export type AdminConfig = {
  llm_provider: string
  llm_base_url: string
  llm_api_key: string
  llm_model: string
  embedding_provider: string
  embedding_model: string
  embedding_base_url?: string | null
  embedding_api_key?: string | null
  tagger_model?: string | null
  tagger_base_url?: string | null
  tagging_enabled: boolean
  memory_enabled: boolean
  memory_backend: string
  mem0_installed?: boolean
  cognee_enabled: boolean
  cognee_installed?: boolean
  mcp_http_enabled: boolean
  mcp_http_port: number
  mcp_servers?: McpServerConfig[]
  backend_url?: string
  tool_policies?: Record<string, string>
  dead_link_probe_enabled: boolean
  dead_link_probe_interval_hours: number
  digest_enabled: boolean
  digest_topics?: string[]
  digest_interval_hours: number
  privacy_mode: string
  langfuse_host?: string | null
  langfuse_public_key?: string | null
  langfuse_secret_key?: string | null
  langfuse_installed?: boolean
  cache_embedding?: boolean
  cache_retrieval?: boolean
  cache_answer?: boolean
  cache_answer_ttl_hours?: number
  cache_live_tools?: boolean
  cache_live_tools_ttl_hours?: number
  eval_agent_metrics?: boolean
  eval_rag_metrics?: boolean
  eval_llm_judge?: boolean
  eval_live_sampling?: string
  port?: number
  host?: string
  data_dir?: string
}

export type SearchChunk = {
  id: string
  text: string
  bookmark_id?: string | null
  chunk_index?: number | null
  title?: string | null
  url?: string | null
  score?: number | null
}

export type CategoryInfo = { name: string; count: number }
export type CategoryList = {
  enabled: boolean
  categories: CategoryInfo[]
  uncategorized: number
}

export type RetagStatus = {
  status: string
  total?: number
  current?: number
  moved?: number
  error?: string | null
}

export async function getCategories(): Promise<CategoryList> {
  const r = await bmFetch(`/api/categories`)
  if (!r.ok) throw new Error(`categories ${r.status}`)
  return r.json()
}

export async function suggestCategories(): Promise<string[]> {
  const r = await bmFetch(`/api/categories/suggest`, { method: "POST" })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `suggest categories ${r.status}`)
  }
  const data = await r.json()
  return data.suggested ?? []
}

export async function saveCategories(categories: string[]): Promise<string[]> {
  const r = await bmFetch(`/api/categories`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ categories }),
  })
  if (!r.ok) throw new Error(`save categories ${r.status}`)
  const data = await r.json()
  return data.categories ?? []
}

export async function renameCategory(oldName: string, newName: string): Promise<void> {
  const r = await bmFetch(`/api/categories/${encodeURIComponent(oldName)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name: newName }),
  })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `rename category ${r.status}`)
  }
}

export async function mergeCategories(source: string, target: string): Promise<void> {
  const r = await bmFetch(`/api/categories/merge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source, target }),
  })
  if (!r.ok) throw new Error(`merge categories ${r.status}`)
}

export async function deleteCategory(name: string): Promise<{ moved_to_uncategorized: number }> {
  const r = await bmFetch(`/api/categories/${encodeURIComponent(name)}`, { method: "DELETE" })
  if (!r.ok) throw new Error(`delete category ${r.status}`)
  return r.json()
}

export async function retagAllSources(): Promise<{ status: string }> {
  const r = await bmFetch(`/api/categories/retag`, { method: "POST" })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `retag ${r.status}`)
  }
  return r.json()
}

export async function getRetagStatus(): Promise<RetagStatus> {
  const r = await bmFetch(`/api/categories/status`)
  if (!r.ok) throw new Error(`retag status ${r.status}`)
  return r.json()
}

export async function setBookmarkCategory(id: string, category: string): Promise<Bookmark> {
  const r = await bmFetch(`/api/bookmarks/${id}/category`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ category }),
  })
  if (!r.ok) throw new Error(`set category ${r.status}`)
  return r.json()
}

export async function getHealth(): Promise<Health> {
  const r = await bmFetch(`/health`)
  if (!r.ok) throw new Error(`health ${r.status}`)
  return r.json()
}

export async function getAdminConfig(): Promise<AdminConfig> {
  const r = await bmFetch(`/api/admin/config`)
  if (!r.ok) throw new Error(`admin config ${r.status}`)
  return r.json()
}

export type ModelStatus = {
  provider: string
  model: string
  kind: string
  ready: boolean | null
  installed_models: string[] | null
  tools_capable?: boolean | null
  message: string
}

export async function getModelStatus(opts?: { provider?: string; model?: string; baseUrl?: string }): Promise<ModelStatus> {
  const q = new URLSearchParams()
  if (opts?.provider) q.set("provider", opts.provider)
  if (opts?.model) q.set("model", opts.model)
  if (opts?.baseUrl) q.set("base_url", opts.baseUrl)
  const qs = q.toString()
  const r = await bmFetch(`/api/admin/model-status${qs ? `?${qs}` : ""}`)
  if (!r.ok) throw new Error(`model status ${r.status}`)
  return r.json()
}

export async function pullOllamaModel(model: string, baseUrl?: string): Promise<ReadableStream<{ status: string; percent: number | null }>> {
  const q = new URLSearchParams()
  q.set("model", model)
  if (baseUrl) q.set("base_url", baseUrl)
  const r = await bmFetch(`/api/admin/models/pull?${q.toString()}`, { method: "POST" })
  if (!r.ok) throw new Error(`ollama pull ${r.status}`)
  const reader = r.body?.getReader()
  if (!reader) throw new Error("no response body")
  const decoder = new TextDecoder()
  return new ReadableStream({
    async pull(controller) {
      const { done, value } = await reader.read()
      if (done) return controller.close()
      const chunk = decoder.decode(value, { stream: true })
      for (const line of chunk.split("\n")) {
        if (!line.trim()) continue
        try {
          controller.enqueue(JSON.parse(line))
        } catch { /* skip partial lines */ }
      }
    },
    cancel() { reader.cancel() },
  })
}

export async function deleteOllamaModel(model: string, baseUrl?: string): Promise<{ status: string; model: string }> {
  const q = new URLSearchParams()
  q.set("model", model)
  if (baseUrl) q.set("base_url", baseUrl)
  const r = await bmFetch(`/api/admin/models/delete?${q.toString()}`, { method: "POST" })
  if (!r.ok) {
    const errData = await r.json().catch(() => null)
    throw new Error(errData?.detail ?? `ollama delete ${r.status}`)
  }
  return r.json()
}

export async function updateAdminConfig(patch: UpdateConfigPayload): Promise<AdminConfig> {
  const r = await bmFetch(`/api/admin/config`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  })
  if (!r.ok) {
    const errData = await r.json().catch(() => null)
    throw new Error(errData?.detail ?? `admin config update ${r.status}`)
  }
  return r.json()
}

export type ReindexEvent =
  | { type: "clear"; vectors: number }
  | { type: "progress"; done: number; total: number }
  | { type: "done"; reindexed_count: number }

export async function clearIndexAll(): Promise<{ status: string; cleared: number }> {
  const r = await bmFetch(`/api/admin/index/clear`, { method: "POST" })
  if (!r.ok) throw new Error(`clear index ${r.status}`)
  return r.json()
}

export async function reindexAll(onEvent?: (ev: ReindexEvent) => void): Promise<{ reindexed_count: number }> {
  const r = await bmFetch(`/api/admin/reindex`, {
    method: "POST",
  })
  if (!r.ok) throw new Error(`reindex ${r.status}`)
  const reader = r.body?.getReader()
  if (!reader) throw new Error("no response body")
  const decoder = new TextDecoder()
  let last: { reindexed_count: number } = { reindexed_count: 0 }
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    const chunk = decoder.decode(value, { stream: true })
    for (const line of chunk.split("\n")) {
      if (!line.trim()) continue
      try {
        const ev = JSON.parse(line) as ReindexEvent
        if (ev.type === "done") last = { reindexed_count: ev.reindexed_count }
        onEvent?.(ev)
      } catch { /* skip partial lines */ }
    }
  }
  return last
}

export async function getCacheStats(): Promise<{ status: string; entries: { embeddings: number; retrieval: number; answers: number }; hits: { embedding: number; retrieval: number; answer: number } }> {
  const r = await bmFetch(`/api/admin/caches`)
  if (!r.ok) throw new Error(`cache stats ${r.status}`)
  return r.json()
}

export type GuardrailStats = { interrupts: number; approved: number; denied: number; last_activity: number | null }

export async function getGuardrailStats(): Promise<GuardrailStats> {
  const r = await bmFetch(`/api/guardrails/stats`)
  if (!r.ok) throw new Error(`guardrails ${r.status}`)
  return r.json()
}

export async function clearCaches(): Promise<{ status: string; cleared: { embeddings: number; retrieval: number; answers: number } }> {
  const r = await bmFetch(`/api/admin/caches/clear`, { method: "POST" })
  if (!r.ok) throw new Error(`clear caches ${r.status}`)
  return r.json()
}

export async function getIndexStats(): Promise<{ total: number; active: number; dead: number; failed: number; pending: number; indexed: number; vectors: number }> {
  const r = await bmFetch(`/api/admin/index-stats`)
  if (!r.ok) throw new Error(`index stats ${r.status}`)
  return r.json()
}

export async function getAccessToken(): Promise<string> {
  const r = await bmFetch(`/api/admin/token`)
  if (!r.ok) throw new Error(`token ${r.status}`)
  const data = await r.json()
  return data.access_token ?? ""
}

export async function regenerateAccessToken(): Promise<string> {
  const r = await bmFetch(`/api/admin/token/regenerate`, { method: "POST" })
  if (!r.ok) throw new Error(`regenerate token ${r.status}`)
  const data = await r.json()
  return data.access_token ?? ""
}

export async function listBookmarks(limit = 100, offset = 0): Promise<Bookmark[]> {
  const r = await bmFetch(`/api/bookmarks?limit=${limit}&offset=${offset}`)
  if (!r.ok) throw new Error(`bookmarks ${r.status}`)
  return r.json()
}

export async function createBookmark(
  url: string,
  title?: string,
  sourceType = "bookmark",
): Promise<Bookmark> {
  const payload: CreateBookmarkPayload = { url, title, source_type: sourceType }
  const r = await bmFetch(`/api/bookmarks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })
  if (!r.ok) throw new Error(`create bookmark ${r.status}`)
  return r.json()
}

export async function uploadDocument(
  file: File,
  onProgress?: (pct: number) => void,
): Promise<Bookmark> {
  const form = new FormData()
  form.append("file", file)
  const r = await bmFetch(`/api/documents`, {
    method: "POST",
    body: form,
  })
  if (!r.ok) {
    const errData = await r.json().catch(() => null)
    throw new Error(errData?.detail ?? `document upload ${r.status}`)
  }
  onProgress?.(100)
  return r.json()
}

export type SessionDocument = { id: string; title: string; chunk_count: number }

export async function uploadSessionDocument(file: File): Promise<{ session_id: string; title: string }> {
  const form = new FormData()
  form.append("file", file)
  const r = await bmFetch(`/api/session/documents`, {
    method: "POST",
    body: form,
  })
  if (!r.ok) {
    const errData = await r.json().catch(() => null)
    throw new Error(errData?.detail ?? `session upload ${r.status}`)
  }
  return r.json()
}

export async function listSessionDocuments(): Promise<SessionDocument[]> {
  const r = await bmFetch(`/api/session/documents`)
  if (!r.ok) throw new Error(`session docs ${r.status}`)
  const data = await r.json()
  return data.documents ?? []
}

export async function clearSessionDocuments(): Promise<number> {
  const r = await bmFetch(`/api/session/documents`, { method: "DELETE" })
  if (!r.ok) throw new Error(`clear session ${r.status}`)
  const data = await r.json()
  return data.cleared_count ?? 0
}

export async function deleteBookmarkByUrl(url: string): Promise<void> {
  const r = await bmFetch(`/api/bookmarks/by-url`, {
    method: "DELETE",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  })
  if (!r.ok) throw new Error(`delete bookmark ${r.status}`)
}

export async function retryBookmark(id: string): Promise<Bookmark> {
  const r = await bmFetch(`/api/bookmarks/${id}/retry`, { method: "POST" })
  if (!r.ok) throw new Error(`retry bookmark ${r.status}`)
  return r.json()
}

export async function probeDeadLinks(): Promise<{ status: string; probed: number; dead: number }> {
  const r = await bmFetch(`/api/admin/probe`, { method: "POST" })
  if (!r.ok) throw new Error(`probe ${r.status}`)
  return r.json()
}

export type DuplicateGroup = {
  bookmark_ids: string[]
  items: { id: string; title: string; url: string }[]
  similarity: number
}

export async function listDuplicates(): Promise<{ groups: DuplicateGroup[]; merged: Record<string, { id: string; title: string }[]> }> {
  const r = await bmFetch(`/api/duplicates`)
  if (!r.ok) throw new Error(`duplicates ${r.status}`)
  return r.json()
}

export async function mergeDuplicates(
  keepId: string,
  removeIds: string[],
): Promise<{ keep_id: string; removed_ids: string[]; tags: string[]; reversible: boolean }> {
  const r = await bmFetch(`/api/duplicates/merge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ keep_id: keepId, remove_ids: removeIds }),
  })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `merge ${r.status}`)
  }
  return r.json()
}

export async function undoMerge(keepId: string): Promise<{ keep_id: string; restored_ids: string[] }> {
  const r = await bmFetch(`/api/duplicates/undo`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ keep_id: keepId }),
  })
  if (!r.ok) throw new Error(`undo merge ${r.status}`)
  return r.json()
}

export type Recommendation = { bookmark_id: string; title: string; url: string; distance?: number }

export async function getRecommendations(
  id: string,
  filters?: SearchFilters,
): Promise<Recommendation[]> {
  const params = new URLSearchParams()
  if (filters?.topics?.length) params.set("topics", filters.topics.join(","))
  if (filters?.folder_path) params.set("folder_path", filters.folder_path)
  if (filters?.source_type) params.set("source_type", filters.source_type)
  const qs = params.toString()
  const r = await bmFetch(`/api/bookmarks/${id}/recommendations?limit=5${qs ? `&${qs}` : ""}`)
  if (!r.ok) throw new Error(`recommendations ${r.status}`)
  const data = await r.json()
  return data.recommendations ?? []
}

export async function archiveBookmark(id: string): Promise<{ status: string }> {
  const r = await bmFetch(`/api/bookmarks/${id}/archive`, { method: "POST" })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `archive ${r.status}`)
  }
  return r.json()
}

export async function removeBookmarkArchive(id: string): Promise<{ status: string }> {
  const r = await bmFetch(`/api/bookmarks/${id}/archive`, { method: "DELETE" })
  if (!r.ok) throw new Error(`remove archive ${r.status}`)
  return r.json()
}

export type GraphNode = { id: string; label: string; type: string; size: number; bookmark_id?: string }
export type GraphEdge = { source: string; target: string; type: string }

export async function getGraph(): Promise<{ nodes: GraphNode[]; edges: GraphEdge[] }> {
  const r = await bmFetch(`/api/graph`)
  if (!r.ok) throw new Error(`graph ${r.status}`)
  return r.json()
}

export type Digest = { id: string; title: string; created_at?: string }

export async function listDigests(): Promise<Digest[]> {
  const r = await bmFetch(`/api/digests`)
  if (!r.ok) throw new Error(`digests ${r.status}`)
  const data = await r.json()
  return data.digests ?? []
}

export async function generateDigest(): Promise<{ status: string; total_topics?: number }> {
  const r = await bmFetch(`/api/digests/generate`, { method: "POST" })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `generate digest ${r.status}`)
  }
  return r.json()
}

export async function getDigestStatus(): Promise<{
  status: string
  total_topics?: number
  current_topic?: number
  topic?: string
  generated_id?: string | null
  error?: string | null
}> {
  const r = await bmFetch(`/api/digests/status`)
  if (!r.ok) throw new Error(`digest status ${r.status}`)
  return r.json()
}

export async function getDigest(id: string): Promise<{ id: string; title: string; body: string }> {
  const r = await bmFetch(`/api/digests/${id}`)
  if (!r.ok) throw new Error(`digest ${r.status}`)
  return r.json()
}

export async function listTags(): Promise<string[]> {
  const r = await bmFetch(`/api/bookmarks/tags`)
  if (!r.ok) throw new Error(`tags ${r.status}`)
  return r.json()
}

export type MemoryItem = { id: string; text: string; created_at?: string }

export type RunTraceData = {
  run_id: string
  thread_id: string
  query: string
  goal: string
  plan: string[]
  summary: string
  reasoning: string[]
  answer: string
  tools: { name: string; latency_ms: number }[]
  tokens_in: number
  tokens_out: number
  cost_usd: number
  latency_ms: number
  outcome: string
  error?: string | null
  live_eval?: {
    judge_score: number
    faithfulness: number | null
    answer_relevancy: number | null
  } | null
  started_at: number
}

export type EvalCase = {
  question: string
  passed: boolean
  retrieval_ok: boolean
  citation_ok: boolean
  found?: string[]
  answer_preview?: string
  error?: string | null
}

export type EvalResult = {
  harness: string
  total: number
  passed: number
  failed: number
  pass_rate: number
  latency_ms: number
  cases: EvalCase[]
  judge_enabled?: boolean
  judge_avg?: number | null
  timestamp?: number
  question?: string
  judge_score?: number
  faithfulness?: number | null
  answer_relevancy?: number | null
  thread_id?: string
  tools?: string[]
}

export async function listTraces(): Promise<RunTraceData[]> {
  const r = await bmFetch(`/api/traces`)
  if (!r.ok) throw new Error(`traces ${r.status}`)
  const data = await r.json()
  return data.traces ?? []
}

export async function getTrace(id: string): Promise<RunTraceData> {
  const r = await bmFetch(`/api/traces/${encodeURIComponent(id)}`)
  if (!r.ok) throw new Error(`trace ${r.status}`)
  return r.json()
}

export async function clearTraces(): Promise<number> {
  const r = await bmFetch(`/api/traces`, { method: "DELETE" })
  if (!r.ok) throw new Error(`clear traces ${r.status}`)
  const data = await r.json()
  return data.cleared ?? 0
}

export type ChatSessionMessage = { role: "user" | "assistant"; text: string }

export type ChatSession = {
  thread_id: string
  name: string
  message_count: number
  created_at: number
  updated_at: number
  messages: ChatSessionMessage[]
}

export async function listSessions(): Promise<ChatSession[]> {
  const r = await bmFetch(`/api/sessions`)
  if (!r.ok) throw new Error(`sessions ${r.status}`)
  const data = await r.json()
  return data.sessions ?? []
}

export async function getSession(threadId: string): Promise<ChatSession | null> {
  const r = await bmFetch(`/api/sessions/${encodeURIComponent(threadId)}`)
  if (!r.ok) throw new Error(`session ${r.status}`)
  return r.json()
}

export async function renameSession(threadId: string, name: string): Promise<void> {
  const r = await bmFetch(`/api/sessions/${encodeURIComponent(threadId)}/name`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  })
  if (!r.ok) throw new Error(`rename session ${r.status}`)
}

export async function runEvals(): Promise<EvalResult> {
  const r = await bmFetch(`/api/evals/run`, { method: "POST" })
  if (!r.ok) {
    const err = await r.json().catch(() => null)
    throw new Error(err?.detail ?? `eval ${r.status}`)
  }
  return r.json()
}

export async function listEvals(): Promise<EvalResult[]> {
  const r = await bmFetch(`/api/evals`)
  if (!r.ok) throw new Error(`evals ${r.status}`)
  const data = await r.json()
  return data.results ?? []
}

export async function clearEvals(): Promise<number> {
  const r = await bmFetch(`/api/evals`, { method: "DELETE" })
  if (!r.ok) throw new Error(`clear evals ${r.status}`)
  const data = await r.json()
  return data.cleared ?? 0
}
export async function getMemories(): Promise<MemoryItem[]> {
  const r = await bmFetch(`/api/memory`)
  if (!r.ok) throw new Error(`memory ${r.status}`)
  const data = await r.json()
  return data.memories ?? []
}

export async function clearMemories(): Promise<number> {
  const r = await bmFetch(`/api/memory`, { method: "DELETE" })
  if (!r.ok) throw new Error(`clear memory ${r.status}`)
  const data = await r.json()
  return data.cleared_count ?? 0
}

export async function deleteMemory(id: string): Promise<void> {
  const r = await bmFetch(`/api/memory/${encodeURIComponent(id)}`, { method: "DELETE" })
  if (!r.ok) throw new Error(`delete memory ${r.status}`)
}

export async function approveTool(
  tool: string,
  args: Record<string, unknown>,
  decision: "allow" | "deny",
  remember = false,
): Promise<{ status: string; result?: string }> {
  const r = await bmFetch(`/api/approve`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tool, args, decision, remember }),
  })
  if (!r.ok) throw new Error(`approve ${r.status}`)
  return r.json()
}

export async function getBookmarkDetail(id: string): Promise<Bookmark> {
  const r = await bmFetch(`/api/bookmarks/${id}`)
  if (!r.ok) throw new Error(`bookmark detail ${r.status}`)
  return r.json()
}

export async function searchBookmarks(
  query: string,
  top_k = 10,
  filters?: SearchFilters,
): Promise<SearchChunk[]> {
  const payload: SearchPayload = { query, top_k, dedupe_by_parent: true, filters: filters ?? null }
  const r = await bmFetch(`/api/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  })
  if (!r.ok) throw new Error(`search ${r.status}`)
  const data = await r.json()
  return data.results ?? []
}

// ChatEvent keeps its discriminated-union shape for SSE streaming (documented exemption)
export type ChatEvent =
  | { type: "thread_id"; thread_id: string }
  | { type: "plan"; goal: string; steps: string[] }
  | { type: "reasoning"; text: string }
  | { type: "thinking_delta"; content: string }
  | { type: "token"; content: string }
  | { type: "tool_start"; tool: string }
  | { type: "tool_end"; tool: string }
  | { type: "interrupt"; tool: string; args: Record<string, unknown> }
  | { type: "cache_hit" }
  | { type: "metrics"; tokens_in: number; tokens_out: number; cost_usd: number; latency_ms: number }
  | { type: "end" }
  | { type: "error"; error: string; code?: string }

// Stream /api/chat over SSE; calls onEvent per frame, resolves on end/error.
// threadId is optional — omit for a new session, pass one to resume (checkpointed).
// filters scope retrieval to matching tags/folder/source_type for this request.
export async function streamChat(
  query: string,
  onEvent: (ev: ChatEvent) => void,
  signal?: AbortSignal,
  threadId?: string,
  filters?: SearchFilters,
): Promise<void> {
  const r = await bmFetch(`/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, stream: true, thread_id: threadId ?? null, filters: filters ?? null }),
    signal,
  })
  if (!r.ok || !r.body) throw new Error(`chat ${r.status}`)
  const reader = r.body.getReader()
  const decoder = new TextDecoder()
  let buf = ""
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const frames = buf.split("\n\n")
    buf = frames.pop() ?? ""
    for (const frame of frames) {
      const line = frame.trim()
      if (!line.startsWith("data:")) continue
      const raw = line.slice(5).trim()
      if (!raw) continue
      let ev: ChatEvent
      try {
        ev = JSON.parse(raw) as ChatEvent
      } catch {
        continue
      }
      onEvent(ev)
      if (ev.type === "end" || ev.type === "error") return
    }
  }
}
