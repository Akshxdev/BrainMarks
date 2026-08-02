import { useEffect, useRef, useState } from "react"
import { AnimatePresence, motion } from "motion/react"
import { ScrollArea } from "@/components/ui/scroll-area"
import { PipelineViz, type Stage } from "@/components/pipeline"
import { streamChat, type ChatEvent } from "@/lib/api"

type Entry =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string; tools: string[] }
  | { kind: "tool"; text: string }

const TOPICS = ["all", "python", "ai", "systems"]

export function ChatView() {
  const [entries, setEntries] = useState<Entry[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState<Stage>("idle")
  const [topic, setTopic] = useState("all")
  const [threadId, setThreadId] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [entries, stage])

  async function send() {
    const q = input.trim()
    if (!q || busy) return
    setInput("")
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
          } else if (ev.type === "token") {
            setStage("synthesize")
            setEntries((e) => {
              const next = [...e]
              const last = next[next.length - 1]
              next[next.length - 1] =
                last.kind === "assistant" ? { ...last, text: last.text + ev.content } : last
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
          }
        },
        abort.signal,
        threadId ?? undefined,
      )
    } catch {
      setEntries((e) => [...e, { kind: "tool", text: "[error] backend unreachable" }])
    } finally {
      setBusy(false)
      setStage("idle")
      abortRef.current = null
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
        <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
          <span className={busy ? "text-accent" : ""}>{busy ? "▮ running" : "idle"}</span>
          {threadId && <span className="text-muted-foreground/60">· {threadId.slice(0, 8)}</span>}
        </div>
      </header>

      {/* Topic scope — like shell flags */}
      <div className="flex h-8 shrink-0 items-center gap-1 border-b border-border/60 bg-background px-4 text-[11px]">
        <span className="text-muted-foreground">--scope</span>
        {TOPICS.map((t) => (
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
        <span className="ml-auto text-muted-foreground/50">ctrl+k search</span>
      </div>

      {/* Live RAG pipeline */}
      <div className="border-b border-border/40 bg-card/60">
        <PipelineViz stage={stage} />
      </div>

      {/* Conversation as terminal output */}
      <ScrollArea className="flex-1" ref={scrollRef}>
        <div className="mx-auto max-w-3xl px-5 py-4">
          {entries.length === 0 && (
            <motion.div
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ duration: 0.4 }}
              className="mt-12 space-y-1 text-[13px] leading-relaxed"
            >
              <p className="text-muted-foreground">
                <span className="text-accent">#</span> brainmarks — agentic bookmark RAG
              </p>
              <p className="text-muted-foreground/70">
                $ ask about your bookmarks. retrieval: llamaindex · agent: langgraph · llm: litellm
              </p>
              <p className="text-muted-foreground/50">
                $ e.g. "what was that article about local-first architecture?"
              </p>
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
              return (
                <motion.div
                  key={i}
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ duration: 0.3 }}
                  className="my-2 whitespace-pre-wrap text-[13px] leading-relaxed text-secondary-foreground"
                >
                  {entry.text ||
                    (busy && i === entries.length - 1 ? (
                      <motion.span
                        animate={{ opacity: [1, 0.2, 1] }}
                        transition={{ duration: 0.8, repeat: Infinity }}
                        className="inline-block h-3.5 w-2 bg-accent align-middle"
                      />
                    ) : null)}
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

      {/* Composer — the prompt line */}
      <div className="shrink-0 border-t border-border bg-card px-4 py-3">
        <div className="mx-auto flex max-w-3xl items-center gap-2">
          <span className="text-accent">{busy ? "…" : "❯"}</span>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault()
                void send()
              }
            }}
            placeholder="ask anything…"
            className="flex-1 bg-transparent text-[13px] text-foreground outline-none placeholder:text-muted-foreground/50"
            autoFocus
          />
          {busy && (
            <button
              className="text-[11px] text-muted-foreground hover:text-foreground"
              onClick={() => abortRef.current?.abort()}
            >
              ^C
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
