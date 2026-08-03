import { AnimatePresence, motion } from "motion/react"

export type Stage = "idle" | "plan" | "retrieve" | "fuse" | "synthesize" | "error"

const STAGES: { key: Stage; label: string; hint: string }[] = [
  { key: "plan", label: "PLAN", hint: "plan-then-execute" },
  { key: "retrieve", label: "RETRIEVE", hint: "vector · bm25" },
  { key: "fuse", label: "FUSE", hint: "rrf · dedupe" },
  { key: "synthesize", label: "SYNTHESIZE", hint: "langgraph · litellm" },
]

function stageState(stage: Stage, current: Stage) {
  if (current === "error") return "error"
  if (stage === current) return "active"
  const order = STAGES.map((s) => s.key)
  return order.indexOf(stage) < order.indexOf(current) ? "done" : "pending"
}

export function PipelineViz({ stage }: { stage: Stage }) {
  return (
    <div className="flex items-center gap-1 px-4 py-1.5 text-[10px]">
      <span className="mr-1 text-muted-foreground/60">pipeline</span>
      {STAGES.map((s) => {
        const state = stageState(s.key, stage)
        return (
          <div key={s.key} className="flex items-center gap-1">
            <AnimatePresence mode="wait">
              <motion.div
                key={s.key + state}
                initial={{ opacity: 0, y: 2 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.15 }}
                className={`rounded-sm border px-1.5 py-0.5 transition-colors duration-300 ${
                  state === "error"
                    ? "border-destructive/60 bg-destructive/15 text-destructive shadow-[0_0_10px_rgba(251,86,91,0.25)]"
                    : state === "active"
                      ? "border-accent/60 bg-accent/15 text-accent shadow-[0_0_10px_rgba(0,217,146,0.25)]"
                      : state === "done"
                        ? "border-border/60 text-muted-foreground/80"
                        : "border-border/30 text-muted-foreground/40"
                }`}
              >
                {s.label}
                {state === "active" && (
                  <span className="ml-1 inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-accent align-middle" />
                )}
                {state === "error" && (
                  <span className="ml-1 inline-block h-1.5 w-1.5 rounded-full bg-destructive align-middle" />
                )}
              </motion.div>
            </AnimatePresence>
            {s.key !== "synthesize" && <span className="text-muted-foreground/30">→</span>}
          </div>
        )
      })}
      <span className="ml-auto text-muted-foreground/50">
        {stage === "error" ? "failed" : stage === "idle" ? "standby" : STAGES.find((x) => x.key === stage)?.hint}
      </span>
    </div>
  )
}
