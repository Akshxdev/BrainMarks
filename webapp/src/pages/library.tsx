import { useEffect, useState } from "react"
import { motion } from "motion/react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { ScrollArea } from "@/components/ui/scroll-area"
import { StatusPill, Topbar } from "@/components/layout"
import { listBookmarks, searchBookmarks, type Bookmark, type SearchChunk } from "@/lib/api"

export function LibraryView() {
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([])
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<SearchChunk[] | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    listBookmarks(200)
      .then(setBookmarks)
      .catch(() => setBookmarks([]))
      .finally(() => setLoading(false))
  }, [])

  async function runSearch() {
    const q = query.trim()
    if (!q) {
      setResults(null)
      return
    }
    setResults(await searchBookmarks(q, 10))
  }

  const rows = results ? results : bookmarks

  return (
    <>
      <Topbar title="Library">
        <Button variant="outline" size="sm" className="bg-muted/30">
          Bookmarks
        </Button>
        <Button variant="ghost" size="sm">
          Web sources
        </Button>
        <Button size="sm">+ Add source</Button>
      </Topbar>
      <div className="flex items-center gap-2 border-b border-border/50 px-5 py-2">
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void runSearch()}
          placeholder="Search bookmarks, tags, domains…"
          className="max-w-md bg-muted/30"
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
            No bookmarks yet — import from the extension.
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
