import { useEffect, useRef, useState } from "react"
import { AnimatePresence, motion } from "motion/react"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Button } from "@/components/ui/button"
import { PipelineViz, type Stage } from "@/components/pipeline"
import { TracePanel, type TraceEvent } from "@/components/trace-panel"
import { streamChat, getHealth, listTags, getCategories, approveTool, type ChatEvent, type Health, type SearchFilters, type CategoryInfo } from "@/lib/api"

type Entry =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string; tools: string[] }
  | { kind: "tool"; text: string }
  | { kind: "plan"; text: string }
  | { kind: "reasoning"; text: string }
  | { kind: "error"; text: string }

type PendingApproval = { tool: string; args: Record<string, unknown> }

export function ChatView() {
  const [entries, setEntries] = useState<Entry[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState<Stage>("idle")
  const [topic, setTopic] = useState("all")
  const [tags, setTags] = useState<string[]>([])
  const [categoriesEnabled, setCategoriesEnabled] = useState(false)
  const [categories, setCategories] = useState<CategoryInfo[]>([])
  const [thinking, setThinking] = useState("")
  const [threadId, setThreadId] = useState<string | null>(null)
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null))
    listTags().then(setTags).catch(() => setTags([]))
    getCategories()
      .then((cats) => {
        setCategoriesEnabled(cats.enabled)
        setCategories(cats.categories ?? [])
      })
      .catch(() => setCategoriesEnabled(false))
  }, [])

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [entries, stage])

  function resetSession() {
    setThreadId(null)
    setEntries([])
    setStage("idle")
    setPendingApproval(null)
  }

  async function handleApproval(decision: "allow" | "deny", remember = false) {
    if (!pendingApproval) return
    const { tool, args } = pendingApproval
    setPendingApproval(null)
    try {
      const res = await approveTool(tool, args, decision, remember)
      const line =
        decision === "deny"
          ? `[denied] ${tool} was not executed`
          : `[approved] ${tool} ran → ${String(res.result ?? "").slice(0, 160)}`
      setEntries((e) => [...e, { kind: "tool", text: line }])
    } catch {
      setEntries((e) => [...e, { kind: "error", text: "[error] approval failed" }])
    }
  }

  async function send() {
    const q = input.trim()
    if (!q || busy) return
    const filters: SearchFilters | undefined =
      topic !== "all" ? (categoriesEnabled ? { categories: [topic] } : { topics: [topic] }) : undefined

    setInput("")
    setThinking("")
    setEntries((e) => [...e, { kind: "user", text: q }])
    setEntries((e) => [...e, { kind: "assistant", text: "", tools: [] }])
    setBusy(true)
    setStage("retrieve")
    const abort = new AbortController()
    abortRef.current = abort
    const tools: string[] = []

    try {
      await streamChat(
        q,
        (ev: ChatEvent) => {
          if (ev.type === "thread_id") {
            setThreadId(ev.thread_id)
          } else if (ev.type === "plan") {
            setStage("plan")
            setEntries((e) => [...e, { kind: "plan", text: `[plan] ${ev.goal} — ${ev.steps.join(" → ")}` }])
          } else if (ev.type === "reasoning") {
            setStage("plan")
            setEntries((e) => [...e, { kind: "reasoning", text: `[reasoning] ${ev.text}` }])
          } else if (ev.type === "thinking_delta") {
            setThinking((t) => t + ev.content)
          } else if (ev.type === "token") {
            setStage("synthesize")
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
            if (!tools.includes(ev.tool)) {
              tools.push(ev.tool)
              setEntries((e) => [...e, { kind: "tool", text: `[tool] ${ev.tool}…` }])
            }
          } else if (ev.type === "tool_end") {
            setStage("fuse")
            setEntries((e) => [...e, { kind: "tool", text: `[done] ${ev.tool}` }])
          } else if (ev.type === "interrupt") {
            setPendingApproval({ tool: ev.tool, args: ev.args })
            setEntries((e) => [...e, { kind: "tool", text: `[approval] ${ev.tool} needs your permission` }])
          } else if (ev.type === "error") {
            setStage("error")
            setEntries((e) => [...e, { kind: "error", text: `[error] ${ev.error}` }])
          }
        },
        abort.signal,
        threadId ?? undefined,
        filters,
      )
    } catch (e: unknown) {
      if (e instanceof DOMException && e.name === "AbortError") {
        // User-initiated abort — neutral status, not an error.
        setEntries((prev) => [...prev, { kind: "tool", text: "[aborted]" }])
      } else {
        setStage("error")
        setEntries((e2) => [...e2, { kind: "error", text: `[error] ${e instanceof Error ? e.message : String(e)}` }])
      }
    } finally {
      setBusy(false)
      setStage((prev) => (prev === "error" ? "error" : "idle"))
      abortRef.current = null
    }
  }

  // Helper to render text with clickable links for markdown citations [Title](url)
  function renderFormattedText(text: string) {
    const markdownLinkRegex = /\[([^\]]+)\]\((https?:\/\/[^\s\)]+)\)/g
    const parts = []
    let lastIdx = 0
    let match: RegExpExecArray | null

    while ((match = markdownLinkRegex.exec(text)) !== null) {
      if (match.index > lastIdx) {
        parts.push(text.substring(lastIdx, match.index))
      }
      const label = match[1]
      const url = match[2]
      parts.push(
        <a
          key={match.index}
          href={url}
          target="_blank"
          rel="noreferrer"
          className="text-accent underline hover:text-accent/80"
        >
          {label}
        </a>,
      )
      lastIdx = markdownLinkRegex.lastIndex
    }

    if (lastIdx < text.length) {
      parts.push(text.substring(lastIdx))
    }

    return parts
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
          {health && (
            <span className="flex items-center gap-1 rounded bg-muted/40 px-1.5 py-0.5 text-accent">
              <span className="h-1.5 w-1.5 rounded-full bg-accent" />
              {health.llm_model}
            </span>
          )}
          <span className={busy ? "text-accent" : ""}>{busy ? "▮ running" : "idle"}</span>
          {threadId && (
            <span className="text-muted-foreground/60">· session {threadId.slice(0, 8)}</span>
          )}
          <button
            onClick={resetSession}
            className="rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            + new session
          </button>
        </div>
      </header>

      {/* Topic scope — category buckets (v5) when enabled, else real tag chips */}
      <div className="flex flex-wrap items-center gap-x-1 gap-y-0.5 border-b border-border/60 bg-background px-4 py-1.5 text-[11px]">
        <span className="mr-1 text-muted-foreground">--scope</span>
        <button
          key="all"
          onClick={() => setTopic("all")}
          className={`rounded px-1.5 py-0.5 transition-colors ${
            topic === "all" ? "bg-accent/15 text-accent" : "text-muted-foreground hover:text-foreground"
          }`}
        >
          all
        </button>
        {(categoriesEnabled ? categories.map((c) => c.name) : tags).map((t) => (
          <button
            key={t}
            onClick={() => setTopic(t)}
            className={`rounded px-1.5 py-0.5 transition-colors ${
              topic === t ? "bg-accent/15 text-accent" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            {t}
          </button>
        ))}
        <span className="ml-auto text-muted-foreground/50">Enter to send · ^C to abort</span>
      </div>

      {/* Live RAG pipeline */}
      <div className="border-b border-border/40 bg-card/60">
        <PipelineViz stage={stage} />
        <TracePanel
          thinking={thinking}
          events={entries
            .filter((e): e is TraceEvent & Entry => e.kind === "plan" || e.kind === "reasoning" || e.kind === "tool")
            .map((e) => ({ kind: e.kind, text: e.text }))}
        />
      </div>

      {/* Conversation as terminal output */}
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
                    className="my-2 text-[13px] leading-relaxed"
                  >
                    <span className="text-accent">❯ </span>
                    <span className="text-foreground">{entry.text}</span>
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
                  </motion.div>
                )
              }
              if (entry.kind === "tool") {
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
              if (entry.kind === "plan") {
                return (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.15 }}
                    className="my-0.5 text-[11px] text-accent/80"
                  >
                    {entry.text}
                  </motion.div>
                )
              }
              if (entry.kind === "reasoning") {
                return (
                  <motion.div
                    key={i}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.15 }}
                    className="my-0.5 text-[11px] text-accent/50 italic"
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
                  className="my-2 whitespace-pre-wrap text-[13px] leading-relaxed text-secondary-foreground"
                >
                  {renderFormattedText(entry.text)}
                  {busy && i === entries.length - 1 && (
                    <motion.span
                      animate={{ opacity: [1, 0.2, 1] }}
                      transition={{ duration: 0.8, repeat: Infinity }}
                      className="inline-block h-3.5 w-2 bg-accent align-middle"
                    />
                  )}
                  {entry.tools.length > 0 && (
                    <span className="ml-2 text-[10px] text-accent/80">
                      [{entry.tools.join(", ")}]
                    </span>
                  )}
                </motion.div>
              )
            })}
          </AnimatePresence>
        </div>
      </ScrollArea>

      {/* Composer — framed & pinned to bottom */}
      {pendingApproval && (
        <div className="shrink-0 border-t border-warning/40 bg-warning/10 px-4 py-2">
          <div className="mx-auto flex max-w-3xl flex-wrap items-center gap-2 text-xs">
            <span className="text-warning">
              Approve <code className="font-mono">{pendingApproval.tool}</code>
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
        <div className="mx-auto flex max-w-3xl items-center gap-2 rounded-md border border-border/80 bg-background/80 px-3 py-2">
          <span className="text-accent font-bold">{busy ? "…" : "❯"}</span>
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
            className="flex-1 rounded bg-transparent text-[13px] text-foreground outline-none placeholder:text-muted-foreground focus-visible:ring-1 focus-visible:ring-accent/50"
            autoFocus
          />
          {busy && (
            <button
              className="text-[11px] text-muted-foreground hover:text-foreground"
              onClick={() => abortRef.current?.abort()}
            >
              ^C abort
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
