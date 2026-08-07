// BrainMarks Side Panel — chat parity with the webapp chat.
// Handles the full SSE frame set: thread_id / plan / reasoning / thinking_delta
// / tool_start / tool_end / cache_hit / metrics / token / end / error.
// Renders markdown (links, headers, lists, bold, italic, code) and collects a
// SOURCES panel from cited URLs, matching the webapp's chat experience.

const DEFAULT_API_BASE = "http://127.0.0.1:8008";

// Resolve the backend URL from storage (user-configurable port, #257).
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

let currentThreadId = null;

const $ = (id) => document.getElementById(id);

document.addEventListener("DOMContentLoaded", () => {
  const chatMessages = $("chat-messages");
  const chatForm = $("chat-form");
  const chatInput = $("chat-input");
  const chatSend = $("chat-send");
  const btnNewChat = $("btn-new-chat");
  const statusStrip = $("sp-status");
  const statusText = $("sp-status-text");
  const metricsEl = $("sp-metrics");
  const cacheEl = $("sp-cache");
  const sourcesPanel = $("sources-panel");
  const sourcesList = $("sources-list");

  // Load saved thread_id from storage if any
  if (chrome.storage && chrome.storage.local) {
    chrome.storage.local.get(["sidepanel_thread_id"], (res) => {
      if (res.sidepanel_thread_id) {
        currentThreadId = res.sidepanel_thread_id;
      }
    });
  }

  function resetStatus() {
    statusStrip.hidden = true;
    statusText.textContent = "";
    metricsEl.hidden = true;
    cacheEl.hidden = true;
  }

  function setStatus(text) {
    statusText.textContent = text;
    statusStrip.hidden = false;
  }

  btnNewChat.addEventListener("click", () => {
    currentThreadId = null;
    if (chrome.storage && chrome.storage.local) {
      chrome.storage.local.remove(["sidepanel_thread_id"]);
    }
    chatMessages.innerHTML = `
      <div class="msg assistant">
        <div class="bubble">Started a new conversation session.</div>
      </div>
    `;
    sourcesPanel.hidden = true;
    sourcesList.innerHTML = "";
    resetStatus();
  });

  // --- Markdown rendering (XSS-safe: links https-only, everything else text) ---
  function renderInline(text) {
    const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^\s\)]+\))/g;
    const out = [];
    let lastIdx = 0;
    let m;
    while ((m = re.exec(text)) !== null) {
      if (m.index > lastIdx) out.push(esc(text.substring(lastIdx, m.index)));
      const tok = m[1];
      if (tok.startsWith("**")) {
        out.push(`<strong>${esc(tok.slice(2, -2))}</strong>`);
      } else if (tok.startsWith("`")) {
        out.push(`<code>${esc(tok.slice(1, -1))}</code>`);
      } else if (tok.startsWith("[")) {
        const lm = /^\[([^\]]+)\]\((https?:\/\/[^\s\)]+)\)$/.exec(tok);
        if (lm) out.push(`<a href="${lm[2]}" target="_blank" rel="noreferrer">${esc(lm[1])}</a>`);
        else out.push(esc(tok));
      } else if (tok.startsWith("*")) {
        out.push(`<em>${esc(tok.slice(1, -1))}</em>`);
      } else {
        out.push(esc(tok));
      }
      lastIdx = m.index + tok.length;
    }
    if (lastIdx < text.length) out.push(esc(text.substring(lastIdx)));
    return out.join("");
  }

  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function renderMarkdown(text) {
    const lines = text.split("\n");
    const out = [];
    let inList = null;
    let listItems = [];

    function flushList() {
      if (!inList || listItems.length === 0) return;
      const tag = inList === "ul" ? "ul" : "ol";
      out.push(`<${tag}>${listItems.map((li) => `<li>${renderInline(li)}</li>`).join("")}</${tag}>`);
      inList = null;
      listItems = [];
    }

    for (const line of lines) {
      const trimmed = line.trim();
      const h = /^(#{1,3})\s+(.*)$/.exec(trimmed);
      if (h) {
        flushList();
        const level = h[1].length;
        out.push(`<h${level}>${renderInline(h[2])}</h${level}>`);
        continue;
      }
      const ul = /^[-*]\s+(.*)$/.exec(trimmed);
      if (ul) {
        if (inList !== "ul") { flushList(); inList = "ul"; }
        listItems.push(ul[1]);
        continue;
      }
      const ol = /^\d+[.)]\s+(.*)$/.exec(trimmed);
      if (ol) {
        if (inList !== "ol") { flushList(); inList = "ol"; }
        listItems.push(ol[1]);
        continue;
      }
      flushList();
      if (trimmed === "---" || trimmed === "***" || trimmed === "___") {
        out.push("<hr>");
        continue;
      }
      if (trimmed === "") {
        out.push('<div class="md-gap"></div>');
        continue;
      }
      out.push(`<p>${renderInline(line)}</p>`);
    }
    flushList();
    return out.join("");
  }

  // Render inline Allow/Deny buttons for a mutating-tool approval request.
  function showApproval(tool, args) {
    const row = document.createElement("div");
    row.className = "approval-row";
    const label = document.createElement("span");
    label.className = "approval-label";
    label.textContent = `Approve tool: ${tool}?`;
    const allowBtn = document.createElement("button");
    allowBtn.className = "btn approval-allow";
    allowBtn.textContent = "Allow";
    const denyBtn = document.createElement("button");
    denyBtn.className = "btn approval-deny";
    denyBtn.textContent = "Deny";

    async function decide(decision) {
      allowBtn.disabled = true;
      denyBtn.disabled = true;
      label.textContent = decision === "allow" ? "Approved — continuing…" : "Denied — continuing…";
      try {
        const base = await getApiBase();
        const r = await fetch(`${base}/api/approve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ thread_id: currentThreadId, tool, args, decision }),
        });
        const res = await r.json();
        if (res.status === "executed") label.textContent = "Approved and executed.";
        else if (res.status === "denied") label.textContent = "Denied.";
        else label.textContent = "Approval sent.";
      } catch {
        label.textContent = "Approval failed — check backend.";
        allowBtn.disabled = false;
        denyBtn.disabled = false;
      }
    }

    allowBtn.addEventListener("click", () => decide("allow"));
    denyBtn.addEventListener("click", () => decide("deny"));
    row.appendChild(label);
    row.appendChild(allowBtn);
    row.appendChild(denyBtn);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendMessage(role, text, isHtml = false) {
    const msgDiv = document.createElement("div");
    msgDiv.className = `msg ${role}`;
    const bubbleDiv = document.createElement("div");
    bubbleDiv.className = "bubble";
    if (isHtml) bubbleDiv.innerHTML = text;
    else bubbleDiv.textContent = text;
    msgDiv.appendChild(bubbleDiv);
    chatMessages.appendChild(msgDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return { msgDiv, bubbleDiv };
  }

  // Collect unique https URLs from the answer into the SOURCES panel.
  function collectSources(text) {
    const urls = [...text.matchAll(/https?:\/\/[^\s)\]>]+/g)].map((m) => m[0].replace(/[.,;)]$/, ""));
    const seen = new Set();
    sourcesList.innerHTML = "";
    let added = 0;
    for (const u of urls) {
      if (seen.has(u)) continue;
      seen.add(u);
      const a = document.createElement("a");
      a.href = u;
      a.target = "_blank";
      a.rel = "noreferrer";
      try {
        const host = new URL(u).hostname.replace(/^www\./, "");
        a.textContent = host + (new URL(u).pathname !== "/" ? new URL(u).pathname : "");
      } catch {
        a.textContent = u;
      }
      sourcesList.appendChild(a);
      added++;
      if (added >= 5) break;
    }
    sourcesPanel.hidden = added === 0;
  }

  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const query = chatInput.value.trim();
    if (!query) return;

    appendMessage("user", query);
    chatInput.value = "";
    chatSend.disabled = true;
    resetStatus();

    const { bubbleDiv: bubbleEl } = appendMessage("assistant", "…");

    try {
      const base = await getApiBase();
      const response = await fetch(`${base}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: query,
          stream: true,
          thread_id: currentThreadId
        })
      });

      if (!response.ok || !response.body) {
        bubbleEl.textContent = "Error connecting to backend.";
        chatSend.disabled = false;
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let streamBuffer = "";
      let fullText = "";
      let isFirstToken = true;
      let started = Date.now();

      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;

        streamBuffer += decoder.decode(value, { stream: true });
        const frames = streamBuffer.split("\n\n");
        streamBuffer = frames.pop() || "";

        for (const frame of frames) {
          const line = frame.trim();
          if (!line.startsWith("data:")) continue;
          const rawData = line.slice(5).trim();
          if (!rawData) continue;

          try {
            const ev = JSON.parse(rawData);
            if (ev.type === "thread_id") {
              currentThreadId = ev.thread_id;
              if (chrome.storage && chrome.storage.local) {
                chrome.storage.local.set({ sidepanel_thread_id: currentThreadId });
              }
            } else if (ev.type === "plan") {
              setStatus(`planning: ${(ev.steps || []).slice(0, 2).join(" → ")}…`);
            } else if (ev.type === "reasoning" || ev.type === "thinking_delta") {
              setStatus("planning…");
            } else if (ev.type === "tool_start") {
              setStatus(`tool: ${ev.tool}…`);
            } else if (ev.type === "tool_end") {
              setStatus("synthesizing…");
            } else if (ev.type === "interrupt") {
              // Mutating tool needs approval — render inline Allow/Deny.
              setStatus(`approval needed: ${ev.tool}`);
              showApproval(ev.tool, ev.args || {});
            } else if (ev.type === "token") {
              if (isFirstToken) {
                fullText = "";
                isFirstToken = false;
                statusStrip.hidden = true;
              }
              fullText += ev.content;
              bubbleEl.innerHTML = renderMarkdown(fullText);
              // Keep the bubble's links non-interactive while streaming to avoid mid-typo navigation.
              chatMessages.scrollTop = chatMessages.scrollHeight;
            } else if (ev.type === "cache_hit") {
              cacheEl.hidden = false;
            } else if (ev.type === "metrics") {
              metricsEl.textContent = `${(ev.tokens_in + ev.tokens_out).toLocaleString()} tok · $${Number(ev.cost_usd || 0).toFixed(4)} · ${((ev.latency_ms || 0) / 1000).toFixed(1)}s`;
              metricsEl.hidden = false;
            } else if (ev.type === "end") {
              chatSend.disabled = false;
              collectSources(fullText);
            } else if (ev.type === "error") {
              bubbleEl.textContent = `Error: ${ev.error}`;
              chatSend.disabled = false;
            }
          } catch {
            // Ignore parse errors
          }
        }
      }
    } catch (err) {
      bubbleEl.textContent = "Failed to communicate with local backend.";
    } finally {
      chatSend.disabled = false;
    }
  });
});
