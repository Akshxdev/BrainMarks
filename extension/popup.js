const DEFAULT_API_BASE = "http://127.0.0.1:8008";

// Resolve the backend URL from storage, falling back to the default. Lets users
// point the extension at a server running on a non-default port
// (e.g. `brainmarks start --port 9000`) without editing source (#257).
function getApiBase() {
  return new Promise((resolve) => {
    if (chrome.storage && chrome.storage.local) {
      chrome.storage.local.get(["backend_url"], (res) => {
        resolve(res.backend_url || DEFAULT_API_BASE);
      });
    } else {
      resolve(DEFAULT_API_BASE);
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  const statusDot = document.getElementById("status-dot");
  const statusText = document.getElementById("status-text");
  const indexedCountLabel = document.getElementById("indexed-count-label");
  const syncToggle = document.getElementById("sync-toggle");
  const syncStatusLabel = document.getElementById("sync-status-label");
  const optinBanner = document.getElementById("optin-banner");
  const installGuide = document.getElementById("install-guide");
  const backendUrlInput = document.getElementById("backend-url");
  const btnSaveBackend = document.getElementById("btn-save-backend");

  let API_BASE = DEFAULT_API_BASE;

  // Show the correct uv installer line for this OS (Unix: curl | sh; Windows: irm | iex).
  function showInstallGuide() {
    const isWindows = /Win/i.test(navigator.userAgent);
    document.getElementById("install-uv-unix").style.display = isWindows ? "none" : "block";
    document.getElementById("install-uv-win").style.display = isWindows ? "block" : "none";
    installGuide.style.display = "block";
  }

  const btnSaveCurrent = document.getElementById("btn-save-current");
  const btnFullImport = document.getElementById("btn-full-import");
  const btnToggleTree = document.getElementById("btn-toggle-tree");

  const progressWrapper = document.getElementById("progress-wrapper");
  const progressLabel = document.getElementById("progress-label");
  const progressCount = document.getElementById("progress-count");
  const progressBar = document.getElementById("progress-bar");

  const treeCard = document.getElementById("tree-card");
  const treeContainer = document.getElementById("tree-container");
  const btnCancelTree = document.getElementById("btn-cancel-tree");
  const btnImportSelected = document.getElementById("btn-import-selected");
  const selectAllBtn = document.getElementById("select-all");
  const selectNoneBtn = document.getElementById("select-none");

  // Load sync toggle preference (default = OFF, sync_enabled === true required)
  function updateSyncUI(enabled) {
    syncToggle.checked = enabled;
    syncStatusLabel.textContent = enabled ? "Auto-sync: ON" : "Auto-sync: OFF";
    syncStatusLabel.style.color = enabled ? "var(--accent-emerald)" : "var(--text-tertiary)";
    optinBanner.style.display = enabled ? "none" : "block";
  }

  if (chrome.storage && chrome.storage.local) {
    chrome.storage.local.get(["sync_enabled"], (res) => {
      updateSyncUI(res.sync_enabled === true);
    });

    syncToggle.addEventListener("change", () => {
      const isEnabled = syncToggle.checked;
      chrome.storage.local.set({ sync_enabled: isEnabled }, () => {
        updateSyncUI(isEnabled);
      });
    });

    // Backend URL setting (port may differ from the default via the CLI).
    chrome.storage.local.get(["backend_url"], (res) => {
      API_BASE = res.backend_url || DEFAULT_API_BASE;
      if (backendUrlInput) backendUrlInput.value = API_BASE;
    });
  } else {
    updateSyncUI(false);
  }

  if (btnSaveBackend && backendUrlInput) {
    btnSaveBackend.addEventListener("click", async () => {
      let url = (backendUrlInput.value || "").trim().replace(/\/+$/, "");
      if (!url) url = DEFAULT_API_BASE;
      if (!/^https?:\/\//.test(url)) url = `http://${url}`;
      API_BASE = url;
      chrome.storage.local.set({ backend_url: url }, async () => {
        await checkBackend();
        statusText.textContent = "Backend re-checked";
      });
    });
  }

  // Check Backend Health & Bookmark Count
  async function checkBackend() {
    try {
      const hRes = await fetch(`${API_BASE}/health`);
      if (!hRes.ok) throw new Error();
      statusDot.textContent = "●";
      statusDot.className = "pill green";
      statusText.textContent = "Backend online";

      const bRes = await fetch(`${API_BASE}/api/admin/index-stats`);
      if (bRes.ok) {
        const stats = await bRes.json();
        // #356: show the LIVE indexed-bookmark count so 'Delete index' has
        // visible effect. Total bookmarks are secondary.
        indexedCountLabel.textContent = `${stats.indexed ?? stats.total ?? 0} indexed`;
        if (stats.total != null) {
          indexedCountLabel.title = `${stats.total} bookmarks total`;
        }
      }
    } catch {
      statusDot.textContent = "●";
      statusDot.className = "pill red";
      statusText.textContent = "Backend offline";
      showInstallGuide();
    }
  }

  await checkBackend();

  // 1. Save Current Active Tab
  btnSaveCurrent.addEventListener("click", async () => {
    btnSaveCurrent.disabled = true;
    btnSaveCurrent.textContent = "Saving…";

    try {
      if (chrome.tabs && chrome.tabs.query) {
        const [activeTab] = await chrome.tabs.query({ active: true, currentWindow: true });
        if (activeTab && activeTab.url) {
          const res = await fetch(`${API_BASE}/api/bookmarks`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              url: activeTab.url,
              title: activeTab.title || activeTab.url
            })
          });
          if (res.ok) {
            btnSaveCurrent.textContent = "Saved!";
            await checkBackend();
          } else {
            btnSaveCurrent.textContent = "Failed to save";
          }
        }
      } else {
        btnSaveCurrent.textContent = "Saved (preview mode)";
      }
    } catch (e) {
      btnSaveCurrent.textContent = "Error saving";
    }

    setTimeout(() => {
      btnSaveCurrent.disabled = false;
      btnSaveCurrent.textContent = "Save current page";
    }, 2000);
  });

  // #355: if an import is already running in the background worker, surface it
  // immediately instead of showing a plain "One-click import" button. The popup
  // otherwise has no way to see or control an in-flight import.
  function pollIfRunning() {
    if (!chrome.runtime || !chrome.runtime.sendMessage) return;
    chrome.runtime.sendMessage({ type: "GET_IMPORT_STATE" }, (state) => {
      if (!state) return;
      if (state.running || state.paused) {
        if (state.epoch != null) myEpoch = state.epoch; // #354: bind to the running import
        showImportProgress(state);
        pollImportProgress();
      } else if (state.error) {
        showImportProgress(state);
      }
    });
  }
  pollIfRunning();

  // Full import: run in the background service worker (survives popup close,
  // #259) and poll its progress from storage. The popup only shows progress.
  // #354: the popup only treats a non-running state as "complete" when it belongs
  // to the import it started (matching epoch). Stale states from a previous
  // import — which the first poll can read before the worker marks running:true —
  // are ignored so it never flashes "Import complete! 0 imported".
  let myEpoch = 0;

  function showImportProgress(state) {
    progressWrapper.style.display = "block";
    const ctrls = document.getElementById("import-controls");
    const btnPause = document.getElementById("btn-pause-import");
    const btnResume = document.getElementById("btn-resume-import");
    const btnStop = document.getElementById("btn-stop-import");
    const isMyImport = state.epoch != null && myEpoch > 0 && state.epoch === myEpoch;
    if (state.running || state.paused) {
      myEpoch = state.epoch ?? myEpoch;
      // #341: show stop/pause controls while an import is active.
      if (ctrls) ctrls.style.display = "flex";
      if (btnPause) btnPause.style.display = state.paused ? "none" : "block";
      if (btnResume) btnResume.style.display = state.paused ? "block" : "none";
      const pct = state.total > 0 ? Math.min(100, Math.round((state.done / state.total) * 100)) : 0;
      progressCount.textContent = state.total > 0 ? `${state.done} / ${state.total}` : "Starting…";
      progressBar.style.width = `${pct}%`;
      progressLabel.textContent = state.paused ? "Import paused" : (state.total > 0 ? "Importing bookmarks…" : "Counting bookmarks…");
    } else if (state.error) {
      if (ctrls) ctrls.style.display = "none";
      progressLabel.textContent = "Import failed";
      progressCount.textContent = state.error;
    } else if (!isMyImport) {
      // Not the import we started (or epoch unknown yet) — keep "Starting…"
      // instead of flashing the stale completed state (#354).
      progressCount.textContent = "Starting…";
      progressLabel.textContent = "Starting import…";
    } else {
      if (ctrls) ctrls.style.display = "none";
      progressLabel.textContent = "Import complete!";
      progressCount.textContent =
        state.already > 0
          ? `${state.imported ?? state.done} imported • ${state.already} already have`
          : `${state.imported ?? state.done} imported`;
      progressBar.style.width = "100%";
      checkBackend();
      setTimeout(() => { progressWrapper.style.display = "none"; }, 2500);
    }
  }

  function pollImportProgress() {
    if (chrome.runtime && chrome.runtime.sendMessage) {
      chrome.runtime.sendMessage({ type: "GET_IMPORT_STATE" }, (state) => {
        if (state) {
          showImportProgress(state);
          if (state.running || state.paused) setTimeout(pollImportProgress, 1000);
        }
      });
    }
  }

  async function startBackgroundImport(labelText = "Importing bookmarks…") {
    progressLabel.textContent = labelText;
    progressCount.textContent = "Counting…";
    progressBar.style.width = "0%";
    progressWrapper.style.display = "block";
    if (chrome.runtime && chrome.runtime.sendMessage) {
      // Poll only AFTER the ack so the first poll reads this import's state with
      // its epoch — never a stale state from a previous import (#354).
      chrome.runtime.sendMessage({ type: "START_FULL_IMPORT" }, (res) => {
        if (!res || !res.ok) {
          progressLabel.textContent = "Failed to start import";
        } else if (res.epoch != null) {
          myEpoch = res.epoch; // #354: bind this popup to the import we just started
          pollImportProgress();
        }
      });
    } else {
      // Preview/no-extension fallback: small demo set inline.
      const demoItems = [
        { url: "https://fastapi.tiangolo.com", title: "FastAPI Documentation", folder_path: "Bookmarks bar/Tools" },
        { url: "https://python.org", title: "Python Software Foundation", folder_path: "Bookmarks bar/Python" },
        { url: "https://langchain.com", title: "LangChain", folder_path: "Bookmarks bar/AI research" }
      ];
      runInlineDemoImport(demoItems);
    }
  }

  async function runInlineDemoImport(items) {
    let done = 0;
    for (const item of items) {
      try {
        await fetch(`${API_BASE}/api/bookmarks`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(item)
        });
      } catch (err) { console.error("Demo import error:", err); }
      done += 1;
      progressCount.textContent = `${done} / ${items.length}`;
      progressBar.style.width = `${Math.round((done / items.length) * 100)}%`;
    }
    progressLabel.textContent = "Import complete!";
    checkBackend();
    setTimeout(() => { progressWrapper.style.display = "none"; }, 2500);
  }

  // 2. One-Click Full Import — runs in the background worker (survives popup
  //    close, #259); the popup only reports progress.
  btnFullImport.addEventListener("click", async () => {
    btnFullImport.disabled = true;
    await startBackgroundImport("Full import in progress…");
    btnFullImport.disabled = false;
  });

  // 3. Selective Tree Picker Render & Import
  function buildTreeUI(nodes, container, depth = 0, parentPath = "") {
    for (const node of nodes) {
      if (!node.children && !node.url) continue;

      const currentPath = node.children
        ? (parentPath ? `${parentPath}/${node.title || "Folder"}` : (node.title && node.id !== "0" ? node.title : ""))
        : parentPath;

      const row = document.createElement("div");
      row.className = "node" + (depth === 1 ? " indent" : depth > 1 ? " indent-2" : "");

      const chk = document.createElement("input");
      chk.type = "checkbox";
      chk.checked = true;
      chk.dataset.id = node.id;
      if (node.url) chk.dataset.url = node.url;
      if (node.title) chk.dataset.title = node.title;
      chk.dataset.folderPath = currentPath;

      const label = document.createElement("span");
      if (node.children) {
        label.className = "folder";
        label.textContent = `📁 ${node.title || "Folder"}`;
      } else {
        label.textContent = node.title || node.url;
      }

      row.appendChild(chk);
      row.appendChild(label);
      container.appendChild(row);

      chk.addEventListener("change", () => {
        if (node.children) {
          const childInputs = row.querySelectorAll("input[type='checkbox']");
          childInputs.forEach((c) => (c.checked = chk.checked));
        }
      });

      if (node.children && node.children.length) {
        buildTreeUI(node.children, container, depth + 1, currentPath);
      }
    }
  }

  btnToggleTree.addEventListener("click", () => {
    if (treeCard.style.display === "none") {
      treeCard.style.display = "block";
      treeContainer.innerHTML = "";

      if (chrome.bookmarks && chrome.bookmarks.getTree) {
        chrome.bookmarks.getTree((tree) => {
          buildTreeUI(tree[0]?.children || tree, treeContainer, 0, "");
        });
      } else {
        const mockTree = [
          {
            id: "1", title: "Bookmarks Bar", children: [
              { id: "11", title: "Python", url: "https://python.org" },
              { id: "12", title: "AI Docs", url: "https://langchain.com" }
            ]
          },
          { id: "2", title: "Other Bookmarks", children: [{ id: "21", title: "FastAPI", url: "https://fastapi.tiangolo.com" }] }
        ];
        buildTreeUI(mockTree, treeContainer, 0, "");
      }
    } else {
      treeCard.style.display = "none";
    }
  });

  btnCancelTree.addEventListener("click", () => {
    treeCard.style.display = "none";
  });

  const btnOpenSidepanel = document.getElementById("btn-open-sidepanel");
  btnOpenSidepanel.addEventListener("click", () => {
    // Ask the service worker to open the side panel (requires a user gesture).
    chrome.runtime.sendMessage({ type: "OPEN_SIDE_PANEL" }, (res) => {
      if (res && res.ok) window.close();
      else if (res && res.error) console.error("[BrainMarks] open side panel:", res.error);
    });
  });

  selectAllBtn.addEventListener("click", (e) => {
    e.preventDefault();
    treeContainer.querySelectorAll("input[type='checkbox']").forEach((c) => (c.checked = true));
  });

  selectNoneBtn.addEventListener("click", (e) => {
    e.preventDefault();
    treeContainer.querySelectorAll("input[type='checkbox']").forEach((c) => (c.checked = false));
  });

  // #341: import controls — pause / resume / stop / delete index.
  const btnPauseImport = document.getElementById("btn-pause-import");
  const btnResumeImport = document.getElementById("btn-resume-import");
  const btnStopImport = document.getElementById("btn-stop-import");
  const btnDeleteIndex = document.getElementById("btn-delete-index");
  if (btnPauseImport) btnPauseImport.addEventListener("click", () => {
    if (chrome.runtime) chrome.runtime.sendMessage({ type: "PAUSE_IMPORT" });
  });
  if (btnResumeImport) btnResumeImport.addEventListener("click", () => {
    if (chrome.runtime) chrome.runtime.sendMessage({ type: "RESUME_IMPORT" });
    pollImportProgress();
  });
  if (btnStopImport) btnStopImport.addEventListener("click", () => {
    if (chrome.runtime) chrome.runtime.sendMessage({ type: "STOP_IMPORT" });
    progressWrapper.style.display = "none";
  });
  if (btnDeleteIndex) btnDeleteIndex.addEventListener("click", (e) => {
    e.preventDefault();
    if (!window.confirm("Delete the local index? This clears all embedded vectors (bookmarks stay in the library). You can Re-index later.")) return;
    if (chrome.runtime) {
      chrome.runtime.sendMessage({ type: "DELETE_INDEX" }, (res) => {
        if (res && res.ok) checkBackend();
      });
    }
  });

  btnImportSelected.addEventListener("click", async () => {
    const checkedBoxes = Array.from(treeContainer.querySelectorAll("input[type='checkbox']:checked"));
    const selectedItems = [];

    checkedBoxes.forEach((chk) => {
      if (chk.dataset.url) {
        selectedItems.push({
          url: chk.dataset.url,
          title: chk.dataset.title || chk.dataset.url,
          folder_path: chk.dataset.folderPath || ""
        });
      }
    });

    treeCard.style.display = "none";
    progressLabel.textContent = "Importing selected bookmarks…";
    progressCount.textContent = `0 / ${selectedItems.length}`;
    progressBar.style.width = "0%";
    progressWrapper.style.display = "block";
    if (chrome.runtime && chrome.runtime.sendMessage) {
      chrome.runtime.sendMessage({ type: "START_IMPORT_ITEMS", items: selectedItems }, (res) => {
        if (res && res.epoch != null) myEpoch = res.epoch; // #354: bind to this import
        pollImportProgress();
      });
    } else {
      await runInlineDemoImport(selectedItems);
    }
  });

  // Open Admin Link Handler (Spec §9)
  document.getElementById("btn-open-admin")?.addEventListener("click", (e) => {
    e.preventDefault();
    const adminUrl = `${API_BASE}/#/admin`;
    if (chrome.tabs && chrome.tabs.create) {
      chrome.tabs.create({ url: adminUrl });
    } else {
      window.open(adminUrl, "_blank");
    }
  });

  // Footer "Webapp →" link follows the configured backend URL.
  document.getElementById("btn-open-webapp")?.addEventListener("click", (e) => {
    e.preventDefault();
    const webUrl = `${API_BASE}/`;
    if (chrome.tabs && chrome.tabs.create) {
      chrome.tabs.create({ url: webUrl });
    } else {
      window.open(webUrl, "_blank");
    }
  });
});
