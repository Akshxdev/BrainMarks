import { useEffect, useMemo, useRef, useState } from "react"
import { motion } from "motion/react"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Topbar } from "@/components/layout"
import { getGraph, type GraphNode, type GraphEdge } from "@/lib/api"

type FilterAction = { kind: "category" | "folder"; value: string }

// Sunflower/disc packing: distributes N points with ~even spacing across a disc
// whose radius grows like sqrt(N). Unlike a fixed-radius ring this keeps node
// spacing roughly constant no matter how many bookmarks exist — a 900-bookmark
// library no longer collapses into an unreadable blob (#358).
function layoutPositions(nodes: GraphNode[]) {
  const bookmarks = nodes.filter((n) => n.type === "bookmark")
  const others = nodes.filter((n) => n.type !== "bookmark")
  const pos: Record<string, { x: number; y: number }> = {}
  const cx = 0
  const cy = 0
  const golden = Math.PI * (3 - Math.sqrt(5)) // ≈ 2.39996323, the golden angle
  bookmarks.forEach((n, i) => {
    const radius = Math.sqrt(i + 0.5) * 26
    const a = golden * i
    pos[n.id] = { x: cx + radius * Math.cos(a), y: cy + radius * Math.sin(a) }
  })
  const outer = Math.max(150, Math.sqrt(Math.max(bookmarks.length, 1)) * 26 + 130)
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
  // Pan/zoom view (#358): large graphs need navigation since the disc grows
  // with sqrt(bookmarks).
  const [scale, setScale] = useState(1)
  const [tx, setTx] = useState(0)
  const [ty, setTy] = useState(0)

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

  // Fit the graph's disc to the viewport on load: radius ∝ sqrt(N) so compute
  // it the same way layoutPositions does.
  const maxRadius = Math.sqrt(Math.max(nodes.filter((n) => n.type === "bookmark").length, 1)) * 26 + 130
  useEffect(() => {
    if (nodes.length === 0) return
    const fit = Math.min(1, 340 / maxRadius)
    setScale(fit)
    setTx(0)
    setTy(0)
  }, [nodes.length, maxRadius])

  const dragRef = useRef<{ startX: number; startY: number; origTx: number; origTy: number } | null>(null)
  const svgRef = useRef<SVGSVGElement | null>(null)

  // Wheel-zoom with a NON-PASSIVE native listener: React attaches wheel as
  // passive (so preventDefault throws + page scrolls), but native addEventListener
  // with {passive:false} lets us block scroll AND zoom cleanly (#358).
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const onWheel = (e: WheelEvent) => {
      e.preventDefault()
      setScale((s) => Math.min(6, Math.max(0.2, s * (e.deltaY < 0 ? 1.12 : 0.89))))
    }
    svg.addEventListener("wheel", onWheel, { passive: false })
    return () => svg.removeEventListener("wheel", onWheel)
  }, [nodes.length > 0])

  return (
    <>
      <Topbar title="Graph">
        <span className="text-xs text-muted-foreground">
          {nodes.length} nodes · {edges.length} edges · scroll to zoom · drag to pan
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
          <div className="flex items-center justify-center p-4 overscroll-none">
            <svg
              ref={svgRef}
              width={720}
              height={680}
              viewBox="-400 -360 800 720"
              className="max-w-full touch-none select-none"
              onPointerDown={(e) => {
                if (e.button !== 0) return
                dragRef.current = { startX: e.clientX, startY: e.clientY, origTx: tx, origTy: ty }
                ;(e.currentTarget as SVGSVGElement).setPointerCapture(e.pointerId)
              }}
              onPointerMove={(e) => {
                const d = dragRef.current
                if (!d) return
                setTx(d.origTx + (e.clientX - d.startX) / scale)
                setTy(d.origTy + (e.clientY - d.startY) / scale)
              }}
              onPointerUp={() => { dragRef.current = null }}
              onPointerCancel={() => { dragRef.current = null }}
            >
              <g transform={`translate(${tx},${ty}) scale(${scale})`}>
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
                    style={{ pointerEvents: "none" }}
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
                      <circle cx={p.x} cy={p.y} r={r} fill={color} stroke="#050507" strokeWidth={1.5}>
                        <title>{n.label}</title>
                      </circle>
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
                    {/* #358: bookmark labels only render when zoomed in — at fit
                        zoom hundreds of overlapping labels are unreadable noise.
                        Hover a dot for its title; zoom to ~140% to see labels. */}
                    {n.type === "bookmark" ? (
                      scale >= 1.4 ? (
                        <text
                          x={p.x}
                          y={p.y + r + 12}
                          textAnchor="middle"
                          fontSize={10}
                          fill="#a1a1aa"
                          style={{ pointerEvents: "none" }}
                        >
                          {n.label.length > 22 ? n.label.slice(0, 21) + "…" : n.label}
                        </text>
                      ) : null
                    ) : (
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
                    )}
                  </motion.g>
                )
              })}
              </g>
            </svg>
          </div>
        )}
      </ScrollArea>
    </>
  )
}
