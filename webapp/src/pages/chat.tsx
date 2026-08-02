import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Textarea } from "@/components/ui/textarea"
import { streamChat, type ChatEvent } from "@/lib/api"

type Message = {
  role: "user" | "assistant"
  content: string
  tools: string[]
}

const TOPICS = ["All topics", "Python", "AI", "Systems"]

export function ChatView() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState("")
  const [busy, setBusy] = useState(false)
  const [topic, setTopic] = useState("All topics")
  const abortRef = useRef<AbortController | null>(null)
  const scrollRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight })
  }, [messages])

  async function send() {
    const q = input.trim()
    if (!q || busy) return
    setInput("")
    setMessages((m) => [...m, { role: "user", content: q, tools: [] }])
    setMessages((m) => [...m, { role: "assistant", content: "", tools: [] }])
    setBusy(true)
    const abort = new AbortController()
    abortRef.current = abort
    const tools: string[] = []
    try {
      await streamChat(
        q,
        (ev: ChatEvent) => {
          if (ev.type === "token") {
            setMessages((m) => {
              const next = [...m]
              const last = next[next.length - 1]
              next[next.length - 1] = { ...last, content: last.content + ev.content }
              return next
            })
          } else if (ev.type === "tool_start" && !tools.includes(ev.tool)) {
            tools.push(ev.tool)
            setMessages((m) => {
              const next = [...m]
              const last = next[next.length - 1]
              next[next.length - 1] = { ...last, tools: [...tools] }
              return next
            })
          }
        },
        abort.signal,
      )
    } catch {
      setMessages((m) => {
        const next = [...m]
        const last = next[next.length - 1]
        next[next.length - 1] = { ...last, content: last.content || "Error talking to backend." }
        return next
      })
    } finally {
      setBusy(false)
      abortRef.current = null
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex h-13 shrink-0 items-center gap-2 border-b border-border/50 bg-card px-5">
        <h1 className="text-sm font-medium">Chat with your bookmarks</h1>
        <div className="flex-1" />
        {TOPICS.map((t) => (
          <button
            key={t}
            onClick={() => setTopic(t)}
            className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
              topic === t
                ? "border-accent/40 bg-accent/10 text-accent"
                : "border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            {t}
          </button>
        ))}
        <Button variant="outline" size="sm" disabled>
          llama3.2:3b ⌄
        </Button>
      </header>
      <ScrollArea className="flex-1" ref={scrollRef}>
        <div className="mx-auto flex max-w-3xl flex-col gap-5 px-8 py-6">
          {messages.length === 0 && (
            <p className="mt-16 text-center text-sm text-muted-foreground">
              Ask about your bookmarks — "what was that article about local-first architecture?"
            </p>
          )}
          {messages.map((m, i) => (
            <div key={i} className={m.role === "user" ? "flex justify-end" : ""}>
              <div
                className={`max-w-[80%] rounded-lg border px-4 py-3 text-[13px] leading-relaxed ${
                  m.role === "user"
                    ? "border-accent/20 bg-accent/10 text-foreground"
                    : "border-border bg-muted/40 text-secondary-foreground"
                }`}
              >
                {m.content || (busy && i === messages.length - 1 ? (
                  <span className="inline-block h-3.5 w-1.5 animate-pulse bg-accent align-middle" />
                ) : null)}
                {m.tools.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {m.tools.map((t) => (
                      <span key={t} className="rounded-full border border-accent/30 bg-accent/5 px-2 py-0.5 text-[10px] text-accent">
                        {t}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      </ScrollArea>
      <div className="shrink-0 border-t border-border/50 bg-card px-8 py-3">
        <div className="mx-auto flex max-w-3xl gap-2">
          <Textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault()
                void send()
              }
            }}
            placeholder="Ask about your bookmarks… (Ctrl+K to search)"
            rows={1}
            className="min-h-9 resize-none bg-popover"
          />
          <Button onClick={() => void send()} disabled={busy || !input.trim()}>
            Send
          </Button>
        </div>
      </div>
    </div>
  )
}
