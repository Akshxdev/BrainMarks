import { useEffect, useState } from "react"
import { motion } from "motion/react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ScrollArea } from "@/components/ui/scroll-area"
import { StatusPill, Topbar } from "@/components/layout"
import { listBookmarks, searchBookmarks, createBookmark, type Bookmark, type SearchChunk } from "@/lib/api"

export function LibraryView() {
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([])
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<SearchChunk[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState<"bookmarks" | "sources">("bookmarks")
  const [showAddModal, setShowAddModal] = useState(false)
  const [newUrl, setNewUrl] = useState("")
  const [adding, setAdding] = useState(false)

  async function loadData() {
    setLoading(true)
    try {
      const data = await listBookmarks(200)
      setBookmarks(data)
    } catch {
      setBookmarks([])
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadData()
  }, [])

  async function runSearch() {
    const q = query.trim()
    if (!q) {
      setResults(null)
      return
    }
    setResults(await searchBookmarks(q, 10))
  }

  async function handleAddSource() {
    const u = newUrl.trim()
    if (!u) return
    setAdding(true)
    try {
      await createBookmark(u)
      setNewUrl("")
      setShowAddModal(false)
      await loadData()
    } catch (e) {
      alert("Failed to add source URL")
    } finally {
      setAdding(false)
    }
  }

  const rawRows = results ? results : bookmarks
  const rows = activeTab === "sources" 
    ? rawRows.filter(b => ("status" in b ? b.status === "active" : true))
    : rawRows

  return (
    <>
      <Topbar title="Library">
        <Button
          variant={activeTab === "bookmarks" ? "outline" : "ghost"}
          size="sm"
          className={activeTab === "bookmarks" ? "bg-muted/30" : ""}
          onClick={() => setActiveTab("bookmarks")}
        >
          Bookmarks
        </Button>
        <Button
          variant={activeTab === "sources" ? "outline" : "ghost"}
          size="sm"
          className={activeTab === "sources" ? "bg-muted/30" : ""}
          onClick={() => setActiveTab("sources")}
        >
          Web sources
        </Button>
        <Button size="sm" onClick={() => setShowAddModal(!showAddModal)}>
          {showAddModal ? "Cancel" : "+ Add source"}
        </Button>
      </Topbar>

      {showAddModal && (
        <motion.div
          initial={{ opacity: 0, y: -6 }}
          animate={{ opacity: 1, y: 0 }}
          className="flex items-center gap-2 border-b border-border/80 bg-card px-5 py-3"
        >
          <Input
            value={newUrl}
            onChange={(e) => setNewUrl(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && void handleAddSource()}
            placeholder="Enter web page URL to ingest (e.g. https://example.com)…"
            className="flex-1 bg-muted/30 text-xs"
            autoFocus
          />
          <Button size="sm" onClick={() => void handleAddSource()} disabled={adding}>
            {adding ? "Ingesting…" : "Add URL"}
          </Button>
        </motion.div>
      )}

      <div className="flex items-center gap-2 border-b border-border/50 px-5 py-2">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void runSearch()}
          placeholder="Search bookmarks, tags, domains…"
          className="max-w-md bg-muted/30 text-xs"
        />
        <Button variant="outline" size="sm" onClick={() => void runSearch()}>
          Search
        </Button>
        {results !== null && (
          <Button variant="ghost" size="sm" onClick={() => setResults(null)}>
            Clear
          </Button>
        )}
      </div>

      <ScrollArea className="flex-1">
        {loading ? (
          <p className="p-8 text-sm text-muted-foreground">Loading…</p>
        ) : rows.length === 0 ? (
          <p className="p-8 text-sm text-muted-foreground">
            No items in {activeTab} yet — import from the extension or click + Add source.
          </p>
        ) : (
          <div className="p-2">
            {rows.map((b, idx) => {
              const isSearch = "text" in b
              const bm = isSearch ? (b as unknown as SearchChunk) : (b as Bookmark)
              return (
                <motion.div
                  key={bm.id ?? b.id}
                  initial={{ opacity: 0, x: -8 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ duration: 0.2, delay: Math.min(idx * 0.025, 0.3) }}
                  className="flex items-center gap-3 rounded-sm px-3 py-2.5 hover:bg-muted/40"
                >
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13px] font-medium text-foreground">
                      {bm.title ?? b.url}
                    </div>
                    <div className="truncate text-xs text-muted-foreground">
                      {isSearch ? (bm as SearchChunk).url : (b as Bookmark).url} ·{" "}
                      {isSearch ? `score ${((bm as SearchChunk).score ?? 0).toFixed(3)}` : (b as Bookmark).status}
                    </div>
                  </div>
                  {!isSearch && <StatusPill status={(b as Bookmark).status} />}
                </motion.div>
              )
            })}
          </div>
        )}
      </ScrollArea>
    </>
  )
}
