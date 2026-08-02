// BrainMarks API client — talks to the local backend (default :8008)
export const API_BASE =
  (import.meta.env.VITE_API_BASE as string | undefined) ?? "http://127.0.0.1:8008"

export type Health = {
  status: string
  version: string
  privacy_mode: string
  provider?: string
  llm_model: string
  embedding_model: string
  llm_base_url: string
}

export type Bookmark = {
  id: string
  url: string
  title?: string | null
  description?: string | null
  status: string
  http_status?: number | null
  created_at?: string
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

export async function getHealth(): Promise<Health> {
  const r = await fetch(`${API_BASE}/health`)
  if (!r.ok) throw new Error(`health ${r.status}`)
  return r.json()
}

export async function listBookmarks(limit = 100, offset = 0): Promise<Bookmark[]> {
  const r = await fetch(`${API_BASE}/api/bookmarks?limit=${limit}&offset=${offset}`)
  if (!r.ok) throw new Error(`bookmarks ${r.status}`)
  return r.json()
}

export async function createBookmark(url: string, title?: string): Promise<Bookmark> {
  const r = await fetch(`${API_BASE}/api/bookmarks`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, title }),
  })
  if (!r.ok) throw new Error(`create bookmark ${r.status}`)
  return r.json()
}


export async function searchBookmarks(query: string, top_k = 10): Promise<SearchChunk[]> {
  const r = await fetch(`${API_BASE}/api/search`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, top_k, dedupe_by_parent: true }),
  })
  if (!r.ok) throw new Error(`search ${r.status}`)
  const data = await r.json()
  return data.results ?? []
}

export type ChatEvent =
  | { type: "thread_id"; thread_id: string }
  | { type: "token"; content: string }
  | { type: "tool_start"; tool: string }
  | { type: "tool_end"; tool: string }
  | { type: "end" }
  | { type: "error"; error: string }

// Stream /api/chat over SSE; calls onEvent per frame, resolves on end/error.
// threadId is optional — omit for a new session, pass one to resume (checkpointed).
export async function streamChat(
  query: string,
  onEvent: (ev: ChatEvent) => void,
  signal?: AbortSignal,
  threadId?: string,
): Promise<void> {
  const r = await fetch(`${API_BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query, stream: true, thread_id: threadId ?? null }),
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
