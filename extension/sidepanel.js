const API_BASE = "http://127.0.0.1:8008";

let currentThreadId = null;

document.addEventListener("DOMContentLoaded", () => {
  const chatMessages = document.getElementById("chat-messages");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const chatSend = document.getElementById("chat-send");
  const btnNewChat = document.getElementById("btn-new-chat");

  // Load saved thread_id from storage if any
  if (chrome.storage && chrome.storage.local) {
    chrome.storage.local.get(["sidepanel_thread_id"], (res) => {
      if (res.sidepanel_thread_id) {
        currentThreadId = res.sidepanel_thread_id;
      }
    });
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
  });

  chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const query = chatInput.value.trim();
    if (!query) return;

    // Append User Message
    appendMessage("user", query);
    chatInput.value = "";
    chatSend.disabled = true;

    // Append Assistant Placeholder Bubble
    const assistantMsgObj = appendMessage("assistant", "Thinking…");
    const bubbleEl = assistantMsgObj.querySelector(".bubble");

    try {
      const response = await fetch(`${API_BASE}/api/chat`, {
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
            } else if (ev.type === "token") {
              if (isFirstToken) {
                fullText = "";
                isFirstToken = false;
              }
              fullText += ev.content;
              bubbleEl.textContent = fullText;
              chatMessages.scrollTop = chatMessages.scrollHeight;
            } else if (ev.type === "tool_start") {
              if (isFirstToken) {
                bubbleEl.textContent = `⚡ Tool running: ${ev.tool}…`;
              }
            } else if (ev.type === "end") {
              chatSend.disabled = false;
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

  function appendMessage(role, text) {
    const msgDiv = document.createElement("div");
    msgDiv.className = `msg ${role}`;

    const bubbleDiv = document.createElement("div");
    bubbleDiv.className = "bubble";
    bubbleDiv.textContent = text;

    msgDiv.appendChild(bubbleDiv);
    chatMessages.appendChild(msgDiv);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    return msgDiv;
  }
});
