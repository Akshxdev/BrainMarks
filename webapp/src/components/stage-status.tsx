import { AnimatePresence, motion } from "motion/react"
import { cn } from "@/lib/utils"

export type Stage = "idle" | "plan" | "retrieve" | "fuse" | "synthesize" | "error"

// Friendly human-readable labels — never raw tool names or plan JSON.
const TOOL_LABELS: Record<string, string> = {
  search_bookmarks: "searching your library",
  fetch_page: "fetching a page",
  web_search: "searching the web",
  query_memory: "recalling past context",
  remember: "remembering this for later",
}

function friendlyTool(tool: string): string {
  if (tool.startsWith("mcp__")) return "running an external tool"
  return TOOL_LABELS[tool] ?? "working on it"
}

export function stageLabel(stage: Stage, activeTool: string | null): string {
  if (stage === "error") return "something went wrong"
  if (stage === "plan") return "planning…"
  if (stage === "retrieve") return activeTool ? friendlyTool(activeTool) + "…" : "searching your library…"
  if (stage === "fuse") return "synthesizing…"
  if (stage === "synthesize") return "synthesizing…"
  return "ready"
}

// A slim status strip: shows what the agent is doing right now in plain
// language. Replaces the raw plan/reasoning/tool trace with a human summary.
export function StageStatus({
  stage,
  activeTool,
}: {
  stage: Stage
  activeTool: string | null
}) {
  const label = stageLabel(stage, activeTool)
  const working = stage !== "idle" && stage !== "error"

  return (
    <div className="flex items-center gap-2 px-4 py-1.5 text-[11px]">
      <span className="font-mono text-muted-foreground/60">status</span>
      <span
        className={cn(
          "flex items-center gap-1.5 font-mono",
          stage === "error" ? "text-destructive" : working ? "text-accent" : "text-muted-foreground/80",
        )}
        role="status"
        aria-live="polite"
      >
        {working && (
          <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-accent" />
        )}
        <AnimatePresence mode="wait">
          <motion.span
            key={label}
            initial={{ opacity: 0, y: 2 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
          >
            {label}
          </motion.span>
        </AnimatePresence>
      </span>
      <span className="ml-auto text-muted-foreground/40">{working ? "…" : "·"}</span>
    </div>
  )
}
