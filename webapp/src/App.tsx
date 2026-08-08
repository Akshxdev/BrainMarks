import { useEffect, useState } from "react"
import { Shell, ADMIN_SECTIONS, DASHBOARD_SECTIONS, type View, type AdminSection, type DashboardSection } from "@/components/layout"
import { AdminView } from "@/pages/admin"
import { ChatView } from "@/pages/chat"
import { DashboardView } from "@/pages/dashboard"
import { LibraryView, type LibraryFilter } from "@/pages/library"
import { GraphView } from "@/pages/graph"
import { API_BASE, getApiToken, setApiToken } from "@/lib/api"
import { isRemoteHost } from "@/lib/remote"

function ConnectOverlay({ onClose }: { onClose: () => void }) {
  const [token, setToken] = useState("")
  const [err, setErr] = useState("")
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <div className="w-full max-w-sm rounded-lg border border-accent/40 bg-card p-5 shadow-2xl">
        <div className="mb-1 text-sm font-semibold text-accent">Remote access</div>
        <p className="mb-3 text-xs text-muted-foreground">
          This is a remote BrainMarks backend. Enter the access token (Admin → Remote Access) to read, search and chat.
        </p>
        <div className="mb-2 text-[11px] text-muted-foreground/60 truncate">{API_BASE}</div>
        <input
          type="password"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          placeholder="Access token"
          className="w-full rounded border border-input bg-background px-3 py-2 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
          autoFocus
        />
        {err && <div className="mt-1 text-[11px] text-destructive">{err}</div>}
        <div className="mt-3 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
          >
            Later
          </button>
          <button
            onClick={() => {
              if (!token.trim()) {
                setErr("Token is required.")
                return
              }
              setApiToken(token.trim())
              window.location.reload()
            }}
            className="rounded bg-accent px-3 py-1.5 text-xs font-medium text-background"
          >
            Connect
          </button>
        </div>
      </div>
    </div>
  )
}

function parseHash(hash: string): { view: View; adminSection: AdminSection; dashboardSection: DashboardSection } {
  const parts = hash.replace(/^#\/?/, "").split("/")
  const [viewPart, sectionPart] = parts
  const view = viewPart === "library" || viewPart === "graph" || viewPart === "dashboard" || viewPart === "admin" ? viewPart : "chat"
  const adminSection =
    view === "admin" && ADMIN_SECTIONS.some((s) => s.id === sectionPart)
      ? (sectionPart as AdminSection)
      : "models"
  const dashboardSection =
    view === "dashboard" && DASHBOARD_SECTIONS.some((s) => s.id === sectionPart)
      ? (sectionPart as DashboardSection)
      : "overview"
  return { view, adminSection, dashboardSection }
}

function hashFor(view: View, adminSection: AdminSection, dashboardSection: DashboardSection): string {
  if (view === "admin") return `#/admin/${adminSection}`
  if (view === "dashboard") return `#/dashboard/${dashboardSection}`
  return `#/${view}`
}

export default function App() {
  const [view, setView] = useState<View>(() => parseHash(window.location.hash).view)
  const [adminSection, setAdminSection] = useState<AdminSection>(() => parseHash(window.location.hash).adminSection)
  const [dashboardSection, setDashboardSection] = useState<DashboardSection>(() => parseHash(window.location.hash).dashboardSection)
  const [libraryFilter, setLibraryFilter] = useState<LibraryFilter | null>(null)
  const remote = isRemoteHost()
  const [needToken, setNeedToken] = useState(remote && !getApiToken())
  const [refreshKey, setRefreshKey] = useState(0)

  function navigate(v: View, section?: AdminSection, dashSection?: DashboardSection) {
    const nextAdmin = section ?? adminSection
    const nextDash = dashSection ?? dashboardSection
    setView(v)
    setAdminSection(nextAdmin)
    setDashboardSection(nextDash)
    setRefreshKey((k) => k + 1) // chat + header refetch health on view change (#316)
    window.location.hash = hashFor(v, nextAdmin, nextDash)
  }

  // Back/forward + manual URL edits: sync state from the hash.
  useEffect(() => {
    function onHash() {
      const r = parseHash(window.location.hash)
      setView(r.view)
      setAdminSection(r.adminSection)
      setDashboardSection(r.dashboardSection)
      setRefreshKey((k) => k + 1) // chat + header refetch health on nav (#316)
    }
    window.addEventListener("hashchange", onHash)
    return () => window.removeEventListener("hashchange", onHash)
  }, [])

  function onGraphFilter(a: { kind: "category" | "folder"; value: string }) {
    setLibraryFilter({ [a.kind]: a.value })
    navigate("library")
  }

  return (
    <Shell
      view={view}
      onNavigate={navigate}
      adminSection={adminSection}
      onAdminSection={(s) => navigate("admin", s)}
      dashboardSection={dashboardSection}
      onDashboardSection={(s) => navigate("dashboard", undefined, s)}
    >
      {needToken && <ConnectOverlay onClose={() => setNeedToken(false)} />}
      <div className={view === "chat" ? "flex flex-1 flex-col h-full overflow-hidden" : "hidden"}>
        <ChatView refreshKey={refreshKey} />
      </div>
      {view === "library" && <LibraryView initialFilter={libraryFilter} />}
      {view === "graph" && <GraphView onFilter={onGraphFilter} />}
      {view === "dashboard" && <DashboardView section={dashboardSection} />}
      {view === "admin" && <AdminView readOnly={remote} section={adminSection} />}
    </Shell>
  )
}
