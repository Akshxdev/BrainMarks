import { useEffect, useState, useRef } from "react"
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
  listTags,
  getCategories,
  uploadDocument,
  uploadSessionDocument,
  listSessionDocuments,
  clearSessionDocuments,
  probeDeadLinks,
  retryBookmark,
  listDuplicates,
  mergeDuplicates,
  undoMerge,
  getRecommendations,
  archiveBookmark,
  removeBookmarkArchive,
  setBookmarkCategory,
  type Bookmark,
  type SearchChunk,
  type SearchFilters,
  type SessionDocument,
  type DuplicateGroup,
  type Recommendation,
} from "@/lib/api"
import { ScopeSelector, type ScopeOption } from "@/components/scope-selector"
import { isReadOnly } from "@/lib/remote"

const DOC_TYPES = ".pdf,.docx,.md,.txt,.html,.htm"

export type LibraryFilter = { tag?: string; folder?: string; category?: string }

export function LibraryView({ initialFilter }: { initialFilter?: LibraryFilter | null }) {
  const readOnly = isReadOnly()
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([])
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<SearchChunk[] | null>(null)
  const [loading, setLoading] = useState(true)
  const [activeTab, setActiveTab] = useState<"bookmarks" | "sources" | "documents" | "duplicates">("bookmarks")
  const [showAddModal, setShowAddModal] = useState(false)
  const [newUrl, setNewUrl] = useState("")
  const [adding, setAdding] = useState(false)
  const [tags, setTags] = useState<string[]>([])
  const [categoriesEnabled, setCategoriesEnabled] = useState(false)
  const [categories, setCategories] = useState<ScopeOption[]>([])
  const [uncategorized, setUncategorized] = useState(0)
  const [filterTags, setFilterTags] = useState<string[]>([])
  const [filterFolder, setFilterFolder] = useState("")
  const [filterStatus, setFilterStatus] = useState<string>("all")
  const [uploading, setUploading] = useState(false)
  const [uploadPct, setUploadPct] = useState(0)
  const [uploadingName, setUploadingName] = useState("")
  const [dragOver, setDragOver] = useState(false)
  const [sessionMode, setSessionMode] = useState(false)
  const [sessionDocs, setSessionDocs] = useState<SessionDocument[]>([])
  const [includeDead, setIncludeDead] = useState(false)
  const [probing, setProbing] = useState(false)
  const [retryingId, setRetryingId] = useState<string | null>(null)
  const [duplicates, setDuplicates] = useState<DuplicateGroup[]>([])
  const [mergedGroups, setMergedGroups] = useState<Record<string, { id: string; title: string }[]>>({})
  const [duplicatesLoading, setDuplicatesLoading] = useState(false)
  const [mergingId, setMergingId] = useState<string | null>(null)
  const [confirmingMerge, setConfirmingMerge] = useState<string | null>(null)
  const [undoingId, setUndoingId] = useState<string | null>(null)
  const [similarFor, setSimilarFor] = useState<{ id: string; items: Recommendation[] } | null>(null)
  const [similarLoading, setSimilarLoading] = useState<string | null>(null)
  const [archivingId, setArchivingId] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [selectedBookmark, setSelectedBookmark] = useState<Bookmark | null>(null)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [confirmingUrl, setConfirmingUrl] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [statusMsg, setStatusMsg] = useState<string | null>(null)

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

  async function loadCategories() {
    try {
      const cats = await getCategories()
      setCategoriesEnabled(cats.enabled)
      setCategories(cats.categories ?? [])
      setUncategorized(cats.uncategorized ?? 0)
    } catch {
      setCategoriesEnabled(false)
    }
  }

  useEffect(() => {
    void loadData()
    listTags().then(setTags).catch(() => setTags([]))
    void loadCategories()
    void loadSessionDocs()
    if (initialFilter) {
      if (initialFilter.tag) setFilterTags([initialFilter.tag])
      if (initialFilter.category) setFilterTags([initialFilter.category])
      if (initialFilter.folder) setFilterFolder(initialFilter.folder)
    }
  }, [])

  async function loadSessionDocs() {
    try {
      setSessionDocs(await listSessionDocuments())
    } catch {
      setSessionDocs([])
    }
  }

  async function handleClearSession() {
    try {
      await clearSessionDocuments()
      setSessionDocs([])
    } catch {
      setErrorMsg("Failed to clear session documents")
    }
  }

  async function handleProbe() {
    setProbing(true)
    setErrorMsg(null)
    try {
      const res = await probeDeadLinks()
      setStatusMsg(`Dead-link check complete — ${res.dead} dead, ${res.probed} probed.`)
      await loadData()
    } catch {
      setErrorMsg("Failed to run dead-link check")
    } finally {
      setProbing(false)
    }
  }

  async function handleRetry(bm: Bookmark) {
    if (!bm.id) return
    setRetryingId(bm.id)
    setErrorMsg(null)
    try {
      await retryBookmark(bm.id)
      setStatusMsg(`Re-fetched ${bm.title ?? bm.url}`)
      await loadData()
    } catch {
      setErrorMsg("Retry failed — the source is still unreachable")
    } finally {
      setRetryingId(null)
    }
  }

  async function loadDuplicates() {
    setDuplicatesLoading(true)
    try {
      const data = await listDuplicates()
      setDuplicates(data.groups ?? [])
      setMergedGroups(data.merged ?? {})
    } catch {
      setDuplicates([])
    } finally {
      setDuplicatesLoading(false)
    }
  }

  async function handleMerge(group: DuplicateGroup) {
    const keepId = group.bookmark_ids[0]
    if (!keepId) return
    setMergingId(keepId)
    setConfirmingMerge(null)
    setErrorMsg(null)
    try {
      const res = await mergeDuplicates(keepId, group.bookmark_ids.slice(1))
      setStatusMsg(`Merged ${res.removed_ids.length} duplicate(s) — reversible (undo available)`)
      setMergedGroups((prev) => ({
        ...prev,
        [keepId]: group.bookmark_ids.slice(1).map((id) => {
          const it = group.items.find((i) => i.id === id)
          return { id, title: it?.title ?? id }
        }),
      }))
      setDuplicates((prev) => prev.filter((g) => g.bookmark_ids[0] !== keepId))
      await loadData()
    } catch (e: any) {
      setErrorMsg(e.message ?? "Merge failed")
    } finally {
      setMergingId(null)
    }
  }

  async function handleUndoMerge(keepId: string) {
    setUndoingId(keepId)
    setErrorMsg(null)
    try {
      const res = await undoMerge(keepId)
      setStatusMsg(`Restored ${res.restored_ids.length} source(s)`)
      setMergedGroups((prev) => {
        const next = { ...prev }
        delete next[keepId]
        return next
      })
      await loadData()
    } catch {
      setErrorMsg("Undo failed")
    } finally {
      setUndoingId(null)
    }
  }

  async function handleSimilar(bm: Bookmark) {
    if (!bm.id) return
    if (similarFor?.id === bm.id) {
      setSimilarFor(null)
      return
    }
    setSimilarLoading(bm.id)
    try {
      const filters: SearchFilters | undefined =
        filterTags.length > 0 || filterFolder
          ? categoryFilters(filterTags, filterFolder)
          : undefined
      const recs = await getRecommendations(bm.id, filters)
      setSimilarFor({ id: bm.id, items: recs })
    } catch {
      setSimilarFor({ id: bm.id, items: [] })
    } finally {
      setSimilarLoading(null)
    }
  }

  async function handleArchive(bm: Bookmark) {
    if (!bm.id) return
    setArchivingId(bm.id)
    setErrorMsg(null)
    try {
      if (bm.archived_at) {
        await removeBookmarkArchive(bm.id)
        setStatusMsg(`Removed local archive`)
      } else {
        await archiveBookmark(bm.id)
        setStatusMsg(`Archived ${bm.title ?? bm.url} locally`)
      }
      await loadData()
    } catch (e: any) {
      setErrorMsg(e.message ?? "Archive operation failed")
    } finally {
      setArchivingId(null)
    }
  }

  async function runSearch() {
    const q = query.trim()
    if (!q) {
      setResults(null)
      return
    }
    const filters: SearchFilters | undefined =
      filterTags.length > 0 || filterFolder || includeDead
        ? categoryFilters(filterTags, filterFolder, includeDead)
        : undefined
    setResults(await searchBookmarks(q, 10, filters))
  }

  // Build the structured search filters: categories replace tags when the v5
  // feature is enabled; otherwise fall back to the legacy topic chips.
  // "Uncategorized" is a client-side browse filter, so it's excluded here.
  function categoryFilters(
    tags: string[],
    folder: string,
    includeDead = false,
  ): SearchFilters | undefined {
    const out: SearchFilters = {
      topics: [],
      categories: [],
      folder_path: folder || null,
      include_dead: includeDead,
    }
    const scoped = tags.filter((t) => t !== "Uncategorized")
    if (scoped.length > 0) {
      if (categoriesEnabled) out.categories = scoped
      else out.topics = scoped
    }
    return out
  }

  async function handleAddSource() {
    const u = newUrl.trim()
    if (!u) return
    setAdding(true)
    setErrorMsg(null)
    try {
      await createBookmark(u, undefined, "webpage")
      setNewUrl("")
      setShowAddModal(false)
      await loadData()
    } catch {
      setErrorMsg("Failed to add source URL")
    } finally {
      setAdding(false)
    }
  }

  async function handleFiles(files: FileList | File[]) {
    const list = Array.from(files).filter((f) => f.name)
    if (list.length === 0) return
    setErrorMsg(null)
    setShowAddModal(false)
    if (sessionMode) {
      setActiveTab("bookmarks")
    } else {
      setActiveTab("documents")
    }
    for (const file of list) {
      setUploading(true)
      setUploadingName(file.name)
      setUploadPct(0)
      try {
        if (sessionMode) {
          await uploadSessionDocument(file)
          await loadSessionDocs()
        } else {
          await uploadDocument(file, setUploadPct)
          await loadData()
        }
      } catch (e: any) {
        setErrorMsg(`Failed to upload ${file.name}: ${e.message ?? "error"}`)
      } finally {
        setUploading(false)
      }
    }
  }

  async function confirmDelete(url: string) {
    setErrorMsg(null)
    try {
      await deleteBookmarkByUrl(url)
      if (selectedBookmark?.url === url) {
        setSelectedBookmark(null)
      }
      setConfirmingUrl(null)
      await loadData()
    } catch {
      setErrorMsg("Failed to delete bookmark")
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

  function switchTab(tab: "bookmarks" | "sources" | "documents" | "duplicates") {
    setSelectedBookmark(null) // close the detail panel when switching tabs
    setActiveTab(tab)
  }

  const rawRows = results ? results : bookmarks
  const rows = activeTab === "sources"
    ? rawRows.filter((b) => ("source_type" in b ? b.source_type === "webpage" : false))
    : activeTab === "documents"
      ? rawRows.filter((b) => ("source_type" in b ? b.source_type === "document" : false))
      : rawRows.filter((b) => ("source_type" in b ? b.source_type !== "webpage" && b.source_type !== "document" : true))

  // Browse-list scoping by selected category buckets (when not searching).
  // Multi-select: a source matches if its primary category is in the selection.
  const knownCategories = new Set(categories.map((c) => c.name))
  const uncatSelected = filterTags.includes("Uncategorized")
  const catSelected = filterTags.filter((t) => t !== "Uncategorized")
  const rowsByCategory =
    results === null && categoriesEnabled && filterTags.length > 0
      ? rows.filter((b) => {
          const bm = b as Bookmark
          const primary = (bm.tags ?? [])[0] ?? ""
          if (uncatSelected && (!primary || !knownCategories.has(primary))) return true
          return catSelected.includes(primary)
        })
      : rows

  // Status filter (client-side; the browse list is already loaded in memory).
  // Skipped while searching (results are relevance-ranked chunks, not bookmarks).
  const rowsByStatus =
    filterStatus === "all"
      ? rowsByCategory
      : filterStatus === "archived"
        ? rowsByCategory.filter((b) => !!(b as Bookmark).archived_at)
        : rowsByCategory.filter((b) => (b as Bookmark).status === filterStatus)

  const displayedRows = results !== null ? rowsByCategory : rowsByStatus

  return (
    <>
      <Topbar title="Library">
        {readOnly && (
          <span className="rounded bg-accent/10 px-1.5 py-0.5 text-[10px] text-accent">read-only</span>
        )}
        <Button
          variant={activeTab === "bookmarks" ? "outline" : "ghost"}
          size="sm"
          className={activeTab === "bookmarks" ? "bg-muted/30" : ""}
          onClick={() => switchTab("bookmarks")}
        >
          Bookmarks
        </Button>
        <Button
          variant={activeTab === "sources" ? "outline" : "ghost"}
          size="sm"
          className={activeTab === "sources" ? "bg-muted/30" : ""}
          onClick={() => switchTab("sources")}
        >
          Web sources
        </Button>
        <Button
          variant={activeTab === "documents" ? "outline" : "ghost"}
          size="sm"
          className={activeTab === "documents" ? "bg-muted/30" : ""}
          onClick={() => switchTab("documents")}
        >
          Documents
        </Button>
        <Button
          variant={activeTab === "duplicates" ? "outline" : "ghost"}
          size="sm"
          className={activeTab === "duplicates" ? "bg-muted/30" : ""}
          onClick={() => {
            switchTab("duplicates")
            void loadDuplicates()
          }}
        >
          Duplicates
        </Button>
        <Button size="sm" variant="outline" onClick={() => void handleProbe()} disabled={probing}>
          {probing ? "Checking…" : "Check dead links"}
        </Button>
        <Button size="sm" onClick={() => setShowAddModal(!showAddModal)}>
          {showAddModal ? "Cancel" : "+ Add"}
        </Button>
      </Topbar>

      {showAddModal && (
        <motion.div
          initial={{ opacity: 0, y: -6 }}
          animate={{ opacity: 1, y: 0 }}
          className="flex flex-col gap-3 border-b border-border/80 bg-card px-5 py-3"
        >
          <div className="flex items-center gap-2">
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
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <span className="text-muted-foreground">upload to</span>
            <button
              onClick={() => setSessionMode(false)}
              className={`rounded px-2 py-0.5 transition-colors ${
                !sessionMode ? "bg-accent/15 text-accent" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Library (saved)
            </button>
            <button
              onClick={() => setSessionMode(true)}
              className={`rounded px-2 py-0.5 transition-colors ${
                sessionMode ? "bg-accent/15 text-accent" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Session (not saved)
            </button>
            {sessionMode && (
              <span className="text-[10px] text-warning">ephemeral — queryable this session only, cleared on session end</span>
            )}
          </div>

          <div
            onClick={() => fileInputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault()
              setDragOver(true)
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDragOver(false)
              void handleFiles(e.dataTransfer.files)
            }}
            role="button"
            tabIndex={0}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && fileInputRef.current?.click()}
            aria-label="Upload a document"
            className={`flex cursor-pointer flex-col items-center justify-center gap-1 rounded border border-dashed px-4 py-4 text-center transition-colors ${
              dragOver ? "border-accent bg-accent/10" : "border-border/70 hover:border-accent/50"
            }`}
          >
            <span className="text-xs font-medium text-foreground">
              {uploading ? `Uploading ${uploadingName}… ${uploadPct}%` : "Drop a document here, or click to browse"}
            </span>
            <span className="text-[10px] text-muted-foreground">
              PDF · DOCX · MD · TXT · HTML — up to 20 MB. Stored locally, never leaves your machine.
            </span>
            {uploading && (
              <div className="h-1.5 w-48 overflow-hidden rounded bg-muted/40">
                <motion.div
                  className="h-full bg-accent"
                  animate={{ width: `${Math.max(uploadPct, 8)}%` }}
                  transition={{ duration: 0.2 }}
                />
              </div>
            )}
          </div>
          <input
            ref={fileInputRef}
            type="file"
            accept={DOC_TYPES}
            multiple
            className="hidden"
            onChange={(e) => e.target.files && void handleFiles(e.target.files)}
          />
        </motion.div>
      )}

      <div className="flex items-center gap-2 border-b border-border/50 px-5 py-2">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void runSearch()}
          placeholder="Search bookmarks, text, domains…"
          aria-label="Search bookmarks, text, domains"
          name="search"
          id="library-search-input"
          className="max-w-md bg-muted/30 text-xs"
        />
        <Button variant="outline" size="sm" onClick={() => void runSearch()}>
          Search
        </Button>
        {results !== null && (
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setResults(null)
              setQuery("")
              setFilterTags([])
              setFilterFolder("")
            }}
          >
            Clear
          </Button>
        )}
      </div>

      {/* Category buckets (v5, when enabled) or legacy tags + folder filter */}
      <div className="flex flex-wrap items-center gap-1 border-b border-border/40 px-5 py-1.5 text-[11px]">
        <ScopeSelector
          label="filter"
          options={categoriesEnabled ? categories : tags.map((t) => ({ name: t, count: 0 }))}
          uncategorized={categoriesEnabled ? uncategorized : 0}
          value={filterTags}
          onChange={setFilterTags}
          multi
        />
        <Input
          value={filterFolder}
          onChange={(e) => setFilterFolder(e.target.value)}
          placeholder="folder path filter"
          aria-label="Filter by folder path"
          name="folder-filter"
          id="library-folder-filter"
          className="ml-auto h-6 max-w-[180px] bg-muted/30 text-[11px]"
        />
        <label className="flex items-center gap-1 text-[11px] text-muted-foreground">
          <input
            type="checkbox"
            checked={includeDead}
            onChange={(e) => setIncludeDead(e.target.checked)}
            className="accent-accent"
            name="include-dead"
            id="include-dead-checkbox"
          />
          include dead
        </label>
        <select
          value={filterStatus}
          onChange={(e) => setFilterStatus(e.target.value)}
          aria-label="Filter by status"
          name="status-filter"
          id="library-status-filter"
          className="h-6 rounded border border-input bg-background px-1.5 text-[11px] text-foreground outline-none focus:ring-1 focus:ring-accent"
        >
          <option value="all">all statuses</option>
          <option value="active">active</option>
          <option value="pending">pending</option>
          <option value="failed">failed</option>
          <option value="dead">dead</option>
          <option value="archived">archived</option>
        </select>
        {(filterTags.length > 0 || filterFolder || includeDead || filterStatus !== "all") && (
          <Button
            variant="ghost"
            size="sm"
            className="h-6 px-1.5 text-[11px]"
            onClick={() => {
              setFilterTags([])
              setFilterFolder("")
              setIncludeDead(false)
              setFilterStatus("all")
            }}
          >
            clear
          </Button>
        )}
      </div>

      {errorMsg && (
        <div className="flex items-center justify-between border-b border-destructive/40 bg-destructive/10 px-5 py-2 text-xs text-destructive">
          <span>{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)} className="hover:underline">✕</button>
        </div>
      )}

      {statusMsg && (
        <div className="flex items-center justify-between border-b border-accent/40 bg-accent/10 px-5 py-2 text-xs text-accent">
          <span>{statusMsg}</span>
          <button onClick={() => setStatusMsg(null)} className="hover:underline">✕</button>
        </div>
      )}

      {sessionDocs.length > 0 && (
        <div className="flex flex-wrap items-center gap-1 border-b border-warning/30 bg-warning/5 px-5 py-1.5 text-[11px]">
          <span className="mr-1 text-warning">session docs (not saved)</span>
          {sessionDocs.map((d) => (
            <span key={d.id} className="rounded bg-muted/40 px-1.5 py-0.5 text-muted-foreground">
              {d.title}
            </span>
          ))}
          <button
            onClick={() => void handleClearSession()}
            className="ml-auto rounded px-1.5 py-0.5 text-[10px] text-warning hover:bg-warning/10"
          >
            clear session
          </button>
        </div>
      )}

      <div className="flex min-w-0 flex-1 min-h-0">
        <ScrollArea className="flex-1">
          {activeTab === "duplicates" ? (
            duplicatesLoading ? (
              <p className="p-8 text-sm text-muted-foreground">Scanning for duplicates…</p>
            ) : duplicates.length === 0 && Object.keys(mergedGroups).length === 0 ? (
              <div className="mx-auto max-w-md p-8 text-center">
                <div className="rounded-lg border border-border/80 bg-card/60 p-6 shadow-md">
                  <div className="mb-2 text-sm font-semibold text-foreground">No duplicates found</div>
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    Sources are compared by content similarity (MinHash). Duplicates will appear here.
                  </p>
                </div>
              </div>
            ) : (
              <div className="space-y-3 p-4">
                {duplicates.map((g, gi) => {
                  const keepId = g.bookmark_ids[0]
                  const confirming = confirmingMerge === keepId
                  return (
                    <div key={gi} className="rounded border border-warning/30 bg-warning/5 p-3">
                      <div className="mb-2 flex items-center justify-between text-xs">
                        <span className="text-warning">
                          Group · similarity {Math.round(g.similarity * 100)}%
                        </span>
                        {!confirming && (
                          <Button
                            size="sm"
                            className="h-6 px-2 text-[11px]"
                            onClick={() => setConfirmingMerge(keepId)}
                            disabled={mergingId === keepId}
                          >
                            Merge into first
                          </Button>
                        )}
                      </div>
                      {g.items.map((it) => (
                        <div key={it.id} className="py-1 text-xs">
                          <span className="mr-1 text-accent">{it.id === keepId ? "★ keep" : "· dup"}</span>
                          <span className="text-foreground">{it.title}</span>
                          <span className="ml-1 text-muted-foreground/60">({it.url})</span>
                        </div>
                      ))}
                      {confirming && (
                        <div className="mt-2 rounded border border-warning/40 bg-warning/10 p-2 text-center text-xs">
                          <span className="text-warning">
                            Merge {g.items.length - 1} duplicate(s) into the first? Sources below are kept but hidden
                            (reversible — you can undo afterwards).
                          </span>
                          <div className="mt-2 flex justify-center gap-2">
                            <Button size="sm" variant="outline" className="h-6 px-2 text-[11px] border-destructive/40 text-destructive hover:bg-destructive/10" onClick={() => setConfirmingMerge(null)}>
                              Cancel
                            </Button>
                            <Button size="sm" className="h-6 px-2 text-[11px]" onClick={() => void handleMerge(g)} disabled={mergingId === keepId}>
                              {mergingId === keepId ? "Merging…" : "Confirm merge"}
                            </Button>
                          </div>
                        </div>
                      )}
                    </div>
                  )
                })}

                {Object.keys(mergedGroups).length > 0 && (
                  <div className="rounded border border-accent/30 bg-accent/5 p-3">
                    <div className="mb-2 text-xs text-accent">Recently merged — reversible</div>
                    {Object.entries(mergedGroups).map(([keepId, items]) => (
                      <div key={keepId} className="py-1 text-xs">
                        <span className="text-foreground">★ {items[0]?.title ?? keepId}</span>
                        <span className="ml-1 text-muted-foreground/60">({items.length} hidden)</span>
                        <Button
                          size="sm"
                          variant="outline"
                          className="ml-2 h-6 px-2 text-[10px] border-accent/40 text-accent hover:bg-accent/10"
                          onClick={() => void handleUndoMerge(keepId)}
                          disabled={undoingId === keepId}
                        >
                          {undoingId === keepId ? "Restoring…" : "Undo"}
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )
          ) : loading ? (
            <p className="p-8 text-sm text-muted-foreground">Loading…</p>
          ) : displayedRows.length === 0 ? (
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
            <div className="min-w-0 overflow-hidden p-2">
              {results !== null && (filterTags.length > 0 || filterFolder) && (
                <div className="mb-2 flex items-center gap-1 px-1 text-[11px] text-muted-foreground">
                  <span className="text-accent">filtered by</span>
                  {filterTags.length > 0 && (
                    <span className="rounded bg-accent/10 px-1.5 py-0.5 text-accent">
                      {categoriesEnabled ? "category: " : "tag: "}
                      {filterTags.join(", ")}
                    </span>
                  )}
                  {filterFolder && (
                    <span className="rounded bg-accent/10 px-1.5 py-0.5 text-accent">folder: {filterFolder}</span>
                  )}
                </div>
              )}
              {displayedRows.map((b, idx) => {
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
                    className="flex min-w-0 w-full max-w-full cursor-pointer items-center gap-3 rounded-sm px-3 py-2.5 hover:bg-muted/40"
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

                    {!isSearch && !readOnly && ((b as Bookmark).status === "dead" || (b as Bookmark).status === "failed") && (
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-6 px-2 text-[10px] border-accent/40 text-accent hover:bg-accent/10"
                        onClick={(e) => {
                          e.stopPropagation()
                          void handleRetry(b as Bookmark)
                        }}
                        disabled={retryingId === (b as Bookmark).id}
                      >
                        {retryingId === (b as Bookmark).id ? "Retrying…" : "Retry"}
                      </Button>
                    )}

                    {!isSearch && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          void handleSimilar(b as Bookmark)
                        }}
                        aria-label="Show similar bookmarks"
                        title="Show similar bookmarks (You might also like)"
                        className={`flex items-center gap-1 rounded p-1 text-xs ${similarLoading === (b as Bookmark).id ? "text-accent" : "text-muted-foreground/60 hover:bg-accent/10 hover:text-accent"}`}
                      >
                        <span aria-hidden="true">{similarLoading === (b as Bookmark).id ? "…" : "⧉"}</span>
                        <span className="hidden text-[10px] sm:inline">similar</span>
                      </button>
                    )}

                    {!isSearch && !readOnly && (
                      <button
                        onClick={(e) => {
                          e.stopPropagation()
                          void handleArchive(b as Bookmark)
                        }}
                        aria-label={(b as Bookmark).archived_at ? "Remove local archive" : "Archive locally (snapshot)"}
                        title={(b as Bookmark).archived_at ? "Remove local archive" : "Archive locally (snapshot)"}
                        className={`flex items-center gap-1 rounded p-1 text-xs ${(b as Bookmark).archived_at ? "text-accent" : "text-muted-foreground/60 hover:bg-accent/10 hover:text-accent"}`}
                      >
                        <span aria-hidden="true">{archivingId === (b as Bookmark).id ? "…" : (b as Bookmark).archived_at ? "🗂" : "🕸"}</span>
                        <span className="hidden text-[10px] sm:inline">{(b as Bookmark).archived_at ? "archived" : "archive"}</span>
                      </button>
                    )}

                    {similarFor?.id === (b as Bookmark).id && (
                      <div
                        className="flex-1 basis-full"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="mt-1 rounded border border-accent/30 bg-accent/5 p-2">
                          <div className="mb-1 text-[10px] uppercase tracking-wider text-accent">
                            You might also like
                          </div>
                          {similarFor.items.length === 0 ? (
                            <div className="text-[11px] text-muted-foreground/60">No related bookmarks found.</div>
                          ) : (
                            similarFor.items.map((r) => (
                              <div key={r.bookmark_id} className="py-0.5 text-[11px]">
                                <span className="text-accent">❯ </span>
                                <a href={r.url} target="_blank" rel="noreferrer" className="text-secondary-foreground hover:text-accent">
                                  {r.title}
                                </a>
                              </div>
                            ))
                          )}
                        </div>
                      </div>
                    )}

                    {bmUrl && !readOnly && (
                      confirmingUrl === bmUrl ? (
                        <div
                          onClick={(e) => e.stopPropagation()}
                          className="flex items-center gap-1 text-xs"
                        >
                          <span className="text-[11px] text-destructive">Delete?</span>
                          <Button
                            size="sm"
                            variant="destructive"
                            className="h-6 px-2 text-[10px]"
                            onClick={() => void confirmDelete(bmUrl)}
                          >
                            Confirm
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            className="h-6 px-1.5 text-[10px]"
                            onClick={() => setConfirmingUrl(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      ) : (
                        <button
                          onClick={(e) => {
                            e.stopPropagation()
                            setConfirmingUrl(bmUrl)
                          }}
                          title="Delete bookmark"
                          className="rounded p-1 text-xs text-muted-foreground/60 hover:bg-destructive/10 hover:text-destructive"
                        >
                          ✕
                        </button>
                      )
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
                  aria-label="Close bookmark details"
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

                  {categoriesEnabled && (
                    <div>
                      <label className="text-[10px] text-muted-foreground uppercase tracking-wider">Category</label>
                      <select
                        value={(selectedBookmark.tags ?? [])[0] ?? "Uncategorized"}
                        onChange={(e) => {
                          const cat = e.target.value === "Uncategorized" ? "" : e.target.value
                          if (!selectedBookmark.id) return
                          void setBookmarkCategory(selectedBookmark.id, cat)
                            .then((updated) => setSelectedBookmark({ ...selectedBookmark, tags: updated.tags }))
                            .then(() => loadCategories())
                            .catch(() => setErrorMsg("Failed to update category"))
                        }}
                        className="w-full rounded border border-input bg-background px-2 py-1.5 text-xs text-foreground outline-none focus:ring-1 focus:ring-accent"
                      >
                        <option value="Uncategorized">Uncategorized</option>
                        {categories.map((c) => (
                          <option key={c.name} value={c.name}>{c.name}</option>
                        ))}
                      </select>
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
                    {confirmingUrl === selectedBookmark.url ? (
                      <div className="flex flex-col gap-2 rounded border border-destructive/40 bg-destructive/10 p-2 text-center">
                        <span className="text-xs text-destructive font-medium">Delete this bookmark?</span>
                        <div className="flex gap-2">
                          <Button
                            variant="destructive"
                            size="sm"
                            className="flex-1"
                            onClick={() => void confirmDelete(selectedBookmark.url)}
                          >
                            Delete
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            className="flex-1"
                            onClick={() => setConfirmingUrl(null)}
                          >
                            Cancel
                          </Button>
                        </div>
                      </div>
                    ) : (
                      <Button
                        variant="outline"
                        size="sm"
                        className="w-full border-destructive/40 text-destructive hover:bg-destructive/10"
                        onClick={() => setConfirmingUrl(selectedBookmark.url)}
                      >
                        Delete Bookmark
                      </Button>
                    )}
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
