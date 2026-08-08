import { useEffect, useState } from "react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { getHealth, type Health } from "@/lib/api"

export type View = "chat" | "library" | "dashboard" | "admin" | "graph"

export type AdminSection =
  | "models"
  | "categories"
  | "memory"
  | "privacy"
  | "remote"
  | "mcp"
  | "evaluations"
  | "caching"
  | "maintenance"
  | "permissions"
  | "observability"
  | "danger"

export type DashboardSection =
  | "overview"
  | "memory"
  | "digests"
  | "observability"
  | "traceability"
  | "evaluations"
  | "cache"
  | "guardrails"

const NAV: { view: View; label: string }[] = [
  { view: "chat", label: "Chat" },
  { view: "library", label: "Library" },
  { view: "graph", label: "Graph" },
  { view: "dashboard", label: "Dashboard" },
  { view: "admin", label: "Admin" },
]

export const ADMIN_SECTIONS: { id: AdminSection; label: string }[] = [
  { id: "models", label: "Models" },
  { id: "categories", label: "Categories" },
  { id: "memory", label: "Memory" },
  { id: "privacy", label: "Privacy" },
  { id: "remote", label: "Remote" },
  { id: "mcp", label: "MCP" },
  { id: "evaluations", label: "Evaluations" },
  { id: "caching", label: "Caching" },
  { id: "maintenance", label: "Maintenance" },
  { id: "permissions", label: "Permissions" },
  { id: "observability", label: "Observability" },
  { id: "danger", label: "Danger" },
]

export const DASHBOARD_SECTIONS: { id: DashboardSection; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "memory", label: "Memory" },
  { id: "digests", label: "Digests" },
  { id: "observability", label: "Observability" },
  { id: "traceability", label: "Traceability" },
  { id: "evaluations", label: "Evaluations" },
  { id: "cache", label: "Cache" },
  { id: "guardrails", label: "Guardrails" },
]

function BrandMark({ onClick, label = "brainmarks" }: { onClick?: () => void; label?: string }) {
  const mark = (
    <img
      src="/favicon.svg"
      alt=""
      className="h-[22px] w-[22px] rounded-sm"
      style={{ filter: "drop-shadow(0 0 6px rgba(0,217,146,0.45))" }}
    />
  )
  if (!onClick) return <>{mark}</>
  return (
    <button
      type="button"
      onClick={onClick}
      role="link"
      aria-label={`${label} — go to chat`}
      title="Home"
      className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-0.5 transition-colors hover:bg-muted/50"
    >
      {mark}
      <span className="text-[13px] font-medium">{label}</span>
    </button>
  )
}

function BackendStatus({ view }: { view: View }) {
  const [health, setHealth] = useState<Health | null>(null)
  useEffect(() => {
    let alive = true
    getHealth()
      .then((h) => alive && setHealth(h))
      .catch(() => alive && setHealth(null))
    return () => {
      alive = false
    }
    // Refetch whenever the view changes (#316) so a model change made in Admin
    // shows up in the header without a full page refresh.
  }, [view])
  if (!health)
    return (
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <span className="h-2 w-2 rounded-full bg-destructive" /> offline
      </div>
    )
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground min-w-0" title={health.llm_model}>
      <span className="h-2 w-2 shrink-0 rounded-full bg-success shadow-[0_0_8px_rgba(48,209,88,0.6)]" />
      <span className="truncate max-w-[140px]">{health.llm_model}</span>
    </div>
  )
}

export function Shell({
  view,
  onNavigate,
  adminSection,
  onAdminSection,
  dashboardSection,
  onDashboardSection,
  children,
}: {
  view: View
  onNavigate: (v: View) => void
  adminSection?: AdminSection
  onAdminSection?: (s: AdminSection) => void
  dashboardSection?: DashboardSection
  onDashboardSection?: (s: DashboardSection) => void
  children: React.ReactNode
}) {
  const [navOpen, setNavOpen] = useState(false)
  const [modelsReady, setModelsReady] = useState(true)

  // Poll /health until the embedding model has finished loading (#311) — the
  // webapp boots before weights load, so show an init banner while we wait.
  useEffect(() => {
    let alive = true
    let timer: ReturnType<typeof setTimeout> | undefined
    async function poll() {
      try {
        const h = await getHealth()
        if (!alive) return
        if (h.embedding_ready !== false) {
          setModelsReady(true)
          return
        }
        setModelsReady(false)
        timer = setTimeout(poll, 1000)
      } catch {
        if (!alive) return
        timer = setTimeout(poll, 1500)
      }
    }
    void poll()
    return () => {
      alive = false
      if (timer) clearTimeout(timer)
    }
  }, [])

  function navigate(v: View) {
    onNavigate(v)
    setNavOpen(false)
  }

  function navigateAdmin(s: AdminSection) {
    onNavigate("admin")
    onAdminSection?.(s)
    setNavOpen(false)
  }

  function navigateDashboard(s: DashboardSection) {
    onNavigate("dashboard")
    onDashboardSection?.(s)
    setNavOpen(false)
  }

  return (
    <div className="flex h-screen overflow-x-hidden bg-background text-foreground">
      {/* Mobile backdrop */}
      {navOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/50 md:hidden"
          onClick={() => setNavOpen(false)}
          aria-hidden="true"
        />
      )}

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-50 flex w-52 shrink-0 flex-col border-r border-border bg-card p-3 transition-transform duration-200 md:static md:translate-x-0",
          navOpen ? "translate-x-0" : "-translate-x-full",
        )}
      >
        <div className="flex items-center px-1 pb-3">
          <BrandMark onClick={() => navigate("chat")} />
        </div>
        <nav className="flex flex-col gap-0.5">
          {NAV.map((item) => (
            <div key={item.view}>
              <button
                onClick={() => navigate(item.view)}
                className={`flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left text-[13px] transition-colors ${
                  view === item.view
                    ? "bg-accent/10 text-accent"
                    : "text-muted-foreground hover:bg-muted/50 hover:text-foreground"
                }`}
              >
                <span className="text-muted-foreground/50">{view === item.view ? "▸" : " "}</span>
                {item.label.toLowerCase()}
              </button>
              {item.view === "admin" && view === "admin" && (
                <div className="ml-3 mt-0.5 flex flex-col gap-0.5 border-l border-border/50 pl-2">
                  {ADMIN_SECTIONS.map((sec) => (
                    <button
                      key={sec.id}
                      onClick={() => navigateAdmin(sec.id)}
                      aria-current={adminSection === sec.id ? "page" : undefined}
                      className={`rounded-sm px-2 py-1 text-left text-[12px] transition-colors ${
                        adminSection === sec.id
                          ? "bg-accent/10 text-accent"
                          : "text-muted-foreground hover:bg-muted/50 hover:text-foreground"
                      }`}
                    >
                      {sec.label.toLowerCase()}
                    </button>
                  ))}
                </div>
              )}
              {item.view === "dashboard" && view === "dashboard" && (
                <div className="ml-3 mt-0.5 flex flex-col gap-0.5 border-l border-border/50 pl-2">
                  {DASHBOARD_SECTIONS.map((sec) => (
                    <button
                      key={sec.id}
                      onClick={() => navigateDashboard(sec.id)}
                      aria-current={dashboardSection === sec.id ? "page" : undefined}
                      className={`rounded-sm px-2 py-1 text-left text-[12px] transition-colors ${
                        dashboardSection === sec.id
                          ? "bg-accent/10 text-accent"
                          : "text-muted-foreground hover:bg-muted/50 hover:text-foreground"
                      }`}
                    >
                      {sec.label.toLowerCase()}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}
        </nav>
        <div className="flex-1" />
        <div className="border-t border-border/60 px-2 pt-2">
          <BackendStatus view={view} />
        </div>
      </aside>

      <main className="flex min-w-0 flex-1 flex-col">
        {/* Embedding model initializing banner (#311) — webapp boots before weights load */}
        {!modelsReady && (
          <div className="flex items-center gap-2 border-b border-accent/40 bg-accent/10 px-4 py-1.5 text-[11px] text-accent">
            <span className="h-2 w-2 animate-pulse rounded-full bg-accent" />
            <span>Initializing models…</span>
            <span className="text-accent-foreground/70">the embedding model is loading in the background — search & chat will work shortly.</span>
          </div>
        )}
        {/* Mobile nav bar */}
        <div className="flex h-11 shrink-0 items-center gap-1 border-b border-border/50 bg-card px-3 md:hidden">
          <button
            type="button"
            aria-label="Open navigation"
            aria-expanded={navOpen}
            onClick={() => setNavOpen(true)}
            className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            ☰
          </button>
          <BrandMark onClick={() => navigate("chat")} label="brainmarks" />
        </div>
        {children}
      </main>
    </div>
  )
}

export function Topbar({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <header className="flex h-13 shrink-0 items-center gap-3 border-b border-border/50 bg-card px-5">
      <h1 className="text-sm font-medium">{title}</h1>
      <div className="flex-1" />
      {children}
    </header>
  )
}

export function StatusPill({ status }: { status: string }) {
  const map: Record<string, string> = {
    active: "bg-success/10 text-success",
    dead: "bg-destructive/10 text-destructive",
    failed: "bg-warning/10 text-warning",
    pending: "bg-muted text-muted-foreground",
    scanned: "bg-warning/10 text-warning",
  }
  const label = status === "scanned" ? "scanned — no text layer" : status
  return (
    <Badge variant="outline" className={`border-transparent ${map[status] ?? "bg-muted text-muted-foreground"}`}>
      {label}
    </Badge>
  )
}

export { Button }
