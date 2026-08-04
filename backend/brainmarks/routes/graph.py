from fastapi import APIRouter, Request, HTTPException

router = APIRouter(prefix="/api/graph", tags=["graph"])

MAX_BOOKMARK_NODES = 200  # ponytail: cap rendered nodes; large corpora degrade gracefully


@router.get("", response_model=dict)
async def graph_data(request: Request):
    """Graph data (P2-H2): bookmark, tag and folder nodes + membership/hierarchy edges."""
    sqlite_store = getattr(request.app.state, "sqlite_store", None)
    if not sqlite_store:
        raise HTTPException(status_code=500, detail="Database store not initialized")

    bookmarks = await sqlite_store.list_bookmarks(limit=10000)
    bookmarks = [b for b in bookmarks if b.get("status") in ("active", "ok")][:MAX_BOOKMARK_NODES]

    nodes: list = []
    edges: list = []
    tag_nodes: dict = {}
    folder_nodes: dict = {}

    def _tag_node(tag: str) -> str:
        nid = f"tag:{tag}"
        if nid not in tag_nodes:
            tag_nodes[nid] = {"id": nid, "label": tag, "type": "tag", "size": 0}
        tag_nodes[nid]["size"] += 1
        return nid

    def _folder_node(folder: str) -> str:
        nid = f"folder:{folder}"
        if nid not in folder_nodes:
            folder_nodes[nid] = {"id": nid, "label": folder.rsplit("/", 1)[-1], "type": "folder", "size": 0}
        folder_nodes[nid]["size"] += 1
        # hierarchy edge to parent folder
        parent = folder.rsplit("/", 1)[0] if "/" in folder else ""
        if parent:
            parent_id = _folder_node(parent)
            if not any(e["source"] == parent_id and e["target"] == nid for e in edges):
                edges.append({"source": parent_id, "target": nid, "type": "hierarchy"})
        return nid

    for bm in bookmarks:
        nid = f"bm:{bm['id']}"
        nodes.append({
            "id": nid,
            "label": (bm.get("title") or bm.get("url") or "untitled"),
            "type": "bookmark",
            "size": 1,
            "bookmark_id": bm["id"],
        })
        for tag in bm.get("tags") or []:
            edges.append({"source": nid, "target": _tag_node(tag), "type": "has_tag"})
        folder = bm.get("folder_path")
        if folder:
            edges.append({"source": nid, "target": _folder_node(folder), "type": "in_folder"})

    nodes += list(tag_nodes.values())
    nodes += list(folder_nodes.values())
    return {
        "count": {"nodes": len(nodes), "edges": len(edges)},
        "nodes": nodes,
        "edges": edges,
    }
