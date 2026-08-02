import { useEffect, useState } from "react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Progress } from "@/components/ui/progress"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Topbar } from "@/components/layout"
import { getHealth, listBookmarks, type Health } from "@/lib/api"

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
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Card>
              <CardContent className="pt-5">
                <div className="text-3xl font-medium tracking-tight">{bookmarks.total}</div>
                <div className="text-xs text-muted-foreground">Bookmarks</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-5">
                <div className="text-3xl font-medium tracking-tight">{indexed}</div>
                <div className="text-xs text-muted-foreground">Indexed</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-5">
                <div className="text-3xl font-medium tracking-tight">{bookmarks.dead}</div>
                <div className="text-xs text-muted-foreground">Dead links</div>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-5">
                <div className="text-3xl font-medium tracking-tight">
                  {health?.version ?? "—"}
                </div>
                <div className="text-xs text-muted-foreground">Backend version</div>
              </CardContent>
            </Card>
          </div>
          <Card className="mt-4">
            <CardHeader>
              <CardTitle className="text-sm">Indexing progress</CardTitle>
            </CardHeader>
            <CardContent>
              <Progress value={pct} className="h-1.5" />
              <p className="mt-2 text-xs text-muted-foreground">
                {health
                  ? `${health.privacy_mode === "strict" ? "Strict privacy" : "Privacy off"} · ${health.llm_model} · ${health.embedding_model}`
                  : "Backend offline"}
              </p>
            </CardContent>
          </Card>
        </div>
      </ScrollArea>
    </>
  )
}
