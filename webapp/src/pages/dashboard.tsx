import { useEffect, useState } from "react"
import { animate, motion } from "motion/react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Topbar } from "@/components/layout"
import { getHealth, listBookmarks, type Health } from "@/lib/api"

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

export function DashboardView() {
  const [health, setHealth] = useState<Health | null>(null)
  const [bookmarks, setBookmarks] = useState<{ total: number; active: number; dead: number }>({
    total: 0,
    active: 0,
    dead: 0,
  })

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
  }, [])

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
        </div>
      </ScrollArea>
    </>
  )
}
