import { useEffect, useMemo, useState } from "react"
import { motion } from "motion/react"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Topbar } from "@/components/layout"
import { getGraph, type GraphNode, type GraphEdge } from "@/lib/api"

type FilterAction = { kind: "category" | "folder"; value: string }

function layoutPositions(nodes: GraphNode[]) {
  const bookmarks = nodes.filter((n) => n.type === "bookmark")
  const others = nodes.filter((n) => n.type !== "bookmark")
  const pos: Record<string, { x: number; y: number }> = {}
  const cx = 500
  const cy = 380
  const inner = 140
  const outer = 300
  bookmarks.forEach((n, i) => {
    const a = (2 * Math.PI * i) / Math.max(bookmarks.length, 1)
    pos[n.id] = { x: cx + inner * Math.cos(a), y: cy + inner * Math.sin(a) }
  })
  others.forEach((n, i) => {
    const a = (2 * Math.PI * i) / Math.max(others.length, 1)
    pos[n.id] = { x: cx + outer * Math.cos(a), y: cy + outer * Math.sin(a) }
  })
  return pos
}

const TYPE_COLOR: Record<string, string> = {
  bookmark: "#00d992",
  category: "#febc2e",
  folder: "#5b8def",
}

export function GraphView({
  onFilter,
}: {
  onFilter: (a: FilterAction) => void
}) {
  const [nodes, setNodes] = useState<GraphNode[]>([])
  const [edges, setEdges] = useState<GraphEdge[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    getGraph()
      .then((g) => {
        setNodes(g.nodes)
        setEdges(g.edges)
      })
      .catch(() => {
        setNodes([])
        setEdges([])
      })
      .finally(() => setLoading(false))
  }, [])

  const pos = useMemo(() => layoutPositions(nodes), [nodes])

  return (
    <>
      <Topbar title="Graph">
        <span className="text-xs text-muted-foreground">
          {nodes.length} nodes · {edges.length} edges
        </span>
      </Topbar>
      <ScrollArea className="flex-1">
        {loading ? (
          <p className="p-8 text-sm text-muted-foreground">Loading graph…</p>
        ) : nodes.length === 0 ? (
          <div className="mx-auto max-w-md p-8 text-center">
            <div className="rounded-lg border border-border/80 bg-card/60 p-6 shadow-md">
              <div className="mb-2 text-sm font-semibold text-foreground">No graph yet</div>
              <p className="text-xs text-muted-foreground leading-relaxed">
                Add tagged bookmarks to see the knowledge graph. Click a tag or folder node to filter the library.
              </p>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-center p-4">
            <svg width={1000} height={760} viewBox="0 0 1000 760" className="max-w-full">
              {edges.map((e, i) => {
                const s = pos[e.source]
                const t = pos[e.target]
                if (!s || !t) return null
                return (
                  <line
                    key={i}
                    x1={s.x}
                    y1={s.y}
                    x2={t.x}
                    y2={t.y}
                    stroke="#2a2a2a"
                    strokeWidth={1}
                    strokeDasharray={e.type === "hierarchy" ? "3 3" : undefined}
                  />
                )
              })}
              {nodes.map((n) => {
                const p = pos[n.id]
                if (!p) return null
                const r = n.type === "bookmark" ? 7 : 6 + Math.min(n.size, 8)
                const color = TYPE_COLOR[n.type] ?? "#888"
                return (
                  <motion.g
                    key={n.id}
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: 0.3 }}
                    className="cursor-pointer"
                  >
                    {n.type === "bookmark" ? (
                      <circle cx={p.x} cy={p.y} r={r} fill={color} stroke="#050507" strokeWidth={1.5} />
                    ) : (
                      <circle
                        cx={p.x}
                        cy={p.y}
                        r={r}
                        fill="none"
                        stroke={color}
                        strokeWidth={1.5}
                        onClick={() => onFilter({ kind: n.type === "category" ? "category" : "folder", value: n.label })}
                      />
                    )}
                    <text
                      x={p.x}
                      y={p.y + r + 12}
                      textAnchor="middle"
                      fontSize={10}
                      fill="#a1a1aa"
                      onClick={() =>
                        n.type !== "bookmark" &&
                        onFilter({ kind: n.type === "category" ? "category" : "folder", value: n.label })
                      }
                      style={{ cursor: n.type !== "bookmark" ? "pointer" : "default" }}
                    >
                      {n.label.length > 22 ? n.label.slice(0, 21) + "…" : n.label}
                    </text>
                  </motion.g>
                )
              })}
            </svg>
          </div>
        )}
      </ScrollArea>
    </>
  )
}
