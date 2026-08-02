import { useEffect, useState } from "react"
import { motion, AnimatePresence } from "motion/react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ScrollArea } from "@/components/ui/scroll-area"
import { StatusPill, Topbar } from "@/components/layout"
import {
  listBookmarks,
  searchBookmarks,
  createBookmark,
  deleteBookmarkByUrl,
  getBookmarkDetail,
  type Bookmark,
  type SearchChunk,
} from "@/lib/api"

export function LibraryView() {
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([])
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<SearchChunk[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState<"bookmarks" | "sources">("bookmarks")
  const [showAddModal, setShowAddModal] = useState(false)
  const [newUrl, setNewUrl] = useState("")
  const [adding, setAdding] = useState(false)

  const [selectedBookmark, setSelectedBookmark] = useState<Bookmark | null>(null)
  const [loadingDetail, setLoadingDetail] = useState(false)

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
      await createBookmark(u, undefined, "webpage")
      setNewUrl("")
      setShowAddModal(false)
      await loadData()
    } catch {
      alert("Failed to add source URL")
    } finally {
      setAdding(false)
    }
  }

  async function handleDelete(url: string, e: React.MouseEvent) {
    e.stopPropagation()
    if (!window.confirm(`Delete bookmark for URL: ${url}?`)) return
    try {
      await deleteBookmarkByUrl(url)
      if (selectedBookmark?.url === url) {
        setSelectedBookmark(null)
      }
      await loadData()
    } catch {
      alert("Failed to delete bookmark")
    }
  }

  async function handleSelectRow(bm: Bookmark) {
    if (!bm.id) return
    setLoadingDetail(true)
    try {
      const detail = await getBookmarkDetail(bm.id)
      setSelectedBookmark(detail)
    } catch {
      setSelectedBookmark(bm)
    } finally {
      setLoadingDetail(false)
    }
  }

  const rawRows = results ? results : bookmarks
  const rows = activeTab === "sources"
    ? rawRows.filter((b) => ("source_type" in b ? b.source_type === "webpage" : false))
    : rawRows.filter((b) => ("source_type" in b ? b.source_type !== "webpage" : true))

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
          placeholder="Search bookmarks, text, domains…"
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

      <div className="flex flex-1 min-h-0">
        <ScrollArea className="flex-1">
          {loading ? (
            <p className="p-8 text-sm text-muted-foreground">Loading…</p>
          ) : rows.length === 0 ? (
            <div className="mx-auto max-w-md p-8 text-center">
              <div className="rounded-lg border border-border/80 bg-card/60 p-6 shadow-md">
                <div className="mb-2 text-sm font-semibold text-foreground">No {activeTab} yet</div>
                <p className="text-xs text-muted-foreground leading-relaxed mb-4">
                  Import bookmarks directly using the BrainMarks browser extension, or click below to ingest a web page URL.
                </p>
                <Button size="sm" onClick={() => setShowAddModal(true)}>
                  + Add source URL
                </Button>
              </div>
            </div>
          ) : (
            <div className="p-2">
              {rows.map((b, idx) => {
                const isSearch = "text" in b
                const bm = isSearch ? (b as unknown as SearchChunk) : (b as Bookmark)
                const bmUrl = isSearch ? (bm as SearchChunk).url : (b as Bookmark).url

                return (
                  <motion.div
                    key={bm.id ?? b.id}
                    initial={{ opacity: 0, x: -8 }}
                    animate={{ opacity: 1, x: 0 }}
                    transition={{ duration: 0.2, delay: Math.min(idx * 0.025, 0.3) }}
                    onClick={() => !isSearch && void handleSelectRow(b as Bookmark)}
                    className="flex cursor-pointer items-center gap-3 rounded-sm px-3 py-2.5 hover:bg-muted/40"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-[13px] font-medium text-foreground">
                        {bm.title ?? bmUrl}
                      </div>
                      <div className="truncate text-xs text-muted-foreground">
                        {bmUrl} ·{" "}
                        {isSearch
                          ? `score ${((bm as SearchChunk).score ?? 0).toFixed(3)}`
                          : (b as Bookmark).status}
                      </div>
                    </div>

                    {!isSearch && <StatusPill status={(b as Bookmark).status} />}

                    {bmUrl && (
                      <button
                        onClick={(e) => void handleDelete(bmUrl, e)}
                        title="Delete bookmark"
                        className="rounded p-1 text-xs text-muted-foreground/60 hover:bg-destructive/10 hover:text-destructive"
                      >
                        ✕
                      </button>
                    )}
                  </motion.div>
                )
              })}
            </div>
          )}
        </ScrollArea>

        {/* Detail view drawer */}
        <AnimatePresence>
          {selectedBookmark && (
            <motion.div
              initial={{ opacity: 0, x: 20 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 20 }}
              className="w-80 shrink-0 border-l border-border bg-card/60 p-4 text-xs overflow-y-auto"
            >
              <div className="flex items-center justify-between mb-3">
                <span className="font-semibold text-foreground">Bookmark Detail</span>
                <button
                  onClick={() => setSelectedBookmark(null)}
                  className="text-muted-foreground hover:text-foreground"
                >
                  ✕
                </button>
              </div>

              {loadingDetail ? (
                <p className="text-muted-foreground py-4">Loading details…</p>
              ) : (
                <div className="space-y-3">
                  <div>
                    <label className="text-[10px] text-muted-foreground uppercase tracking-wider">Title</label>
                    <div className="font-medium text-foreground">{selectedBookmark.title ?? "Untitled"}</div>
                  </div>

                  <div>
                    <label className="text-[10px] text-muted-foreground uppercase tracking-wider">URL</label>
                    <a
                      href={selectedBookmark.url}
                      target="_blank"
                      rel="noreferrer"
                      className="block truncate text-accent hover:underline"
                    >
                      {selectedBookmark.url}
                    </a>
                  </div>

                  <div className="flex gap-4">
                    <div>
                      <label className="text-[10px] text-muted-foreground uppercase tracking-wider">Status</label>
                      <div>
                        <StatusPill status={selectedBookmark.status} />
                      </div>
                    </div>
                    <div>
                      <label className="text-[10px] text-muted-foreground uppercase tracking-wider">Type</label>
                      <div className="text-foreground">{selectedBookmark.source_type ?? "bookmark"}</div>
                    </div>
                  </div>

                  {selectedBookmark.folder_path && (
                    <div>
                      <label className="text-[10px] text-muted-foreground uppercase tracking-wider">Folder Path</label>
                      <div className="text-foreground">{selectedBookmark.folder_path}</div>
                    </div>
                  )}

                  {selectedBookmark.source && (
                    <div>
                      <label className="text-[10px] text-muted-foreground uppercase tracking-wider">Extracted Text ({selectedBookmark.source.char_count ?? 0} chars)</label>
                      <div className="mt-1 max-h-48 overflow-y-auto rounded bg-muted/30 p-2 font-mono text-[11px] text-muted-foreground whitespace-pre-wrap">
                        {selectedBookmark.source.extracted_text || "(Empty content)"}
                      </div>
                    </div>
                  )}

                  <div className="pt-2">
                    <Button
                      variant="outline"
                      size="sm"
                      className="w-full border-destructive/40 text-destructive"
                      onClick={(e) => void handleDelete(selectedBookmark.url, e as any)}
                    >
                      Delete Bookmark
                    </Button>
                  </div>
                </div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </>
  )
}
