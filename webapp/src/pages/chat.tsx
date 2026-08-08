import { useEffect, useRef, useState } from "react"
import { AnimatePresence, motion } from "motion/react"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Button } from "@/components/ui/button"
import { Markdown } from "@/components/markdown"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { StageStatus, stageLabel, type Stage } from "@/components/stage-status"
import { streamChat, getHealth, listTags, getCategories, approveTool, listSessions, getSession, renameSession, type ChatEvent, type Health, type SearchFilters, type ChatSession } from "@/lib/api"
import { ScopeSelector, type ScopeOption } from "@/components/scope-selector"

type Entry =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string }
  | { kind: "note"; text: string }
  | { kind: "error"; text: string; config?: boolean }

type PendingApproval = { tool: string; args: Record<string, unknown> }

function SessionMenuContent({
  current,
  sessions,
  onOpen,
  onRename,
}: {
  current: string | null
  sessions: ChatSession[]
  onOpen: (threadId: string) => void
  onRename: () => void
}) {
  return (
    <DropdownMenuContent align="end" className="max-h-80 w-64 overflow-y-auto">
      <DropdownMenuLabel>Sessions</DropdownMenuLabel>
      {sessions.length === 0 && (
        <DropdownMenuItem disabled>No saved sessions yet — ask something in chat.</DropdownMenuItem>
      )}
      {sessions.map((s) => (
        <DropdownMenuItem key={s.thread_id} onSelect={() => onOpen(s.thread_id)} className={s.thread_id === current ? "bg-accent/10 text-accent" : ""}>
          <span className="flex min-w-0 items-center justify-between gap-2">
            <span className="truncate">{s.name}</span>
            <span className="shrink-0 text-[9px] text-muted-foreground/60">{s.message_count} msgs</span>
          </span>
        </DropdownMenuItem>
      ))}
      <DropdownMenuSeparator />
      <DropdownMenuItem onSelect={onRename} disabled={!current}>✎ Rename current session</DropdownMenuItem>
    </DropdownMenuContent>
  )
}

export function ChatView({ refreshKey }: { refreshKey?: number }) {
  const [entries, setEntries] = useState<Entry[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState<Stage>("idle")
  const [activeTool, setActiveTool] = useState<string | null>(null)
  const [statusVisible, setStatusVisible] = useState(false)
  const [topic, setTopic] = useState<string[]>([])
  const [tags, setTags] = useState<string[]>([])
  const [categoriesEnabled, setCategoriesEnabled] = useState(false)
  const [categories, setCategories] = useState<ScopeOption[]>([])
  const [uncategorized, setUncategorized] = useState(0)
  const [threadId, setThreadId] = useState<string | null>(null)
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [dismissLocalHint, setDismissLocalHint] = useState(false)
  const [metrics, setMetrics] = useState<{ tokens: number; cost: number; latency: number }>({ tokens: 0, cost: 0, latency: 0 })
  const [cacheHit, setCacheHit] = useState(false)
  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const pinnedRef = useRef(true)

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null))
    listTags().then(setTags).catch(() => setTags([]))
    getCategories()
      .then((cats) => {
        setCategoriesEnabled(cats.enabled)
        setCategories((cats.categories ?? []).map((c) => ({ name: c.name, count: c.count })))
        setUncategorized(cats.uncategorized ?? 0)
      })
      .catch(() => setCategoriesEnabled(false))
    refreshSessions()
    // Refetch health when navigating back to chat so a model change made in
    // Admin shows up without a full page refresh (#316).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshKey])

  async function refreshSessions() {
    try {
      setSessions(await listSessions())
    } catch {
      setSessions([])
    }
  }

  // Reopen a past conversation: restore its history + thread id so follow-ups
  // resume context via the checkpointer (P2-J7).
  async function openSession(thread: string) {
    if (busy) return
    try {
      const s = await getSession(thread)
      if (!s) return
      setThreadId(s.thread_id)
      setEntries(
        s.messages.map((m) => (m.role === "user" ? { kind: "user" as const, text: m.text } : { kind: "assistant" as const, text: m.text })),
      )
      setStage("idle")
      setActiveTool(null)
      setStatusVisible(false)
      setPendingApproval(null)
      setMetrics({ tokens: 0, cost: 0, latency: 0 })
      setCacheHit(false)
      pinnedRef.current = true
    } catch {
      /* ignore */
    }
  }

  async function handleRenameSession() {
    if (!threadId) return
    const name = window.prompt("Name this session:", currentSessionName())
    if (name == null || !name.trim()) return
    try {
      await renameSession(threadId, name.trim())
      await refreshSessions()
    } catch {
      /* ignore */
    }
  }

  function currentSessionName(): string {
    if (!threadId) return ""
    return sessions.find((s) => s.thread_id === threadId)?.name ?? `session ${threadId.slice(0, 8)}`
  }

  // Scroll-pinning: auto-scroll to the bottom only while the user is already
  // at/near the bottom. If they scroll up during generation, stop pinning so
  // streamed tokens don't yank them back down (#165).
  useEffect(() => {
    if (!pinnedRef.current) return
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [entries, stage, statusVisible])

  // Radix ScrollArea routes onScroll onto the Root, not the scrollable
  // viewport — attach the listener to the viewport element directly.
  useEffect(() => {
    const el = scrollRef.current
    if (!el) return
    const onScroll = () => {
      const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40
      pinnedRef.current = nearBottom
    }
    el.addEventListener("scroll", onScroll, { passive: true })
    return () => el.removeEventListener("scroll", onScroll)
  }, [])

  function resetSession() {
    setThreadId(null)
    setEntries([])
    setStage("idle")
    setActiveTool(null)
    setPendingApproval(null)
    setStatusVisible(false)
    setMetrics({ tokens: 0, cost: 0, latency: 0 })
    setCacheHit(false)
    pinnedRef.current = true
  }

  async function handleApproval(decision: "allow" | "deny", remember = false) {
    if (!pendingApproval) return
    const { tool, args } = pendingApproval
    setPendingApproval(null)
    try {
      await approveTool(tool, args, decision, remember)
      setEntries((e) => [
        ...e,
        {
          kind: "note",
          text: decision === "deny" ? `That action was skipped (you denied it).` : `Action approved.`,
        },
      ])
    } catch {
      setEntries((e) => [...e, { kind: "error", text: "Approval failed — please try again." }])
    }
  }

  function isLocalProvider(h: Health): boolean {
    const provider = (h.provider ?? "").toLowerCase()
    const base = (h.llm_base_url ?? "").toLowerCase()
    return provider === "ollama" || base.includes("localhost") || base.includes("127.0.0.1") || base.includes(":11434")
  }

  function isModelConfigError(msg: string): boolean {
    const m = (msg || "").toLowerCase()
    return (
      /model.*not found/.test(m) ||
      /not downloaded/.test(m) ||
      /api.?key|authentication|unauthorized|401/.test(m) ||
      /connection error|connect.*refused|cannot reach/.test(m) ||
      /invalid.*model|model.*does not exist/.test(m) ||
      /provider.*not configured/.test(m)
    )
  }

  function goToAdminModels() {
    window.location.hash = "#/admin/models"
  }

  async function send() {
    const q = input.trim()
    if (!q || busy) return
    const scoped = topic.filter((t) => t !== "Uncategorized")
    const filters: SearchFilters | undefined =
      scoped.length > 0 ? (categoriesEnabled ? { categories: scoped } : { topics: scoped }) : undefined

    setInput("")
    setEntries((e) => [...e, { kind: "user", text: q }])
    setEntries((e) => [...e, { kind: "assistant", text: "" }])
    setBusy(true)
    setStage("plan")
    setActiveTool(null)
    setStatusVisible(true)
    pinnedRef.current = true
    const abort = new AbortController()
    abortRef.current = abort

    try {
      await streamChat(
        q,
        (ev: ChatEvent) => {
          if (ev.type === "thread_id") {
            setThreadId(ev.thread_id)
          } else if (ev.type === "plan") {            setStage("plan")
          } else if (ev.type === "reasoning") {
            setStage("plan")
          } else if (ev.type === "thinking_delta") {
            setStage("plan")
          } else if (ev.type === "token") {
            setStage("synthesize")
            setActiveTool(null)
            setStatusVisible(false)
            setEntries((e) => {
              const next = [...e]
              for (let i = next.length - 1; i >= 0; i--) {
                const last = next[i]
                if (last.kind === "assistant") {
                  next[i] = { ...last, text: last.text + ev.content }
                  break
                }
              }
              return next
            })
          } else if (ev.type === "tool_start") {
            setStage("retrieve")
            setActiveTool(ev.tool)
          } else if (ev.type === "tool_end") {
            setStage("retrieve")
            setActiveTool(null)
          } else if (ev.type === "interrupt") {
            setPendingApproval({ tool: ev.tool, args: ev.args })
          } else if (ev.type === "cache_hit") {
            setCacheHit(true)
          } else if (ev.type === "metrics") {
            setMetrics((m) => ({
              tokens: m.tokens + (ev.tokens_in + ev.tokens_out),
              cost: m.cost + ev.cost_usd,
              latency: m.latency + ev.latency_ms,
            }))
          } else if (ev.type === "error") {
            setStage("error")
            setEntries((e) => [...e, { kind: "error", text: ev.error, config: isModelConfigError(ev.error) }])
          }
        },
        abort.signal,
        threadId ?? undefined,
        filters,
      )
    } catch (e: unknown) {
      if (e instanceof DOMException && e.name === "AbortError") {
        setEntries((prev) => [...prev, { kind: "note", text: "Stopped." }])
      } else {
        setStage("error")
        setEntries((e2) => [...e2, { kind: "error", text: e instanceof Error ? e.message : String(e), config: isModelConfigError(e instanceof Error ? e.message : String(e)) }])
      }
    } finally {
      setBusy(false)
      setActiveTool(null)
      setStatusVisible(false)
      setStage((prev) => (prev === "error" ? "error" : "idle"))
      abortRef.current = null
      void refreshSessions()
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Terminal window chrome */}
      <header className="flex h-9 shrink-0 items-center gap-3 border-b border-border bg-card px-4">
        <div className="flex gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[#ff5f57]" />
          <span className="h-2.5 w-2.5 rounded-full bg-[#febc2e]" />
          <span className="h-2.5 w-2.5 rounded-full bg-[#28c840]" />
        </div>
        <span className="text-xs text-muted-foreground">brainmarks@local:~ — agent chat</span>
        <div className="flex-1" />
        <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
          {cacheHit && (
            <span className="rounded bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] text-accent" title="Served from the exact-answer cache — no LLM calls">
              ⚡ cached
            </span>
          )}
          {metrics.tokens > 0 && (
            <span
              className="rounded bg-muted/40 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground"
              title={`${metrics.tokens.toLocaleString()} tokens · ${metrics.latency.toLocaleString()} ms`}
            >
              {metrics.tokens.toLocaleString()} tok · ${metrics.cost.toFixed(4)} · {(metrics.latency / 1000).toFixed(1)}s
            </span>
          )}
          {health && (
            <span className="flex items-center gap-1 rounded bg-muted/40 px-1.5 py-0.5 text-accent">
              <span className="h-1.5 w-1.5 rounded-full bg-accent" />
              {health.llm_model}
            </span>
          )}
          <span className={busy ? "text-accent" : ""}>{busy ? "▮ running" : "idle"}</span>
          {threadId ? (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  className="flex max-w-44 items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-muted hover:text-foreground"
                  title="Sessions — click to switch or rename"
                >
                  <span className="truncate">{currentSessionName()}</span>
                  <span aria-hidden="true" className="shrink-0 text-[9px]">▾</span>
                </button>
              </DropdownMenuTrigger>
              <SessionMenuContent current={threadId} sessions={sessions} onOpen={openSession} onRename={() => void handleRenameSession()} />
            </DropdownMenu>
          ) : (
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <button
                  className="flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-muted hover:text-foreground"
                  title="Reopen a past session"
                >
                  <span>sessions</span>
                  <span aria-hidden="true" className="shrink-0 text-[9px]">▾</span>
                </button>
              </DropdownMenuTrigger>
              <SessionMenuContent current={null} sessions={sessions} onOpen={openSession} onRename={() => void handleRenameSession()} />
            </DropdownMenu>
          )}
          <button
            onClick={resetSession}
            className="rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            + new session
          </button>
        </div>
      </header>

      {/* Local-model latency hint (#329) — subtle, dismissible, one per session */}
      {!dismissLocalHint && health && isLocalProvider(health) && (
        <div className="flex items-center gap-2 border-b border-accent/30 bg-accent/5 px-4 py-1.5 text-[11px] text-accent-foreground">
          <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-accent" />
          <span className="min-w-0 flex-1">
            Local model running on your machine — responses are private &amp; free, but slower and simpler than cloud models.
            If you want faster, higher-quality answers, consider a cloud provider in Admin → Models.
          </span>
          <button
            onClick={() => setDismissLocalHint(true)}
            aria-label="Dismiss local model hint"
            className="shrink-0 rounded px-1 text-muted-foreground/60 hover:text-foreground"
          >
            ✕
          </button>
        </div>
      )}

      {/* Topic scope — category buckets (v5) when enabled, else legacy tag chips */}
      <div className="flex flex-wrap items-center gap-x-1 gap-y-0.5 border-b border-border/60 bg-background px-4 py-1.5 text-[11px]">
        <ScopeSelector
          label="scope"
          options={categoriesEnabled ? categories : tags.map((t) => ({ name: t, count: 0 }))}
          uncategorized={categoriesEnabled ? uncategorized : 0}
          value={topic}
          onChange={setTopic}
          multi={false}
        />
        <span className="ml-auto text-muted-foreground/50">Enter to send · ^C to abort</span>
      </div>

      {/* Human-friendly status strip (replaces the raw execution trace) */}
      <div className="border-b border-border/40 bg-card/60">
        <StageStatus stage={stage} activeTool={activeTool} />
      </div>

      {/* Conversation */}
      <ScrollArea className="flex-1" ref={scrollRef}>
        <div className="mx-auto max-w-3xl px-5 py-6" aria-live="polite" aria-label="Assistant output">
          {entries.length === 0 && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.4 }}
              className="my-8 rounded-lg border border-border/80 bg-card/80 p-6 text-center shadow-xl backdrop-blur-sm"
            >
              <div className="mb-2 text-base font-semibold text-accent">
                # brainmarks — agentic bookmark RAG
              </div>
              <p className="mx-auto max-w-md text-xs leading-relaxed text-muted-foreground">
                Ask questions across all your saved bookmarks. Grounded in local vector & BM25 hybrid search.
              </p>

              <div className="mt-6 flex flex-col gap-2">
                <span className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground/70">
                  Try asking
                </span>
                <div className="flex flex-wrap justify-center gap-2">
                  {[
                    "What are the main topics in my saved bookmarks?",
                    "Summarize recent articles about AI and system design",
                    "Explain local-first software architecture concepts",
                  ].map((suggestion, idx) => (
                    <button
                      key={idx}
                      onClick={() => setInput(suggestion)}
                      className="rounded border border-border/60 bg-muted/40 px-3 py-1.5 text-left text-xs text-secondary-foreground transition-colors hover:border-accent/50 hover:bg-accent/10 hover:text-accent"
                    >
                      ❯ {suggestion}
                    </button>
                  ))}
                </div>
              </div>
            </motion.div>
          )}
          <AnimatePresence initial={false}>
            {entries.map((entry, i) => {
              if (entry.kind === "user") {
                return (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0, x: -6 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.2 }}
                    className="my-3 text-[13px] leading-relaxed"
                  >
                    <div className="mb-0.5 font-mono text-[10px] uppercase tracking-wider text-accent/80">
                      you
                    </div>
                    <div className="rounded-sm border-l-2 border-accent/50 bg-muted/20 px-3 py-1.5 text-foreground">
                      {entry.text}
                    </div>
                  </motion.div>
                )
              }
              if (entry.kind === "error") {
                return (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.15 }}
                    className="my-1.5 text-[12px] font-mono text-destructive"
                  >
                    {entry.text}
                    {entry.config && (
                      <div className="mt-1.5 flex items-center gap-2">
                        <span className="text-[11px] text-muted-foreground/80">Model not reachable — configure the default local models.</span>
                        <Button
                          size="sm"
                          variant="outline"
                          className="h-6 px-2 text-[10px] border-accent/50 text-accent hover:bg-accent/10"
                          onClick={goToAdminModels}
                        >
                          Configure models →
                        </Button>
                      </div>
                    )}
                  </motion.div>
                )
              }
              if (entry.kind === "note") {
                return (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.15 }}
                    className="my-0.5 text-[11px] text-muted-foreground/70"
                  >
                    {entry.text}
                  </motion.div>
                )
              }
              return (
                <motion.div
                  key={i}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ duration: 0.3 }}
                  className="my-3"
                >
                  <div className="mb-0.5 font-mono text-[10px] uppercase tracking-wider text-secondary-foreground/80">
                    agent
                  </div>
                  {statusVisible && i === entries.length - 1 && !entry.text ? (
                    <div className="flex items-center gap-2 rounded-sm border-l-2 border-accent/50 bg-card/40 px-3 py-2 text-[12px]">
                      <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-accent" aria-hidden="true" />
                      <span className="font-mono text-accent" role="status" aria-live="polite">
                        {stageLabel(stage, activeTool)}
                      </span>
                    </div>
                  ) : (
                    <div className="rounded-sm border-l-2 border-border bg-card/60 px-3 py-2 text-[13px] leading-relaxed text-secondary-foreground">
                      <Markdown text={entry.text} />
                      {busy && i === entries.length - 1 && (
                        <motion.span
                          animate={{ opacity: [1, 0.2, 1] }}
                          transition={{ duration: 0.8, repeat: Infinity }}
                          className="inline-block h-3.5 w-2 bg-accent align-middle"
                        />
                      )}
                    </div>
                  )}
                </motion.div>
              )
            })}
          </AnimatePresence>
        </div>
      </ScrollArea>

      {/* Tool-approval interrupt */}
      {pendingApproval && (
        <div className="shrink-0 border-t border-warning/40 bg-warning/10 px-4 py-2">
          <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-2 text-xs">
            <span className="text-warning">
              Allow <code className="font-mono">{pendingApproval.tool}</code>
              {Object.keys(pendingApproval.args).length > 0 && (
                <span className="text-muted-foreground">
                  {" "}
                  with {JSON.stringify(pendingApproval.args).slice(0, 120)}
                </span>
              )}
              ?
            </span>
            <div className="ml-auto flex items-center gap-2">
              <Button size="sm" variant="outline" className="h-6 px-2 text-[11px] border-destructive/40 text-destructive hover:bg-destructive/10" onClick={() => void handleApproval("deny")}>
                Deny
              </Button>
              <Button size="sm" variant="outline" className="h-6 px-2 text-[11px]" onClick={() => void handleApproval("allow", true)}>
                Always allow
              </Button>
              <Button size="sm" className="h-6 px-2 text-[11px]" onClick={() => void handleApproval("allow")}>
                Allow
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* Composer — framed & pinned to bottom */}
      <div className="shrink-0 border-t border-border bg-card/90 px-4 py-3 shadow-2xl backdrop-blur-md">
        <div className="mx-auto flex max-w-3xl items-end gap-2">
          <div className="flex flex-1 items-center gap-2 rounded-lg border border-border bg-background px-3 py-2.5 transition-all focus-within:border-accent/60 focus-within:shadow-[0_0_0_1px_rgba(0,217,146,0.25),0_0_16px_rgba(0,217,146,0.12)]">
            <span className="pb-0.5 text-accent font-bold">{busy ? "…" : "❯"}</span>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault()
                  void send()
                }
              }}
              placeholder="ask anything about your bookmarks…"
              aria-label="Message the assistant"
              name="message"
              id="chat-message-input"
              className="flex-1 rounded bg-transparent text-[13px] text-foreground outline-none placeholder:text-muted-foreground"
              autoFocus
            />
            {busy && (
              <button
                className="shrink-0 text-[11px] text-muted-foreground hover:text-foreground"
                onClick={() => abortRef.current?.abort()}
              >
                ^C abort
              </button>
            )}
          </div>
          <Button
            size="sm"
            onClick={() => void send()}
            disabled={busy || !input.trim()}
            className="h-10 shrink-0 rounded-lg px-4 text-xs"
            aria-label="Send message"
          >
            Send
          </Button>
        </div>
        <div className="mx-auto mt-1.5 max-w-3xl text-[10px] text-muted-foreground/50">
          Enter to send · ^C to abort · answers grounded in your saved bookmarks
        </div>
      </div>
    </div>
  )
}
