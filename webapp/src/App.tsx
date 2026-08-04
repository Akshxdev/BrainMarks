import { useState } from "react"
import { Shell, type View } from "@/components/layout"
import { AdminView } from "@/pages/admin"
import { ChatView } from "@/pages/chat"
import { DashboardView } from "@/pages/dashboard"
import { LibraryView, type LibraryFilter } from "@/pages/library"
import { GraphView } from "@/pages/graph"

export default function App() {
  const [view, setView] = useState<View>("chat")
  const [libraryFilter, setLibraryFilter] = useState<LibraryFilter | null>(null)

  function onGraphFilter(a: { kind: "tag" | "folder"; value: string }) {
    setLibraryFilter({ [a.kind]: a.value })
    setView("library")
  }

  return (
    <Shell view={view} onNavigate={setView}>
      <div className={view === "chat" ? "flex flex-1 flex-col h-full overflow-hidden" : "hidden"}>
        <ChatView />
      </div>
      {view === "library" && <LibraryView initialFilter={libraryFilter} />}
      {view === "graph" && <GraphView onFilter={onGraphFilter} />}
      {view === "dashboard" && <DashboardView />}
      {view === "admin" && <AdminView />}
    </Shell>
  )
}
