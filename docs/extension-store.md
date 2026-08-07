# Browser Extension — Store Listing (Chrome Web Store)

Shipping target: **Chrome Web Store** (covers Chrome, Edge, Brave, Opera). Firefox
AMO deferred — FF lacks the `chrome.sidePanel` API used by the side-panel chat.

## Package

```bash
./scripts/package_extension.sh   # → dist/brainmarks-extension-<version>.zip
```

Load-unpacked source lives in `extension/`; the zip is the CWS upload artifact.

## Listing fields

**Name:** BrainMarks

**Summary (132 chars max):**
> Local-first AI bookmark search & chat. Import your browser bookmarks into a private, on-device knowledge base you can ask questions about.

**Full description:**
> BrainMarks turns your browser bookmarks into a private, local-first knowledge base you can actually ask questions about — grounded in your saved pages, with privacy as a design principle.
>
> **Import your bookmarks:** one-click full import or a selective folder tree picker. Save any current page with one click.
>
> **Ask your library:** the side panel chats with your bookmarks using natural language, grounded in your saved pages with linked citations — no cloud, no account.
>
> **Auto-sync (opt-in):** keep your index in sync as you add, move, or remove bookmarks. Sync is OFF by default — you decide when to enable it.
>
> **Works with the BrainMarks backend:** the extension connects to the BrainMarks server on your machine (install via `uv tool install brainmarks-agent`). It reads, searches, and chats with the local index; the popup shows a guided setup if the backend isn't running.
>
> Privacy-first: no telemetry, no accounts. Data stays on your device by default, with local models (Ollama) or your own provider — you choose.

**Category:** Productivity · **Single purpose:** bookmark search & management

## Permissions justification

| Permission | Why |
|---|---|
| `bookmarks` | Read the bookmark tree for import/sync, watch for changes |
| `storage` | Persist the opt-in sync toggle + side-panel thread id |
| `activeTab` | Save the current page from the toolbar popup |
| `sidePanel` | Host the side-panel chat surface |
| `scripting` | (reserved; page interactions if deep-fetch is enabled later) |
| host `127.0.0.1:8008` / `localhost:8008` | Talk to the local BrainMarks backend only |

## Screenshot checklist (1280×800 or 640×400)

1. Popup — sync toggle + bookmark count + import buttons
2. Side panel — a chat answer with markdown + cited source links
3. Side panel — a cached answer with the ⚡ badge
4. Side panel — an approval prompt (Allow/Deny) for a mutating tool
5. Popup — the offline install guide (backend not running)

## Before submitting

- [ ] Re-run `./scripts/package_extension.sh`
- [ ] Icons: 16/48/128 present (generated)
- [ ] Version bumped in `extension/manifest.json` on each release
- [ ] Privacy check: no remote code, no analytics, host permissions localhost-only
- [ ] Test: Load unpacked → popup status online → import → side-panel chat + approval
