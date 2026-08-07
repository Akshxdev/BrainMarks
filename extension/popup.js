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

      const bRes = await fetch(`${API_BASE}/api/bookmarks?limit=10000`);
      if (bRes.ok) {
        const bookmarks = await bRes.json();
        indexedCountLabel.textContent = `${bookmarks.length} bookmarks indexed`;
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

  // Batch import helper with animated progress
  async function runBatchImport(items, labelText = "Importing bookmarks…") {
    if (!items.length) return;

    progressWrapper.style.display = "block";
    progressLabel.textContent = labelText;
    progressCount.textContent = `0 / ${items.length}`;
    progressBar.style.width = "0%";

    const CHUNK_SIZE = 10;
    let completed = 0;

    for (let i = 0; i < items.length; i += CHUNK_SIZE) {
      const chunk = items.slice(i, i + CHUNK_SIZE);
      try {
        await fetch(`${API_BASE}/api/bookmarks/batch`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ items: chunk })
        });
      } catch (err) {
        console.error("Batch import error:", err);
      }

      completed += chunk.length;
      const pct = Math.min(100, Math.round((completed / items.length) * 100));
      progressCount.textContent = `${completed} / ${items.length}`;
      progressBar.style.width = `${pct}%`;
    }

    progressLabel.textContent = "Import complete!";
    await checkBackend();
    setTimeout(() => {
      progressWrapper.style.display = "none";
    }, 2500);
  }

  // Flatten Chrome bookmark tree nodes with folder_path
  function extractUrlItems(nodes) {
    const items = [];
    function traverse(list, currentPath = "") {
      for (const node of list) {
        const nextPath = node.children
          ? (currentPath ? `${currentPath}/${node.title || "Folder"}` : (node.title && node.id !== "0" ? node.title : ""))
          : currentPath;

        if (node.url) {
          items.push({
            url: node.url,
            title: node.title || node.url,
            folder_path: currentPath
          });
        }
        if (node.children) {
          traverse(node.children, nextPath);
        }
      }
    }
    traverse(nodes);
    return items;
  }

  // 2. One-Click Full Import
  btnFullImport.addEventListener("click", async () => {
    btnFullImport.disabled = true;
    if (chrome.bookmarks && chrome.bookmarks.getTree) {
      chrome.bookmarks.getTree(async (tree) => {
        const urlItems = extractUrlItems(tree);
        await runBatchImport(urlItems, "Full import in progress…");
        btnFullImport.disabled = false;
      });
    } else {
      const demoItems = [
        { url: "https://fastapi.tiangolo.com", title: "FastAPI Documentation", folder_path: "Bookmarks bar/Tools" },
        { url: "https://python.org", title: "Python Software Foundation", folder_path: "Bookmarks bar/Python" },
        { url: "https://langchain.com", title: "LangChain", folder_path: "Bookmarks bar/AI research" }
      ];
      await runBatchImport(demoItems, "Full import demo…");
      btnFullImport.disabled = false;
    }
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

  selectAllBtn.addEventListener("click", (e) => {
    e.preventDefault();
    treeContainer.querySelectorAll("input[type='checkbox']").forEach((c) => (c.checked = true));
  });

  selectNoneBtn.addEventListener("click", (e) => {
    e.preventDefault();
    treeContainer.querySelectorAll("input[type='checkbox']").forEach((c) => (c.checked = false));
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
    await runBatchImport(selectedItems, "Importing selected bookmarks…");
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
