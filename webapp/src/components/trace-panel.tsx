import { useState } from "react"
import { AnimatePresence, motion } from "motion/react"

export type TraceEvent = { kind: "plan" | "reasoning" | "tool"; text: string }

const TRACE_KEY = "brainmarks.traceOpen"
const THINKING_KEY = "brainmarks.thinkingOpen"

// Deliberation trace: groups plan + reasoning + tool events into a collapsible panel.
// Collapse state persists across session nav via localStorage (keep-mounted pattern).
export function TracePanel({ events, thinking }: { events: TraceEvent[]; thinking?: string }) {
  const [open, setOpen] = useState(() => localStorage.getItem(TRACE_KEY) !== "0")
  const [thinkingOpen, setThinkingOpen] = useState(() => localStorage.getItem(THINKING_KEY) === "1")

  function toggle() {
    const next = !open
    setOpen(next)
    localStorage.setItem(TRACE_KEY, next ? "1" : "0")
  }

  const last = events[events.length - 1]
  const hasThinking = !!thinking && thinking.trim().length > 0

  return (
    <div className="border-t border-border/40">
      <div className="flex items-center gap-2 px-4 py-1.5 text-[10px]">
        <button
          type="button"
          onClick={toggle}
          aria-expanded={open}
          aria-controls="trace-panel"
          className="flex items-center gap-1.5 rounded px-1 py-0.5 text-muted-foreground hover:text-foreground"
        >
          <motion.span animate={{ rotate: open ? 90 : 0 }} transition={{ duration: 0.15 }} className="inline-block">
            ▸
          </motion.span>
          <span className="font-medium tracking-wider text-muted-foreground/70">deliberation trace</span>
          <span className="rounded bg-muted/40 px-1.5 py-0.5 text-accent">{events.length}</span>
        </button>
        {!open && last && (
          <span className="truncate text-muted-foreground/60">· {last.text}</span>
        )}
      </div>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            key="trace-body"
            id="trace-panel"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.18 }}
            className="overflow-hidden"
          >
            {/* Thinking tokens — hidden by default, expandable */}
            {hasThinking && (
              <div className="px-4 py-0.5">
                <button
                  type="button"
                  onClick={() => {
                    setThinkingOpen(!thinkingOpen)
                    localStorage.setItem(THINKING_KEY, thinkingOpen ? "0" : "1")
                  }}
                  aria-expanded={thinkingOpen}
                  className="flex items-center gap-1.5 rounded px-1 py-0.5 text-[10px] text-muted-foreground/70 hover:text-foreground"
                >
                  <motion.span animate={{ rotate: thinkingOpen ? 90 : 0 }} transition={{ duration: 0.15 }} className="inline-block">
                    ▸
                  </motion.span>
                  thinking
                </button>
                {thinkingOpen && (
                  <div className="max-h-40 overflow-y-auto border-l border-border/40 pl-3 font-mono text-[10px] leading-relaxed text-muted-foreground/50 italic whitespace-pre-wrap">
                    {thinking}
                  </div>
                )}
              </div>
            )}

            {events.length === 0 && !hasThinking ? (
              <p className="px-4 pb-2 text-[11px] text-muted-foreground/50">
                No deliberation events yet — ask a question to see the agent's plan and tool use.
              </p>
            ) : (
              <div className="max-h-48 overflow-y-auto px-4 pb-2 font-mono">
                {events.map((ev, i) => (
                  <div
                    key={i}
                    className={
                      "py-0.5 text-[11px] " +
                      (ev.kind === "plan"
                        ? "text-accent"
                        : ev.kind === "reasoning"
                          ? "text-accent/70"
                          : "text-muted-foreground/70")
                    }
                  >
                    {ev.text}
                  </div>
                ))}
              </div>
            )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
