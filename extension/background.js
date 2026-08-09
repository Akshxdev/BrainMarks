// BrainMarks Extension Service Worker — Opt-in Background Sync & Folder Path Watcher

const DEFAULT_API_BASE = "http://127.0.0.1:8008";

// Resolve the backend URL from storage (user-configurable port, #257).
function getApiBase() {
  return new Promise((resolve) => {
    chrome.storage.local.get(["backend_url"], (res) => {
      resolve(res.backend_url || DEFAULT_API_BASE);
    });
  });
}

// 1. Sync must be OPT-IN: Default sync_enabled to false (absent = OFF)
async function isSyncEnabled() {
  return new Promise((resolve) => {
    chrome.storage.local.get(["sync_enabled"], (res) => {
      resolve(res.sync_enabled === true);
    });
  });
}

// Helper to construct full folder path from Chrome bookmark tree
async function getFolderPath(parentId) {
  if (!parentId) return "";
  const pathParts = [];
  let currentId = parentId;

  while (currentId) {
    try {
      const [node] = await chrome.bookmarks.get(currentId);
      if (!node) break;
      if (node.title && node.id !== "0") {
        pathParts.unshift(node.title);
      }
      currentId = node.parentId;
    } catch {
      break;
    }
  }
  return pathParts.join("/");
}

// 2. On Bookmark Created
chrome.bookmarks.onCreated.addListener(async (id, bookmark) => {
  if (!await isSyncEnabled()) return;
  if (!bookmark.url) return;

  const folderPath = await getFolderPath(bookmark.parentId);

  try {
    const base = await getApiBase();
    await fetch(`${base}/api/bookmarks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: bookmark.url,
        title: bookmark.title || bookmark.url,
        folder_path: folderPath
      })
    });
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync created bookmark:", err);
  }
});

// 3. On Bookmark Changed
chrome.bookmarks.onChanged.addListener(async (id, changeInfo) => {
  if (!await isSyncEnabled()) return;
  if (!changeInfo.url) return;

  const [node] = await chrome.bookmarks.get(id);
  const folderPath = node ? await getFolderPath(node.parentId) : "";

  try {
    const base = await getApiBase();
    await fetch(`${base}/api/bookmarks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: changeInfo.url,
        title: changeInfo.title || changeInfo.url,
        folder_path: folderPath
      })
    });
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync changed bookmark:", err);
  }
});

// 4. On Bookmark Moved (folder path update WITHOUT re-indexing content)
chrome.bookmarks.onMoved.addListener(async (id, moveInfo) => {
  if (!await isSyncEnabled()) return;

  try {
    const [node] = await chrome.bookmarks.get(id);
    if (!node) return;

    const newFolderPath = await getFolderPath(moveInfo.parentId);
    const base = await getApiBase();

    if (node.url) {
      await fetch(`${base}/api/bookmarks/folder-path`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: node.url,
          folder_path: newFolderPath
        })
      });
    } else if (node.children) {
      // Recursively update descendants if a folder was moved
      async function updateDescendants(folderNode, currentPath) {
        const fullPath = currentPath ? `${currentPath}/${folderNode.title}` : folderNode.title;
        const children = await chrome.bookmarks.getChildren(folderNode.id);
        for (const child of children) {
          if (child.url) {
            await fetch(`${base}/api/bookmarks/folder-path`, {
              method: "PATCH",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                url: child.url,
                folder_path: fullPath
              })
            });
          } else {
            await updateDescendants(child, fullPath);
          }
        }
      }
      await updateDescendants(node, newFolderPath);
    }
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync moved bookmark:", err);
  }
});

// 5. On Bookmark Removed
chrome.bookmarks.onRemoved.addListener(async (id, removeInfo) => {
  if (!await isSyncEnabled()) return;
  const nodeUrl = removeInfo.node?.url;
  if (!nodeUrl) return;

  try {
    const base = await getApiBase();
    await fetch(`${base}/api/bookmarks/by-url`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: nodeUrl })
    });
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync deleted bookmark:", err);
  }
});

// 6. FULL IMPORT — runs in the background service worker so it survives the
// popup closing (#259). With ~3s ingest per bookmark, a 500-bookmark import
// takes minutes; the MV3 popup closes on focus loss and killed it mid-run.
// Progress is written to chrome.storage.local and polled by the popup.

const IMPORT_STORAGE_KEY = "import_progress";
const IMPORT_BATCH_SIZE = 10;

let _importEpoch = 0; // increments per import; lets the popup ignore stale states (#354)

async function setImportProgress(state) {
  const existing = await new Promise((r) => chrome.storage.local.get([IMPORT_STORAGE_KEY], r));
  const merged = { running: false, done: 0, total: 0, error: null, ...(existing[IMPORT_STORAGE_KEY] || {}), ...state };
  chrome.storage.local.set({ [IMPORT_STORAGE_KEY]: merged });
  return merged;
}

function flattenBookmarkTree(nodes) {
  const items = [];
  function traverse(list, currentPath = "") {
    for (const node of list) {
      const nextPath = node.children
        ? (currentPath ? `${currentPath}/${node.title || "Folder"}` : (node.title && node.id !== "0" ? node.title : ""))
        : currentPath;
      if (node.url) {
        items.push({ url: node.url, title: node.title || node.url, folder_path: currentPath });
      }
      if (node.children) traverse(node.children, nextPath);
    }
  }
  traverse(nodes);
  return items;
}

async function runFullImport() {
  await setImportProgress({ running: true, done: 0, total: 0, error: null, imported: 0, already: 0 });
  try {
    const tree = await chrome.bookmarks.getTree();
    const items = flattenBookmarkTree(tree);
    await setImportProgress({ total: items.length });
    const base = await getApiBase();

    let completed = 0;
    let imported = 0;
    let already = 0;
    for (let i = 0; i < items.length; i += IMPORT_BATCH_SIZE) {
      if (!(await _waitIfPaused())) { // cancelled mid-loop
        await setImportProgress({ running: false, done: completed, error: null });
        return;
      }
      const chunk = items.slice(i, i + IMPORT_BATCH_SIZE);
      try {
        const res = await fetch(`${base}/api/bookmarks/batch`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ items: chunk })
        });
        if (res.ok) {
          const data = await res.json();
          imported += (data.imported_count || 0);
          already += (data.already_exists_count || 0);
        }
      } catch (err) {
        console.error("[BrainMarks Sync] batch import error:", err);
      }
      completed += chunk.length;
      await setImportProgress({ done: completed, imported, already });
    }
    await setImportProgress({ running: false, done: items.length, imported, already });
  } catch (err) {
    console.error("[BrainMarks Sync] full import failed:", err);
    await setImportProgress({ running: false, error: String(err) });
  }
}

let _importPromise = null;
let _keepAliveTimer = null;
let _importCancelled = false;
let _importPaused = false;
let _importPauseResolve = null;

// Resolve while paused: returns false if cancelled, true if resumed.
async function _waitIfPaused() {
  while (_importPaused) {
    if (_importCancelled) return false;
    await new Promise((r) => { _importPauseResolve = r; });
  }
  return !_importCancelled;
}

function startKeepAlive() {
  // MV3 service workers are terminated after ~30s of inactivity. A long import
  // (minutes for 500+ bookmarks) must keep the worker alive — a periodic alarm
  // fires while the import runs so Chrome doesn't reap it mid-way (#259).
  if (_keepAliveTimer) return;
  chrome.alarms.create("import-keepalive", { periodInMinutes: 1 / 60 }); // every 1s
  chrome.alarms.onAlarm.addListener((alarm) => {
    if (alarm.name === "import-keepalive" && _importPromise) {
      // touch: no-op listener keeps the worker awake while import runs
    } else if (alarm.name === "import-keepalive") {
      chrome.alarms.clear("import-keepalive");
    }
  });
  _keepAliveTimer = true;
}

function stopKeepAlive() {
  if (_keepAliveTimer) {
    chrome.alarms.clear("import-keepalive");
    _keepAliveTimer = null;
  }
}

async function runImportItems(items) {
  await setImportProgress({ running: true, done: 0, total: items.length, error: null, imported: 0, already: 0 });
  const base = await getApiBase();
  let completed = 0;
  let imported = 0;
  let already = 0;
  for (let i = 0; i < items.length; i += IMPORT_BATCH_SIZE) {
    if (!(await _waitIfPaused())) { // cancelled mid-loop
      await setImportProgress({ running: false, done: completed, error: null });
      return;
    }
    const chunk = items.slice(i, i + IMPORT_BATCH_SIZE);
    try {
      const res = await fetch(`${base}/api/bookmarks/batch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ items: chunk })
      });
      if (res.ok) {
        const data = await res.json();
        imported += (data.imported_count || 0);
        already += (data.already_exists_count || 0);
      }
    } catch (err) {
      console.error("[BrainMarks Sync] batch import error:", err);
    }
    completed += chunk.length;
    await setImportProgress({ done: completed, imported, already });
  }
  await setImportProgress({ running: false, done: items.length, imported, already });
}

function startImport(items) {
  if (_importPromise) return _importEpoch; // already running — report current epoch
  // Reset stale flags from a previous stopped/paused import, and mark the new
  // import as running SYNCHRONOUSLY so a popup poll can never read the previous
  // completed state and flash "0 imported" (#354).
  _importCancelled = false;
  _importPaused = false;
  _importPauseResolve = null;
  _importEpoch += 1;
  const epoch = _importEpoch;
  chrome.storage.local.set({ [IMPORT_STORAGE_KEY]: { running: true, done: 0, total: 0, error: null, imported: 0, already: 0, epoch } });
  startKeepAlive();
  _importPromise = (items === null ? runFullImport() : runImportItems(items))
    .finally(() => { stopKeepAlive(); _importPromise = null; });
  return epoch;
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg && msg.type === "STOP_IMPORT") {
    // Cancel an in-progress import (#341). The loop checks the flag between batches.
    _importCancelled = true;
    _importPaused = false;
    if (_importPauseResolve) { _importPauseResolve(); _importPauseResolve = null; }
    sendResponse({ ok: true });
    return true;
  }
  if (msg && msg.type === "PAUSE_IMPORT") {
    _importPaused = true;
    sendResponse({ ok: true });
    return true;
  }
  if (msg && msg.type === "RESUME_IMPORT") {
    _importPaused = false;
    if (_importPauseResolve) { _importPauseResolve(); _importPauseResolve = null; }
    sendResponse({ ok: true });
    return true;
  }
  if (msg && msg.type === "GET_IMPORT_STATE") {
    chrome.storage.local.get([IMPORT_STORAGE_KEY], (res) => {
      const s = res[IMPORT_STORAGE_KEY] || { running: false, done: 0, total: 0, error: null };
      // epoch is only meaningful when stored; a state with no epoch is stale and
      // must NOT inherit the current _importEpoch (that would make the popup
      // treat a previous import's state as its own) (#354).
      sendResponse({ ...s, epoch: s.epoch ?? 0, paused: _importPaused, canCancel: !!_importPromise });
    });
    return true;
  }
  if (msg && msg.type === "DELETE_INDEX") {
    // Truly clear the vector index (bookmarks stay) — distinct from reindex
    // which clears then rebuilds (#350).
    getApiBase().then(async (base) => {
      try {
        const resp = await fetch(`${base}/api/admin/index/clear`, { method: "POST" });
        sendResponse({ ok: resp.status === 200 });
      } catch (e) {
        sendResponse({ ok: false, error: String(e) });
      }
    });
    return true;
  }
  if (msg && msg.type === "OPEN_SIDE_PANEL") {
    // Open the chat side panel from the popup. Chrome requires a user gesture
    // and that the call originates from the extension context; the service worker
    // qualifies. The popup message has no _sender.tab, so resolve the window.
    if (chrome.sidePanel && chrome.sidePanel.open) {
      try {
        if (msg.windowId) {
          chrome.sidePanel.open({ windowId: msg.windowId });
          sendResponse({ ok: true });
        } else {
          chrome.windows.getCurrent({}, (win) => {
            if (win && win.id != null) {
              chrome.sidePanel.open({ windowId: win.id });
              sendResponse({ ok: true });
            } else {
              sendResponse({ ok: false, error: "no window" });
            }
          });
        }
      } catch (e) {
        sendResponse({ ok: false, error: String(e) });
      }
    } else {
      sendResponse({ ok: false, error: "sidePanel API unavailable" });
    }
    return true;
  }
  if (msg && msg.type === "START_FULL_IMPORT") {
    // Respond immediately — the import runs in the background; the popup polls
    // GET_IMPORT_PROGRESS for real progress instead of waiting for completion
    // (which for 500+ bookmarks takes minutes, #259).
    try {
      const epoch = startImport(null);
      sendResponse({ ok: true, epoch });
    } catch (e) {
      sendResponse({ ok: false, error: String(e) });
    }
    return true;
  }
  if (msg && msg.type === "START_IMPORT_ITEMS") {
    try {
      const epoch = startImport(msg.items || []);
      sendResponse({ ok: true, epoch });
    } catch (e) {
      sendResponse({ ok: false, error: String(e) });
    }
    return true;
  }
  if (msg && msg.type === "GET_IMPORT_PROGRESS") {
    chrome.storage.local.get([IMPORT_STORAGE_KEY], (res) => sendResponse(res[IMPORT_STORAGE_KEY] || { running: false, done: 0, total: 0, error: null }));
    return true;
  }
  return false;
});
