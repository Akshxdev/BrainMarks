import { useState } from "react"
import { Shell, type View } from "@/components/layout"
import { AdminView } from "@/pages/admin"
import { ChatView } from "@/pages/chat"
import { DashboardView } from "@/pages/dashboard"
import { LibraryView } from "@/pages/library"

export default function App() {
  const [view, setView] = useState<View>("chat")

  return (
    <Shell view={view} onNavigate={setView}>
      <div className={view === "chat" ? "flex flex-1 flex-col h-full overflow-hidden" : "hidden"}>
        <ChatView />
      </div>
      {view === "library" && <LibraryView />}
      {view === "dashboard" && <DashboardView />}
      {view === "admin" && <AdminView />}
    </Shell>
  )
}
