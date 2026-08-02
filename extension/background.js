// BrainMarks Extension Service Worker — Opt-in Background Sync Watcher

const API_BASE = "http://127.0.0.1:8008";

async function isSyncEnabled() {
  return new Promise((resolve) => {
    chrome.storage.local.get(["sync_enabled"], (res) => {
      resolve(res.sync_enabled !== false);
    });
  });
}

// 1. On Bookmark Created
chrome.bookmarks.onCreated.addListener(async (id, bookmark) => {
  if (!await isSyncEnabled()) return;
  if (!bookmark.url) return; // Ignore folders

  try {
    await fetch(`${API_BASE}/api/bookmarks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: bookmark.url,
        title: bookmark.title || bookmark.url
      })
    });
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync created bookmark:", err);
  }
});

// 2. On Bookmark Changed
chrome.bookmarks.onChanged.addListener(async (id, changeInfo) => {
  if (!await isSyncEnabled()) return;
  if (!changeInfo.url) return;

  try {
    await fetch(`${API_BASE}/api/bookmarks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: changeInfo.url,
        title: changeInfo.title || changeInfo.url
      })
    });
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync changed bookmark:", err);
  }
});

// 3. On Bookmark Removed
chrome.bookmarks.onRemoved.addListener(async (id, removeInfo) => {
  if (!await isSyncEnabled()) return;
  const nodeUrl = removeInfo.node?.url;
  if (!nodeUrl) return;

  try {
    await fetch(`${API_BASE}/api/bookmarks/by-url`, {
      method: "DELETE",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: nodeUrl })
    });
  } catch (err) {
    console.error("[BrainMarks Sync] Failed to sync deleted bookmark:", err);
  }
});
