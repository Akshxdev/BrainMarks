import { useEffect, useRef, useState, type ReactNode } from "react"
import { AnimatePresence, motion } from "motion/react"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Button } from "@/components/ui/button"
import { StageStatus, stageLabel, type Stage } from "@/components/stage-status"
import { streamChat, getHealth, listTags, getCategories, approveTool, type ChatEvent, type Health, type SearchFilters } from "@/lib/api"
import { ScopeSelector, type ScopeOption } from "@/components/scope-selector"

type Entry =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string }
  | { kind: "note"; text: string }
  | { kind: "error"; text: string }

type PendingApproval = { tool: string; args: Record<string, unknown> }

export function ChatView() {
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
  const [pendingApproval, setPendingApproval] = useState<PendingApproval | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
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
  }, [])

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
          } else if (ev.type === "plan") {
            setStage("plan")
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
            setEntries((e) => [...e, { kind: "error", text: ev.error }])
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
        setEntries((e2) => [...e2, { kind: "error", text: e instanceof Error ? e.message : String(e) }])
      }
    } finally {
      setBusy(false)
      setActiveTool(null)
      setStatusVisible(false)
      setStage((prev) => (prev === "error" ? "error" : "idle"))
      abortRef.current = null
    }
  }

  // Render the agent's markdown answer: headers, lists, bold, italic, code, links.
  // Deliberately dependency-free (regex tokenizer) — keeps the bundle lean and
  // renders the constructs the LLM actually emits. Content is treated as data:
  // links are https-only, everything else is plain text (XSS-safe by construction).
  function renderInline(text: string, keyBase: string) {
    const tokens: ReactNode[] = []
    let lastIdx = 0
    const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s\)]+\))/g
    let m: RegExpExecArray | null
    let i = 0
    while ((m = re.exec(text)) !== null) {
      if (m.index > lastIdx) tokens.push(text.substring(lastIdx, m.index))
      const tok = m[1]
      if (tok.startsWith("**")) {
        tokens.push(<strong key={`${keyBase}-${i}`}>{tok.slice(2, -2)}</strong>)
      } else if (tok.startsWith("`")) {
        tokens.push(
          <code key={`${keyBase}-${i}`} className="rounded bg-muted/40 px-1 py-0.5 font-mono text-[12px]">
            {tok.slice(1, -1)}
          </code>,
        )
      } else if (tok.startsWith("[")) {
        const lm = /^\[([^\]]+)\]\((https?:\/\/[^\s\)]+)\)$/.exec(tok)
        if (lm) {
          tokens.push(
            <a key={`${keyBase}-${i}`} href={lm[2]} target="_blank" rel="noreferrer" className="text-accent underline hover:text-accent/80">
              {lm[1]}
            </a>,
          )
        } else {
          tokens.push(tok)
        }
      } else if (tok.startsWith("*")) {
        tokens.push(<em key={`${keyBase}-${i}`}>{tok.slice(1, -1)}</em>)
      } else {
        tokens.push(tok)
      }
      i++
      lastIdx = m.index + tok.length
    }
    if (lastIdx < text.length) tokens.push(text.substring(lastIdx))
    return tokens
  }

  function renderMarkdown(text: string) {
    const lines = text.split("\n")
    const out: ReactNode[] = []
    let inList: "ul" | "ol" | null = null
    let listItems: string[] = []
    let key = 0

    function flushList() {
      if (!inList || listItems.length === 0) return
      const Tag = inList === "ul" ? "ul" : "ol"
      out.push(
        <Tag key={`list-${key++}`} className="my-1 list-inside list-disc space-y-0.5 pl-1">
          {listItems.map((li, liKey) => (
            <li key={liKey}>{renderInline(li, `li-${key}-${liKey}`)}</li>
          ))}
        </Tag>,
      )
      inList = null
      listItems = []
    }

    for (const line of lines) {
      const trimmed = line.trim()
      const h = /^(#{1,3})\s+(.*)$/.exec(trimmed)
      if (h) {
        flushList()
        const level = h[1].length
        const Tag = (level === 1 ? "h1" : level === 2 ? "h2" : "h3") as "h1"
        out.push(
          <Tag key={`h-${key++}`} className="mt-3 mb-1 font-semibold text-foreground" style={{ fontSize: level === 1 ? "15px" : level === 2 ? "14px" : "13px" }}>
            {renderInline(h[2], `h-${key}`)}
          </Tag>,
        )
        continue
      }
      const ul = /^[-*]\s+(.*)$/.exec(trimmed)
      if (ul) {
        if (inList !== "ul") {
          flushList()
          inList = "ul"
        }
        listItems.push(ul[1])
        continue
      }
      const ol = /^\d+[.)]\s+(.*)$/.exec(trimmed)
      if (ol) {
        if (inList !== "ol") {
          flushList()
          inList = "ol"
        }
        listItems.push(ol[1])
        continue
      }
      flushList()
      if (trimmed === "---" || trimmed === "***" || trimmed === "___") {
        out.push(<hr key={`hr-${key++}`} className="my-2 border-border/60" />)
        continue
      }
      if (trimmed === "") {
        out.push(<div key={`gap-${key++}`} className="h-2" />)
        continue
      }
      out.push(
        <p key={`p-${key++}`} className="my-1 leading-relaxed">
          {renderInline(line, `p-${key}`)}
        </p>,
      )
    }
    flushList()
    return out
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
                      {renderMarkdown(entry.text)}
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
