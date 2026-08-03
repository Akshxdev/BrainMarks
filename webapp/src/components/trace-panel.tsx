import { useState } from "react"
import { AnimatePresence, motion } from "motion/react"

export type TraceEvent = { kind: "plan" | "reasoning" | "tool"; text: string }

const TRACE_KEY = "brainmarks.traceOpen"

// Deliberation trace: groups plan + reasoning + tool events into a collapsible panel.
// Collapse state persists across session nav via localStorage (keep-mounted pattern).
export function TracePanel({ events }: { events: TraceEvent[] }) {
  const [open, setOpen] = useState(() => localStorage.getItem(TRACE_KEY) !== "0")

  function toggle() {
    const next = !open
    setOpen(next)
    localStorage.setItem(TRACE_KEY, next ? "1" : "0")
  }

  const last = events[events.length - 1]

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
            {events.length === 0 ? (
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
