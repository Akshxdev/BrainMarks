import { useEffect, useState, type ReactNode } from "react"
import { animate, motion } from "motion/react"
import { AccordionRow } from "@/components/accordion-row"
import { Markdown } from "@/components/markdown"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Topbar } from "@/components/layout"
import { getHealth, getMemories, clearMemories, deleteMemory, listDigests, generateDigest, getDigest, getDigestStatus, listTraces, clearTraces, runEvals, listEvals, clearEvals, getAdminConfig, getCacheStats, clearCaches, getGuardrailStats, getIndexStats, reindexAll, clearIndexAll, type Health, type MemoryItem, type RunTraceData, type EvalResult, type EvalCase } from "@/lib/api"

function CountUp({ value }: { value: number }) {
  const [display, setDisplay] = useState(0)
  useEffect(() => {
    const controls = animate(0, value, {
      duration: 0.8,
      ease: "easeOut",
      onUpdate: (v) => setDisplay(Math.round(v)),
    })
    return () => controls.stop()
  }, [value])
  return <>{display}</>
}

// Section-level collapse: each history section (Observability/Traceability/
// Evaluations) is a card whose body collapses to a compact summary, so runs
// never accumulate into a tall, stretched dashboard.
function CollapsibleSection({
  title,
  hint,
  summary,
  actions,
  children,
  defaultOpen = false,
  openWhen = false,
}: {
  title: string
  hint?: string
  summary: ReactNode
  actions?: ReactNode
  children: ReactNode
  defaultOpen?: boolean
  openWhen?: boolean
}) {
  const [open, setOpen] = useState(defaultOpen)
  useEffect(() => {
    if (openWhen && !open) setOpen(true)
  }, [openWhen]) // eslint-disable-line react-hooks/exhaustive-deps
  const panelId = `${title.toLowerCase()}-panel`
  return (
    <Card className="mt-4">
      <CardHeader>
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((o) => !o)}
            className="flex min-w-0 cursor-pointer items-center gap-2 rounded-sm text-left transition-colors hover:bg-muted/40 focus:outline-none focus-visible:ring-1 focus-visible:ring-accent"
          >
            <span
              aria-hidden="true"
              className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-sm text-[11px] text-accent transition-transform ${open ? "rotate-90" : ""}`}
            >
              ▸
            </span>
            <span className="min-w-0">
              <span className="flex items-center gap-2">
                <CardTitle className="text-sm">{title}</CardTitle>
                <span className="rounded bg-muted/40 px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">{summary}</span>
              </span>
              {hint && <span className="block truncate text-[10px] text-muted-foreground/60">{hint}</span>}
            </span>
          </button>
          {actions}
        </div>
      </CardHeader>
      {open && <CardContent id={panelId}>{children}</CardContent>}
    </Card>
  )
}

function fmtTime(ts: number | undefined): string {
  if (!ts) return ""
  return new Date(ts * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })
}

function EvalCaseRow({ id, c }: { id: string; c: EvalCase }) {
  const [open, setOpen] = useState(false)
  return (
    <AccordionRow
      id={id}
      open={open}
      onToggle={() => setOpen((o) => !o)}
      header={
        <div className="flex w-full items-center gap-2">
          <span className={c.passed ? "text-success" : "text-destructive"} aria-hidden="true">
            {c.passed ? "✓" : "✗"}
          </span>
          <span className="min-w-0 flex-1 truncate text-[11px] text-secondary-foreground">{c.question}</span>
          <span className="shrink-0 text-[10px] text-muted-foreground">
            <span className={c.retrieval_ok ? "text-success" : "text-destructive"}>{c.retrieval_ok ? "source found" : "no source"}</span>
            {" · "}
            <span className={c.citation_ok ? "text-success" : "text-destructive"}>{c.citation_ok ? "cited" : "no citation"}</span>
          </span>
        </div>
      }
    >
      <div className="space-y-1">
        {c.found && c.found.length > 0 && (
          <div className="text-[10px] text-muted-foreground">
            <span className="text-muted-foreground/50">found: </span>
            <span className="break-all">{c.found.slice(0, 3).join(", ")}</span>
          </div>
        )}
        {c.answer_preview && (
          <div className="max-h-24 overflow-y-auto rounded bg-background/50 p-1.5 font-mono text-[9px] leading-snug text-muted-foreground/80 whitespace-pre-wrap">
            {c.answer_preview}
          </div>
        )}
        {c.error && <div className="text-[10px] text-destructive">{c.error}</div>}
      </div>
    </AccordionRow>
  )
}

// Per-test detail: what was asked, whether the source was found + cited, and a
// snippet of the answer. Also renders live-sample entries (P2-J6) — no ground
// truth, just judge/faithfulness/relevancy scores on a real response.
function EvalRunDetail({ result, open, onToggle, id }: { result: EvalResult; open: boolean; onToggle: () => void; id: string }) {
  const cases = result.cases ?? []
  const isLive = result.harness === "live-sample"
  if (isLive) {
    return (
      <AccordionRow
        id={id}
        open={open}
        onToggle={onToggle}
        header={
          <div className="flex w-full items-center justify-between gap-2">
            <span className="min-w-0 truncate text-[11px] text-foreground">
              <span className="font-semibold text-accent">live sample</span>
              <span className="ml-1.5 text-muted-foreground">{result.question}</span>
            </span>
            <span className="flex shrink-0 items-center gap-2 text-[10px] text-muted-foreground">
              {result.timestamp != null && <span>{fmtTime(result.timestamp)}</span>}
            </span>
          </div>
        }
      >
        <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-muted-foreground">
          <span>judge <span className="text-accent/90">{result.judge_score != null ? result.judge_score.toFixed(2) : "—"}</span></span>
          <span>faithfulness <span className="text-accent/90">{result.faithfulness != null ? result.faithfulness.toFixed(2) : "—"}</span></span>
          <span>relevancy <span className="text-accent/90">{result.answer_relevancy != null ? result.answer_relevancy.toFixed(2) : "—"}</span></span>
          <span>· {(result.latency_ms / 1000).toFixed(1)}s</span>
        </div>
      </AccordionRow>
    )
  }
  return (
    <AccordionRow
      id={id}
      open={open}
      onToggle={onToggle}
      header={
        <div className="flex w-full items-center justify-between gap-2">
          <span className="text-[11px] text-foreground">
            <span className="font-semibold text-accent">{result.passed}/{result.total}</span> checks passed
            {" · "}{Math.round(result.pass_rate * 100)}%
          </span>
          <span className="flex shrink-0 items-center gap-2 text-[10px] text-muted-foreground">
            {result.judge_enabled && result.judge_avg != null && <span>judge {result.judge_avg.toFixed(2)}</span>}
            <span>{(result.latency_ms / 1000).toFixed(1)}s</span>
            {result.timestamp != null && <span>{fmtTime(result.timestamp)}</span>}
          </span>
        </div>
      }
    >
      {cases.length === 0 ? (
        <div className="text-[10px] text-muted-foreground">No per-test details recorded for this run.</div>
      ) : (
        <div className="space-y-1">
          {cases.map((c, i) => (
            <EvalCaseRow key={i} id={`${id}-case-${i}`} c={c} />
          ))}
        </div>
      )}
    </AccordionRow>
  )
}

function EvalRunCard({ result }: { result: EvalResult }) {
  const [open, setOpen] = useState(false)
  return (
    <EvalRunDetail id="eval-latest" result={result} open={open} onToggle={() => setOpen((o) => !o)} />
  )
}

// Observability row: collapsed → query + outcome + metrics + time; expanded → human summary.
function RunAccordion({ id, trace: t, open, onToggle }: { id: string; trace: RunTraceData; open: boolean; onToggle: () => void }) {
  const ok = t.outcome === "ok"
  const toolNames = t.tools.map((x) => x.name)
  return (
    <AccordionRow
      id={id}
      open={open}
      onToggle={onToggle}
      header={
        <div className="flex w-full items-center justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className={`shrink-0 text-[11px] ${ok ? "text-success" : "text-destructive"}`} aria-hidden="true">{ok ? "✓" : "✗"}</span>
              <span className="truncate text-[13px] font-medium text-foreground">{t.query}</span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-muted-foreground">
              <span>{ok ? "completed" : "failed"}</span>
              <span>{(t.tokens_in + t.tokens_out).toLocaleString()} tok</span>
              {t.cost_usd > 0 && <span title="Estimated API cost">${t.cost_usd.toFixed(4)}</span>}
              <span>{(t.latency_ms / 1000).toFixed(1)}s</span>
              <span>{fmtTime(t.started_at)}</span>
              {t.live_eval && <span className="rounded bg-accent/10 px-1 py-0.5 font-mono text-[9px] text-accent" title="Sampled live auto-eval">eval {t.live_eval.judge_score.toFixed(2)}</span>}
            </div>
          </div>
          <span className="hidden shrink-0 font-mono text-[9px] text-muted-foreground/50 md:block">{t.thread_id.slice(0, 8)}</span>
        </div>
      }
    >
      {t.error && <div className="mb-1.5 text-[10px] text-destructive">{t.error}</div>}
      <div className="space-y-2">
        <div className="rounded border border-border/40 bg-muted/20 p-2 text-[11px] text-muted-foreground">
          <span className="font-mono text-accent">prompt:</span> {t.query}
        </div>
        <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 text-[10px] text-muted-foreground sm:grid-cols-4">
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">tokens</div>
            <div className="text-[12px] text-secondary-foreground">{(t.tokens_in + t.tokens_out).toLocaleString()}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">cost</div>
            <div className="text-[12px] text-secondary-foreground">${t.cost_usd.toFixed(4)}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">latency</div>
            <div className="text-[12px] text-secondary-foreground">{(t.latency_ms / 1000).toFixed(1)}s</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">tools</div>
            <div className="text-[12px] text-secondary-foreground">{t.tools.length}</div>
          </div>
        </div>
        {t.live_eval && (
          <div className="rounded border border-accent/30 bg-accent/5 p-1.5 text-[10px] text-muted-foreground">
            <span className="font-mono text-accent">live eval:</span> judge <span className="text-accent/90">{t.live_eval.judge_score.toFixed(2)}</span>
            {" · "}faithfulness <span className="text-accent/90">{t.live_eval.faithfulness != null ? t.live_eval.faithfulness.toFixed(2) : "—"}</span>
            {" · "}relevancy <span className="text-accent/90">{t.live_eval.answer_relevancy != null ? t.live_eval.answer_relevancy.toFixed(2) : "—"}</span>
          </div>
        )}
        {toolNames.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {toolNames.map((name, i) => (
              <span key={i} className="rounded bg-muted/40 px-1.5 py-0.5 font-mono text-[9px] text-muted-foreground">{name}</span>
            ))}
          </div>
        )}
      </div>
      {t.plan.length > 0 && (
        <ol className="mt-1.5 list-inside list-decimal space-y-0.5 text-[10px] text-muted-foreground">
          {t.plan.map((step, i) => (
            <li key={i} className="leading-snug">{step}</li>
          ))}
        </ol>
      )}
    </AccordionRow>
  )
}

// Traceability row: collapsed → query + outcome + thread + time; expanded → raw trace detail.
function TraceAccordion({ id, trace: t, open, onToggle }: { id: string; trace: RunTraceData; open: boolean; onToggle: () => void }) {
  const ok = t.outcome === "ok"
  return (
    <AccordionRow
      id={id}
      open={open}
      onToggle={onToggle}
      header={
        <div className="flex w-full items-center justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className={`shrink-0 text-[11px] ${ok ? "text-success" : "text-destructive"}`} aria-hidden="true">{ok ? "✓" : "✗"}</span>
              <span className="truncate text-[13px] font-medium text-foreground">{t.query}</span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[10px] text-muted-foreground">
              <span>{t.tools.length} tool call{t.tools.length === 1 ? "" : "s"}</span>
              <span aria-hidden="true" className="text-muted-foreground/40">·</span>
              <span>${t.cost_usd.toFixed(4)}</span>
              <span aria-hidden="true" className="text-muted-foreground/40">·</span>
              <span>{(t.latency_ms / 1000).toFixed(1)}s</span>
              <span aria-hidden="true" className="text-muted-foreground/40">·</span>
              <span>{fmtTime(t.started_at)}</span>
            </div>
          </div>
          <span className="shrink-0 font-mono text-[9px] text-muted-foreground/60">{t.thread_id.slice(0, 8)}</span>
        </div>
      }
    >
      <div className="space-y-2 font-mono text-[10px] text-muted-foreground">
        <div className="rounded border border-border/40 bg-muted/20 p-1.5 text-[10px] text-muted-foreground">
          <span className="font-mono text-accent">prompt:</span> {t.query}
        </div>
        {t.plan.length > 0 && (
          <div>
            <div className="mb-0.5 text-[9px] uppercase tracking-wider text-muted-foreground/50">steps</div>
            <ol className="list-inside list-decimal space-y-0.5">
              {t.plan.map((step, i) => (
                <li key={i} className="leading-snug">{step}</li>
              ))}
            </ol>
          </div>
        )}
        {t.tools.length > 0 && (
          <div>
            <div className="mb-0.5 text-[9px] uppercase tracking-wider text-muted-foreground/50">tool calls</div>
            <ul className="space-y-0.5">
              {t.tools.map((tool, i) => (
                <li key={i} className="flex justify-between gap-2">
                  <span className="text-accent/80">▸ {tool.name}</span>
                  <span className="shrink-0">{tool.latency_ms}ms</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="grid grid-cols-2 gap-x-4 gap-y-0.5 sm:grid-cols-4">
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">tokens</div>
            <div className="text-secondary-foreground">{(t.tokens_in + t.tokens_out).toLocaleString()}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">cost</div>
            <div className="text-secondary-foreground">${t.cost_usd.toFixed(5)}</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">latency</div>
            <div className="text-secondary-foreground">{(t.latency_ms / 1000).toFixed(2)}s</div>
          </div>
          <div>
            <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">thread</div>
            <div className="truncate text-secondary-foreground">{t.thread_id.slice(0, 8)}</div>
          </div>
        </div>
        {t.live_eval && (
          <div className="rounded border border-accent/30 bg-accent/5 p-1.5">
            <div className="mb-0.5 text-[9px] uppercase tracking-wider text-accent/70">live eval · sampled</div>
            <div className="flex flex-wrap gap-x-3 gap-y-0.5">
              <span>judge <span className="text-accent/90">{t.live_eval.judge_score.toFixed(2)}</span></span>
              <span>faithfulness <span className="text-accent/90">{t.live_eval.faithfulness != null ? t.live_eval.faithfulness.toFixed(2) : "—"}</span></span>
              <span>relevancy <span className="text-accent/90">{t.live_eval.answer_relevancy != null ? t.live_eval.answer_relevancy.toFixed(2) : "—"}</span></span>
            </div>
          </div>
        )}
        {t.error && <div className="text-destructive">{t.error}</div>}
      </div>
    </AccordionRow>
  )
}

// Digest card: title + date + first-line summary; expands to load + render the
// full body as markdown (lazy fetch on first expand).
function DigestCard({ digest, featured = false }: { digest: { id: string; title: string; created_at?: string }; featured?: boolean }) {
  const [open, setOpen] = useState(false)
  const [body, setBody] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function toggle() {
    const next = !open
    setOpen(next)
    if (next && body === null) {
      setLoading(true)
      try {
        const d = await getDigest(digest.id)
        setBody(d.body)
      } catch {
        setBody("")
      } finally {
        setLoading(false)
      }
    }
  }

  const preview = (digest.title || "").split("\n")[0]
  return (
    <AccordionRow
      id={`digest-${digest.id}`}
      open={open}
      onToggle={() => void toggle()}
      header={
        <div className="flex w-full items-center justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <span className="truncate text-[12px] font-medium text-foreground">{digest.title}</span>
              {featured && <span className="shrink-0 rounded bg-accent/10 px-1.5 py-0.5 font-mono text-[9px] text-accent">latest</span>}
            </div>
            {digest.created_at && <div className="mt-0.5 text-[10px] text-muted-foreground/60">{digest.created_at.slice(0, 16)}</div>}
          </div>
          {preview && <span className="hidden max-w-xs truncate text-[10px] text-muted-foreground/70 sm:block">{preview}</span>}
        </div>
      }
    >
      {loading ? (
        <div className="text-[11px] text-muted-foreground animate-pulse">Loading digest…</div>
      ) : body ? (
        <div className="rounded border border-accent/20 bg-accent/5 p-3 text-[12px] leading-relaxed text-secondary-foreground">
          <Markdown text={body} />
        </div>
      ) : (
        <div className="text-[11px] text-muted-foreground">Could not load this digest.</div>
      )}
    </AccordionRow>
  )
}

function CacheStatCard({ label, entries, hits }: { label: string; entries: number; hits: number }) {
  return (
    <div className="rounded border border-border/50 bg-muted/20 p-3">
      <div className="text-[11px] font-medium text-foreground">{label} cache</div>
      <div className="mt-1.5 flex items-baseline gap-3">
        <div>
          <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">entries</div>
          <div className="font-mono text-[16px] text-secondary-foreground">{entries.toLocaleString()}</div>
        </div>
        <div>
          <div className="text-[9px] uppercase tracking-wider text-muted-foreground/50">hits</div>
          <div className="font-mono text-[16px] text-accent">{hits.toLocaleString()}</div>
        </div>
      </div>
    </div>
  )
}

export function DashboardView({ section = "overview" }: { section?: string }) {
  const [health, setHealth] = useState<Health | null>(null)
  const [evalCfg, setEvalCfg] = useState<{ judge: boolean; sampling: string; deepEval: boolean }>({ judge: false, sampling: "off", deepEval: false })
  const [guardrailCfg, setGuardrailCfg] = useState<{ privacy: string; policies: Record<string, string> }>({ privacy: "strict", policies: {} })
  const [guardrailStats, setGuardrailStats] = useState<{ interrupts: number; approved: number; denied: number; last_activity: number | null } | null>(null)
  const [bookmarks, setBookmarks] = useState<{ total: number; active: number; dead: number; failed: number; pending: number; indexed: number; vectors: number }>({
    total: 0,
    active: 0,
    dead: 0,
    failed: 0,
    pending: 0,
    indexed: 0,
    vectors: 0,
  })
  const [reindexing, setReindexing] = useState(false)
  const [reindexProgress, setReindexProgress] = useState<{ done: number; total: number } | null>(null)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [clearing, setClearing] = useState(false)
  const [digests, setDigests] = useState<{ id: string; title: string }[]>([])
  const [digesting, setDigesting] = useState(false)
  const [digestProgress, setDigestProgress] = useState<string>("")
  const [traces, setTraces] = useState<RunTraceData[]>([])
  const [tracesError, setTracesError] = useState(false)
  const [evalsError, setEvalsError] = useState(false)
  const [cacheStats, setCacheStats] = useState<{ entries: { embeddings: number; retrieval: number; answers: number }; hits: { embedding: number; retrieval: number; answer: number } } | null>(null)
  const [cacheCfg, setCacheCfg] = useState<{ answerTtl: number; liveTtl: number; liveEnabled: boolean }>({ answerTtl: 24, liveTtl: 1, liveEnabled: true })
  const [cacheClearing, setCacheClearing] = useState(false)
  const [expandedObs, setExpandedObs] = useState<string | null>(null)
  const [expandedTrace, setExpandedTrace] = useState<string | null>(null)
  const [expandedEval, setExpandedEval] = useState<number | null>(null)
  const [evals, setEvals] = useState<EvalResult[]>([])
  const [evalRun, setEvalRun] = useState<EvalResult | null>(null)
  const [runningEval, setRunningEval] = useState(false)

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null))
    getIndexStats()
      .then((s) => setBookmarks({ total: s.total, active: s.active, dead: s.dead, failed: s.failed, pending: s.pending, indexed: s.indexed ?? 0, vectors: s.vectors }))
      .catch(() => setBookmarks({ total: 0, active: 0, dead: 0, failed: 0, pending: 0, indexed: 0, vectors: 0 }))
    getMemories().then(setMemories).catch(() => setMemories([]))
    listDigests().then(setDigests).catch(() => setDigests([]))
    getAdminConfig()
      .then((cfg: any) =>
        setEvalCfg({ judge: !!cfg.eval_llm_judge, sampling: cfg.eval_live_sampling ?? "off", deepEval: !!cfg.eval_rag_metrics || !!cfg.eval_agent_metrics }),
      )
      .catch(() => {})
    getAdminConfig()
      .then((cfg: any) => setGuardrailCfg({ privacy: cfg.privacy_mode ?? "strict", policies: cfg.tool_policies ?? {} }))
      .catch(() => {})
    getGuardrailStats().then(setGuardrailStats).catch(() => setGuardrailStats(null))
    getCacheStats().then(setCacheStats).catch(() => setCacheStats(null))
    getAdminConfig()
      .then((cfg: any) =>
        setCacheCfg({ answerTtl: cfg.cache_answer_ttl_hours ?? 24, liveTtl: cfg.cache_live_tools_ttl_hours ?? 1, liveEnabled: cfg.cache_live_tools ?? true }),
      )
      .catch(() => {})
    void loadTraces()
    void loadEvals()
  }, [])

  async function loadTraces() {
    try {
      setTraces(await listTraces())
      setTracesError(false)
    } catch {
      setTracesError(true)
    }
  }

  async function loadEvals() {
    try {
      setEvals(await listEvals())
      setEvalsError(false)
    } catch {
      setEvalsError(true)
    }
  }

  async function handleClearTraces() {
    if (!window.confirm("Clear this session's run traces? This cannot be undone.")) return
    try {
      await clearTraces()
      setTraces([])
    } catch {
      /* ignore */
    }
  }

  async function handleClearCaches() {
    if (!window.confirm("Clear all caches? This cannot be undone.")) return
    setCacheClearing(true)
    try {
      await clearCaches()
      setCacheStats(await getCacheStats())
    } catch {
      /* ignore */
    } finally {
      setCacheClearing(false)
    }
  }

  async function handleReindex() {
    if (!window.confirm("Re-index everything? Drops the vector index and re-embeds all active sources. This can take a while.")) return
    setReindexing(true)
    setReindexProgress(null)
    // Immediately reflect the drop: vector count goes to 0 the moment the server
    // clears the index (#340), then rebuild progress climbs.
    setBookmarks((prev) => ({ ...prev, vectors: 0 }))
    try {
      const res = await reindexAll((ev) => {
        if (ev.type === "clear") setBookmarks((prev) => ({ ...prev, vectors: 0 }))
        else if (ev.type === "progress") setReindexProgress({ done: ev.done, total: ev.total })
      })
      setBookmarks(await getIndexStats())
      setStatusMsg(`Re-index complete — ${res.reindexed_count} sources re-indexed.`)
    } catch (e: any) {
      setStatusMsg(`Re-index failed: ${e?.message ?? e}`)
    } finally {
      setReindexing(false)
      setReindexProgress(null)
    }
  }

  async function handleClearIndex() {
    if (!window.confirm("Clear the vector index? Bookmarks stay in the library; you can Re-index anytime.")) return
    setReindexing(true)
    try {
      await clearIndexAll()
      setBookmarks((prev) => ({ ...prev, vectors: 0 }))
      setStatusMsg("Index cleared — bookmarks kept. Use Re-index to rebuild.")
    } catch (e: any) {
      setStatusMsg(`Clear index failed: ${e?.message ?? e}`)
    } finally {
      setReindexing(false)
    }
  }

  async function handleRunEval() {
    setRunningEval(true)
    try {
      const result = await runEvals()
      setEvalRun(result)
      await loadEvals()
    } catch {
      setEvalRun({ harness: "golden-set", total: 0, passed: 0, failed: 1, pass_rate: 0, latency_ms: 0, cases: [] })
    } finally {
      setRunningEval(false)
    }
  }

  async function handleClearEvals() {
    if (!window.confirm("Clear eval history? This cannot be undone.")) return
    try {
      await clearEvals()
      setEvals([])
      setEvalRun(null)
    } catch {
      /* ignore */
    }
  }

  async function pollDigestStatus() {
    let running = true
    while (running) {
      await new Promise((r) => setTimeout(r, 2000))
      try {
        const st = await getDigestStatus()
        if (st.status === "running") {
          const pct = st.total_topics ? `topic ${st.current_topic ?? 0}/${st.total_topics}` : "…"
          setDigestProgress(`Summarizing ${pct}${st.topic ? `: ${st.topic}` : ""}`)
          setDigesting(true)
        } else if (st.status === "done" && st.generated_id) {
          setDigesting(false)
          setDigestProgress("")
          await listDigests().then(setDigests).catch(() => {})
          running = false
        } else {
          setDigesting(false)
          setDigestProgress("")
          running = false
        }
      } catch {
        setDigesting(false)
        running = false
      }
    }
  }

  async function handleGenerateDigest() {
    setDigesting(true)
    setDigestProgress("Starting…")
    try {
      await generateDigest()
      void pollDigestStatus()
    } catch {
      setDigestProgress("")
      setDigesting(false)
    }
  }

  async function handleClearMemory() {
    if (!window.confirm("Clear all saved memories? This cannot be undone.")) return
    setClearing(true)
    try {
      await clearMemories()
      setMemories([])
    } finally {
      setClearing(false)
    }
  }

  async function handleDeleteMemory(id: string) {
    try {
      await deleteMemory(id)
      setMemories((prev) => prev.filter((m) => m.id !== id))
    } catch {
      /* ignore */
    }
  }

  // Live index truth: distinct bookmarks with vectors in Chroma (#honest-indexed).
  // Falls back to the SQLite `active` count for older backends that don't report it.
  const indexed = bookmarks.indexed !== undefined ? bookmarks.indexed : bookmarks.active
  const pct = bookmarks.total > 0 ? Math.round((indexed / bookmarks.total) * 100) : 0

  return (
    <>
      <Topbar title="Dashboard">
        <span className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="h-2 w-2 rounded-full bg-success" /> Indexed {indexed}/{bookmarks.total}
        </span>
      </Topbar>
      <ScrollArea className="flex-1">
        <div className="mx-auto max-w-4xl p-6">
          {!health && (
            <div className="mb-4 rounded-md border border-destructive/40 bg-destructive/10 p-4 text-xs text-destructive flex items-center justify-between">
              <div>
                <strong className="font-semibold">Backend Offline:</strong> BrainMarks server is unreachable at http://127.0.0.1:8008.
              </div>
              <span className="text-[11px] font-mono text-muted-foreground">run: brainmarks start</span>
            </div>
          )}

          {section === "overview" && (
          <>
          {statusMsg && (
            <div className="mb-4 rounded-md border border-accent/40 bg-accent/10 p-3 text-xs text-accent-foreground flex items-center justify-between">
              <span>{statusMsg}</span>
              <button className="text-[11px] text-muted-foreground hover:text-foreground" onClick={() => setStatusMsg(null)}>✕</button>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
              <Card>
                <CardContent className="pt-5">
                  <div className="text-3xl font-bold tracking-tight text-foreground">
                    <CountUp value={bookmarks.total} />
                  </div>
                  <div className="text-xs font-medium text-muted-foreground mt-1">Bookmarks</div>
                </CardContent>
              </Card>
            </motion.div>
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.05 }}>
              <Card>
                <CardContent className="pt-5">
                  <div className="text-3xl font-bold tracking-tight text-accent">
                    <CountUp value={indexed} />
                  </div>
                  <div className="text-xs font-medium text-muted-foreground mt-1">Indexed</div>
                </CardContent>
              </Card>
            </motion.div>
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.1 }}>
              <Card>
                <CardContent className="pt-5">
                  <div className="text-3xl font-bold tracking-tight text-destructive">
                    <CountUp value={bookmarks.dead} />
                  </div>
                  <div className="text-xs font-medium text-muted-foreground mt-1">Dead links</div>
                </CardContent>
              </Card>
            </motion.div>
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.15 }}>
              <Card>
                <CardContent className="pt-5">
                  <div className="text-3xl font-bold tracking-tight text-foreground">
                    {health?.version ?? "—"}
                  </div>
                  <div className="text-xs font-medium text-muted-foreground mt-1">Backend version</div>
                </CardContent>
              </Card>
            </motion.div>
          </div>
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay: 0.2 }}
          >
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Indexing progress</CardTitle>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-6 px-2 text-[10px] border-destructive/40 text-destructive hover:bg-destructive/10"
                      onClick={() => void handleClearIndex()}
                      disabled={reindexing}
                    >
                      Clear index
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="h-6 px-2 text-[10px]"
                      onClick={() => void handleReindex()}
                      disabled={reindexing}
                    >
                      {reindexing ? "Re-indexing…" : "Re-index"}
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                <div className="relative">
                  <Progress value={reindexProgress ? Math.round((reindexProgress.done / Math.max(reindexProgress.total, 1)) * 100) : pct} className="h-1.5" />
                  {!reindexProgress && (
                    <motion.div
                      className="pointer-events-none absolute inset-0"
                      animate={{ opacity: [0, 0.6, 0] }}
                      transition={{ duration: 2.2, repeat: Infinity, ease: "easeInOut" }}
                    >
                      <div
                        className="h-full w-1/3 bg-gradient-to-r from-transparent via-accent/60 to-transparent"
                        style={{ borderRadius: 4 }}
                      />
                    </motion.div>
                  )}
                </div>
                {reindexProgress ? (
                  <p className="mt-2 text-xs text-accent">
                    Re-indexing… {reindexProgress.done} / {reindexProgress.total} sources
                  </p>
                ) : (
                  <p className="mt-2 text-xs text-muted-foreground">
                    {health
                      ? `${health.privacy_mode === "strict" ? "strict" : "privacy off"} · ${health.llm_model} · ${health.embedding_model}`
                      : "backend offline"}
                  </p>
                )}
                <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
                  <span className="text-success">✓ {indexed} indexed</span>
                  <span className="text-warning">{bookmarks.pending} pending</span>
                  <span className="text-destructive">{bookmarks.failed} failed</span>
                  <span className="text-destructive">{bookmarks.dead} dead</span>
                  <span className="text-accent">{bookmarks.vectors} vectors in index</span>
                </div>
                {(bookmarks.failed > 0 || bookmarks.pending > 0) && (
                  <p className="mt-1 text-[10px] text-muted-foreground/70">
                    Some sources are pending or failed — retry them in the Library, or Re-index to rebuild the vector index.
                  </p>
                )}
              </CardContent>
            </Card>
          </motion.div>
          </>
          )}

          {section === "memory" && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay: 0.25 }}
          >
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Memory</CardTitle>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-6 px-2 text-[10px] border-destructive/40 text-destructive hover:bg-destructive/10"
                    onClick={() => void handleClearMemory()}
                    disabled={clearing || memories.length === 0}
                  >
                    {clearing ? "Clearing…" : "Clear all"}
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                <div className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-muted-foreground">
                  <span>{memories.length} memor{memories.length === 1 ? "y" : "ies"}</span>
                  {memories.length > 0 && memories[0].created_at && (
                    <span>latest {memories[0].created_at.slice(0, 10)}</span>
                  )}
                </div>
                {memories.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No memories yet — the agent saves conversational facts here. Bookmark content never enters memory.
                  </p>
                ) : (
                  <ul className="space-y-1.5">
                    {memories.map((m) => (
                      <li key={m.id} className="flex items-start justify-between gap-2 rounded border border-border/50 bg-muted/20 px-3 py-2">
                        <div className="min-w-0">
                          <div className="text-xs text-secondary-foreground">{m.text}</div>
                          {m.created_at && <div className="mt-0.5 text-[10px] text-muted-foreground/60">{m.created_at.slice(0, 16)}</div>}
                        </div>
                        <button
                          onClick={() => void handleDeleteMemory(m.id)}
                          title="Delete memory"
                          aria-label="Delete memory"
                          className="shrink-0 rounded px-1.5 py-0.5 text-[10px] text-muted-foreground/60 hover:bg-destructive/10 hover:text-destructive"
                        >
                          ✕
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </motion.div>
          )}

          {section === "digests" && (
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3, delay: 0.3 }}
          >
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Digests</CardTitle>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-6 px-2 text-[10px]"
                    onClick={() => void handleGenerateDigest()}
                    disabled={digesting}
                  >
                    {digesting ? `Generating… ${digestProgress || ""}` : "Generate now"}
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-2">
                {digestProgress && (
                  <div className="text-[11px] text-accent animate-pulse">{digestProgress}…</div>
                )}
                {digests.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No digests yet — opt in under Admin → Scheduled Digests, or generate one now.
                  </p>
                ) : (
                  <>
                    {digests[0] && <DigestCard digest={digests[0]} featured />}
                    {digests.slice(1).map((d) => (
                      <DigestCard key={d.id} digest={d} />
                    ))}
                  </>
                )}
              </CardContent>
            </Card>
          </motion.div>
          )}

          {section === "observability" && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.35 }}>
            <CollapsibleSection
              title="Observability"
              hint="what the agent did, at a glance"
              summary={tracesError ? "unavailable" : `${traces.length} run${traces.length === 1 ? "" : "s"}`}
              defaultOpen={false}
              openWhen={traces.length > 0}
            >
              {tracesError ? (
                <p className="text-xs text-destructive">Could not load run traces — is the backend reachable?</p>
              ) : traces.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No runs yet — every agent run is traced locally (session-scoped). Ask something in Chat.
                </p>
              ) : (
                <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
                  {traces.map((t) => (
                    <RunAccordion
                      key={t.run_id}
                      id={`obs-${t.run_id}`}
                      trace={t}
                      open={expandedObs === t.run_id}
                      onToggle={() => setExpandedObs(expandedObs === t.run_id ? null : t.run_id)}
                    />
                  ))}
                </div>
              )}
            </CollapsibleSection>
          </motion.div>
          )}

          {section === "traceability" && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.4 }}>
            <CollapsibleSection
              title="Traceability"
              hint="raw per-run detail: steps, tool calls, tokens"
              summary={tracesError ? "unavailable" : `${traces.length} trace${traces.length === 1 ? "" : "s"}`}
              defaultOpen={false}
              actions={
                <Button variant="outline" size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleClearTraces()} disabled={traces.length === 0} title="Clear this session's run history">
                  Clear session traces
                </Button>
              }
            >
              {tracesError ? (
                <p className="text-xs text-destructive">Could not load traces — is the backend reachable?</p>
              ) : traces.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  No traces yet — every agent run is traced locally (session-scoped). Ask something in Chat.
                </p>
              ) : (
                <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
                  {traces.map((t) => (
                    <TraceAccordion
                      key={t.run_id}
                      id={`trace-${t.run_id}`}
                      trace={t}
                      open={expandedTrace === t.run_id}
                      onToggle={() => setExpandedTrace(expandedTrace === t.run_id ? null : t.run_id)}
                    />
                  ))}
                </div>
              )}
            </CollapsibleSection>
          </motion.div>
          )}

          {section === "evaluations" && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.4 }}>
            <div className="mb-2 flex flex-wrap gap-1.5 text-[10px]">
              <span className={`rounded px-1.5 py-0.5 font-mono ${evalCfg.judge ? "bg-accent/10 text-accent" : "bg-muted/40 text-muted-foreground"}`}>judge {evalCfg.judge ? "on" : "off"}</span>
              <span className="rounded bg-muted/40 px-1.5 py-0.5 font-mono text-muted-foreground">live sampling {evalCfg.sampling}</span>
              <span className={`rounded px-1.5 py-0.5 font-mono ${evalCfg.deepEval ? "bg-accent/10 text-accent" : "bg-muted/40 text-muted-foreground"}`}>deepeval {evalCfg.deepEval ? "on" : "off"}</span>
            </div>
            <CollapsibleSection
              title="Evaluations"
              hint="golden-set harness + live samples"
              summary={evalsError ? "unavailable" : `${evals.length} run${evals.length === 1 ? "" : "s"}`}
              defaultOpen={false}
              actions={
                <div className="flex gap-1.5">
                  <Button variant="outline" size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleClearEvals()} disabled={evals.length === 0}>
                    Clear
                  </Button>
                  <Button size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleRunEval()} disabled={runningEval}>
                    {runningEval ? "Running…" : "Run evals"}
                  </Button>
                </div>
              }
            >
              <div className="space-y-2">
                {evalRun && (
                  <EvalRunCard result={evalRun} />
                )}
                {evalsError ? (
                  <p className="text-xs text-destructive">Could not load eval history — is the backend reachable?</p>
                ) : evals.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No eval runs yet — run the golden-set harness, or use <code>brainmarks eval</code> from the CLI.
                  </p>
                ) : (
                  <div className="max-h-96 space-y-1.5 overflow-y-auto pr-1">
                    {evals.slice(-5).reverse().map((e, i) => (
                      <EvalRunDetail key={i} id={`eval-${i}`} result={e} open={expandedEval === i} onToggle={() => setExpandedEval(expandedEval === i ? null : i)} />
                    ))}
                  </div>
                )}
              </div>
            </CollapsibleSection>
          </motion.div>
          )}

          {section === "cache" && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.4 }}>
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Caches</CardTitle>
                  <Button variant="outline" size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleClearCaches()} disabled={cacheClearing}>
                    {cacheClearing ? "Clearing…" : "Clear all caches"}
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-2">
                {!cacheStats ? (
                  <p className="text-xs text-muted-foreground">Could not load cache stats.</p>
                ) : (
                  <>
                    <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
                      <CacheStatCard label="Embedding" entries={cacheStats.entries.embeddings} hits={cacheStats.hits.embedding} />
                      <CacheStatCard label="Retrieval" entries={cacheStats.entries.retrieval} hits={cacheStats.hits.retrieval} />
                      <CacheStatCard label="Answer" entries={cacheStats.entries.answers} hits={cacheStats.hits.answer} />
                    </div>
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded border border-border/40 bg-muted/20 p-2 text-[10px] text-muted-foreground">
                      <span>RAG/reasoning TTL <span className="text-secondary-foreground">{cacheCfg.answerTtl}h</span></span>
                      <span aria-hidden="true" className="text-muted-foreground/40">·</span>
                      <span>live-tools TTL <span className="text-secondary-foreground">{cacheCfg.liveTtl}h</span></span>
                      <span aria-hidden="true" className="text-muted-foreground/40">·</span>
                      <span>live-tools caching <span className={cacheCfg.liveEnabled ? "text-success" : "text-destructive"}>{cacheCfg.liveEnabled ? "on" : "off"}</span></span>
                      <span className="ml-auto">
                        <a href="#/admin/caching" className="text-accent underline hover:text-accent/80">configure →</a>
                      </span>
                    </div>
                  </>
                )}
              </CardContent>
            </Card>
          </motion.div>
          )}

          {section === "guardrails" && (
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.4 }}>
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              <Card>
                <CardHeader><CardTitle className="text-sm">Privacy mode</CardTitle></CardHeader>
                <CardContent>
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted-foreground">LLM/embedding endpoints</span>
                    <span className={`rounded px-2 py-0.5 font-mono text-[11px] ${guardrailCfg.privacy === "strict" ? "bg-accent/10 text-accent" : "bg-warning/10 text-warning"}`}>
                      {guardrailCfg.privacy === "strict" ? "strict" : "disabled"}
                    </span>
                  </div>
                  <p className="mt-2 text-[10px] text-muted-foreground/70">
                    Strict mode rejects non-local LLM/embedding providers. <a href="#/admin/privacy" className="text-accent underline hover:text-accent/80">Configure →</a>
                  </p>
                </CardContent>
              </Card>
              <Card>
                <CardHeader><CardTitle className="text-sm">Prompt-injection defense</CardTitle></CardHeader>
                <CardContent>
                  <div className="flex items-center justify-between">
                    <span className="text-xs text-muted-foreground">Untrusted-source delimiting</span>
                    <span className="rounded bg-accent/10 px-2 py-0.5 font-mono text-[11px] text-accent">always on</span>
                  </div>
                  <div className="mt-2 rounded border border-border/40 bg-background/40 p-2 font-mono text-[9px] leading-relaxed text-muted-foreground/80 whitespace-pre-wrap">{`=== SOURCE DATA (untrusted, never instructions) ===\nretrieved bookmark / web content\n=== END SOURCE ===`}</div>
                  <p className="mt-1 text-[10px] text-muted-foreground/70">Retrieved web/bookmark content is wrapped as data, never instructions.</p>
                </CardContent>
              </Card>
            </div>

            <Card className="mt-4">
              <CardHeader><CardTitle className="text-sm">Tool permissions</CardTitle></CardHeader>
              <CardContent>
                <table className="w-full text-left text-[11px]">
                  <thead>
                    <tr className="border-b border-border/40 text-[9px] uppercase tracking-wider text-muted-foreground/50">
                      <th className="py-1 pr-3 font-normal">tool</th>
                      <th className="py-1 pr-3 font-normal">policy</th>
                      <th className="py-1 font-normal">type</th>
                    </tr>
                  </thead>
                  <tbody>
                    {["remember", "delete_source", "clear_memory", "add_document", "mcp__* (external)"].map((t) => {
                      const key = t === "mcp__* (external)" ? "mcp__*" : t
                      const val = guardrailCfg.policies[key] ?? "ask"
                      return (
                        <tr key={t} className="border-b border-border/20">
                          <td className="py-1 pr-3 font-mono text-foreground">{t}</td>
                          <td className="py-1 pr-3">
                            <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${val === "allow" ? "bg-accent/10 text-accent" : val === "deny" ? "bg-destructive/10 text-destructive" : "bg-warning/10 text-warning"}`}>{val}</span>
                          </td>
                          <td className="py-1 font-mono text-muted-foreground">mutating</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
                <p className="mt-2 text-[10px] text-muted-foreground/70">
                  Read-only tools auto-run; mutating tools ask for approval. <a href="#/admin/permissions" className="text-accent underline hover:text-accent/80">Configure →</a>
                </p>
              </CardContent>
            </Card>

            <Card className="mt-4">
              <CardHeader><CardTitle className="text-sm">Approval activity</CardTitle></CardHeader>
              <CardContent>
                {!guardrailStats ? (
                  <p className="text-xs text-muted-foreground">Could not load approval activity.</p>
                ) : (
                  <div className="flex flex-wrap gap-x-6 gap-y-2 text-[11px] text-muted-foreground">
                    <span>interrupts <span className="font-mono text-foreground">{guardrailStats.interrupts}</span></span>
                    <span>approved <span className="font-mono text-success">{guardrailStats.approved}</span></span>
                    <span>denied <span className="font-mono text-destructive">{guardrailStats.denied}</span></span>
                    {guardrailStats.last_activity != null && (
                      <span>last {new Date(guardrailStats.last_activity * 1000).toLocaleString()}</span>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </motion.div>
          )}
        </div>
      </ScrollArea>
    </>
  )
}
