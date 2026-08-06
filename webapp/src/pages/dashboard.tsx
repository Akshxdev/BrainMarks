import { useEffect, useState } from "react"
import { animate, motion } from "motion/react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Topbar } from "@/components/layout"
import { getHealth, listBookmarks, getMemories, clearMemories, listDigests, generateDigest, getDigest, getDigestStatus, listTraces, clearTraces, runEvals, listEvals, clearEvals, type Health, type MemoryItem, type RunTraceData, type EvalResult } from "@/lib/api"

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

// Per-test detail: what was asked, whether the source was found + cited, and a
// snippet of the answer. Shared by the latest run and the history entries.
function EvalRunDetail({ result }: { result: EvalResult }) {
  const cases = result.cases ?? []
  if (cases.length === 0) {
    return (
      <div className="mt-1.5 border-t border-border/40 pt-1.5 text-[10px] text-muted-foreground">
        No per-test details recorded for this run.
      </div>
    )
  }
  return (
    <div className="mt-1.5 space-y-1 border-t border-border/40 pt-1.5">
      {cases.map((c, i) => (
        <div key={i} className="text-[11px]">
          <div className="flex items-start gap-1.5">
            <span className={c.passed ? "text-success" : "text-destructive"}>{c.passed ? "✓" : "✗"}</span>
            <span className="text-secondary-foreground">{c.question}</span>
          </div>
          <div className="ml-4 flex flex-wrap gap-x-3 gap-y-0.5 text-[10px] text-muted-foreground">
            <span className={c.retrieval_ok ? "text-success" : "text-destructive"}>
              {c.retrieval_ok ? "source found" : "source NOT found"}
            </span>
            <span className={c.citation_ok ? "text-success" : "text-destructive"}>
              {c.citation_ok ? "cited" : "no citation"}
            </span>
            {c.found && c.found.length > 0 && (
              <span className="truncate text-muted-foreground/70">found: {c.found.slice(0, 2).join(", ")}</span>
            )}
          </div>
          {c.answer_preview && (
            <div className="ml-4 mt-0.5 max-h-20 overflow-y-auto rounded bg-background/50 p-1.5 font-mono text-[9px] leading-snug text-muted-foreground/80 whitespace-pre-wrap">
              {c.answer_preview}
            </div>
          )}
        </div>
      ))}
    </div>
  )
}

function EvalRunCard({ result }: { result: EvalResult }) {
  return (
    <div className="rounded border border-accent/30 bg-accent/5 p-2">
      <div className="flex items-center gap-2 text-[11px]">
        <span className="font-semibold text-accent">{result.passed}/{result.total} checks passed</span>
        <span className="text-muted-foreground">· {Math.round(result.pass_rate * 100)}%</span>
        {result.judge_enabled && result.judge_avg != null && (
          <span className="text-muted-foreground">· judge {result.judge_avg.toFixed(2)}</span>
        )}
        <span className="text-muted-foreground">· {(result.latency_ms / 1000).toFixed(1)}s</span>
      </div>
      <EvalRunDetail result={result} />
    </div>
  )
}

export function DashboardView() {
  const [health, setHealth] = useState<Health | null>(null)
  const [bookmarks, setBookmarks] = useState<{ total: number; active: number; dead: number }>({
    total: 0,
    active: 0,
    dead: 0,
  })
  const [memories, setMemories] = useState<MemoryItem[]>([])
  const [clearing, setClearing] = useState(false)
  const [digests, setDigests] = useState<{ id: string; title: string }[]>([])
  const [digestBody, setDigestBody] = useState<string>("")
  const [digesting, setDigesting] = useState(false)
  const [digestProgress, setDigestProgress] = useState<string>("")
  const [traces, setTraces] = useState<RunTraceData[]>([])
  const [expandedTrace, setExpandedTrace] = useState<string | null>(null)
  const [expandedEval, setExpandedEval] = useState<number | null>(null)
  const [evals, setEvals] = useState<EvalResult[]>([])
  const [evalRun, setEvalRun] = useState<EvalResult | null>(null)
  const [runningEval, setRunningEval] = useState(false)

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth(null))
    listBookmarks(1000)
      .then((rows) =>
        setBookmarks({
          total: rows.length,
          active: rows.filter((r) => r.status === "active").length,
          dead: rows.filter((r) => r.status === "dead").length,
        }),
      )
      .catch(() => setBookmarks({ total: 0, active: 0, dead: 0 }))
    getMemories().then(setMemories).catch(() => setMemories([]))
    listDigests().then(setDigests).catch(() => setDigests([]))
    void loadTraces()
    void loadEvals()
  }, [])

  async function loadTraces() {
    try {
      setTraces(await listTraces())
    } catch {
      setTraces([])
    }
  }

  async function loadEvals() {
    try {
      setEvals(await listEvals())
    } catch {
      setEvals([])
    }
  }

  async function handleClearTraces() {
    try {
      await clearTraces()
      setTraces([])
    } catch {
      /* ignore */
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
          const d = await getDigest(st.generated_id)
          setDigestBody(d.body)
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

  async function handleViewDigest(id: string) {
    try {
      const d = await getDigest(id)
      setDigestBody(d.body)
    } catch {
      setDigestBody("")
    }
  }

  async function handleClearMemory() {
    setClearing(true)
    try {
      await clearMemories()
      setMemories([])
    } finally {
      setClearing(false)
    }
  }

  const indexed = bookmarks.active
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
                <CardTitle className="text-sm">Indexing progress</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="relative">
                  <Progress value={pct} className="h-1.5" />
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
                </div>
                <p className="mt-2 text-xs text-muted-foreground">
                  {health
                    ? `${health.privacy_mode === "strict" ? "strict" : "privacy off"} · ${health.llm_model} · ${health.embedding_model}`
                    : "backend offline"}
                </p>
              </CardContent>
            </Card>
          </motion.div>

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
                {memories.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No memories yet — the agent saves conversational facts here. Bookmark content never enters memory.
                  </p>
                ) : (
                  <ul className="space-y-1.5">
                    {memories.map((m) => (
                      <li key={m.id} className="text-xs text-secondary-foreground">
                        <span className="mr-2 text-[10px] text-muted-foreground/50">
                          {m.created_at ? m.created_at.slice(0, 16) : ""}
                        </span>
                        {m.text}
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </motion.div>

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
                {digests.length === 0 && !digestBody ? (
                  <p className="text-xs text-muted-foreground">
                    No digests yet — opt in under Admin → Scheduled Digests, or generate one now.
                  </p>
                ) : (
                  <div className="flex flex-wrap gap-1">
                    {digests.map((d) => (
                      <button
                        key={d.id}
                        onClick={() => void handleViewDigest(d.id)}
                        className="rounded bg-muted/40 px-1.5 py-0.5 text-[11px] text-muted-foreground hover:text-accent"
                      >
                        {d.title}
                      </button>
                    ))}
                  </div>
                )}
                {digestBody && (
                  <div className="max-h-64 overflow-y-auto rounded border border-accent/30 bg-accent/5 p-3 font-mono text-[11px] text-secondary-foreground whitespace-pre-wrap">
                    {digestBody}
                  </div>
                )}
              </CardContent>
            </Card>
          </motion.div>

          {/* Observability (P2-J4) — human-readable run overview */}
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.35 }}>
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Observability</CardTitle>
                  <span className="text-[10px] text-muted-foreground">what the agent did, at a glance</span>
                </div>
              </CardHeader>
              <CardContent>
                {traces.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No runs yet — every agent run is traced locally (session-scoped). Ask something in Chat.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {traces.map((t) => {
                      const ok = t.outcome === "ok"
                      return (
                        <li key={t.thread_id} className="rounded border border-border/50 bg-muted/20 px-3 py-2">
                          <div className="flex items-start justify-between gap-3">
                            <div className="min-w-0 flex-1">
                              <div className="text-[13px] font-medium text-foreground">{t.query}</div>
                              <div className="mt-0.5 text-[11px] leading-relaxed text-secondary-foreground/90">{t.summary}</div>
                            </div>
                            <div className="flex shrink-0 flex-col items-end gap-0.5 text-[10px] text-muted-foreground">
                              <span className={ok ? "text-success" : "text-destructive"}>{ok ? "✓ completed" : "✗ failed"}</span>
                              <span>{(t.latency_ms / 1000).toFixed(1)}s</span>
                              <span title="Estimated API cost">{t.cost_usd > 0 ? `$${t.cost_usd.toFixed(4)} API cost` : "free"}</span>
                            </div>
                          </div>
                          {t.error && <div className="mt-1 text-[10px] text-destructive">{t.error}</div>}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>
          </motion.div>

          {/* Traceability (P2-J4) — raw per-run trace detail */}
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.4 }}>
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Traceability</CardTitle>
                  <Button variant="outline" size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleClearTraces()} disabled={traces.length === 0} title="Clear this session's run history">
                    Clear session traces
                  </Button>
                </div>
              </CardHeader>
              <CardContent>
                {traces.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No traces yet — every agent run is traced locally (session-scoped). Ask something in Chat.
                  </p>
                ) : (
                  <ul className="space-y-2">
                    {traces.map((t) => {
                      const open = expandedTrace === t.thread_id
                      return (
                        <li key={t.thread_id} className="rounded border border-border/50 bg-muted/20 px-3 py-2">
                          <button
                            onClick={() => setExpandedTrace(open ? null : t.thread_id)}
                            className="flex w-full items-center justify-between gap-2 text-left"
                          >
                            <span className="truncate text-[12px] text-foreground">{t.query}</span>
                            <span className="shrink-0 text-[10px] text-muted-foreground">{t.thread_id.slice(0, 8)}</span>
                          </button>
                          {open && (
                            <div className="mt-2 space-y-2 border-t border-border/40 pt-2 font-mono text-[10px] text-muted-foreground">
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
                            </div>
                          )}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>
          </motion.div>

          {/* Evaluations (P2-J4) */}
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, delay: 0.4 }}>
            <Card className="mt-4">
              <CardHeader>
                <div className="flex items-center justify-between">
                  <CardTitle className="text-sm">Evaluations</CardTitle>
                  <div className="flex gap-1.5">
                    <Button variant="outline" size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleClearEvals()} disabled={evals.length === 0}>
                      Clear
                    </Button>
                    <Button size="sm" className="h-6 px-2 text-[10px]" onClick={() => void handleRunEval()} disabled={runningEval}>
                      {runningEval ? "Running…" : "Run evals"}
                    </Button>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-2">
                {evalRun && (
                  <EvalRunCard result={evalRun} />
                )}
                {evals.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    No eval runs yet — run the golden-set harness, or use <code>brainmarks eval</code> from the CLI.
                  </p>
                ) : (
                  <ul className="space-y-1.5">
                    {evals.slice(-5).reverse().map((e, i) => {
                      const open = expandedEval === i
                      return (
                        <li key={i} className="rounded border border-border/50 bg-muted/20 px-2 py-1.5">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-[11px] text-muted-foreground">
                              {e.passed}/{e.total} checks passed · {Math.round(e.pass_rate * 100)}%
                              {e.judge_avg != null && <span> · judge {e.judge_avg.toFixed(2)}</span>}
                              {e.timestamp && <span> · {new Date(e.timestamp * 1000).toLocaleString()}</span>}
                            </span>
                            <button
                              onClick={() => setExpandedEval(open ? null : i)}
                              className="rounded px-1.5 py-0.5 text-[10px] text-muted-foreground hover:bg-accent/10 hover:text-accent"
                            >
                              {open ? "▾ hide details" : "▸ show details"}
                            </button>
                          </div>
                          {open && <EvalRunDetail result={e} />}
                        </li>
                      )
                    })}
                  </ul>
                )}
              </CardContent>
            </Card>
          </motion.div>
        </div>
      </ScrollArea>
    </>
  )
}
