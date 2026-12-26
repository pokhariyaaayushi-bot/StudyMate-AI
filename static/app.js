const $ = (id) => document.getElementById(id);

const STORE_KEY = "studymate_conversations_v1";
const THEME_KEY = "studymate_theme";

const state = {
  conversations: [],
  activeId: null,
  docs: [],             // [{ name, chunks, pages, has_file }]
  activeDoc: null,      // filename string
  page: 1,
  totalPages: 1,
  zoom: 1,
  viewerMode: "pdf",    // "pdf" | "text"
  viewerOpen: true,
  searchScope: "all",   // "all" | "current"
  busy: false,
  sidebarTab: "chats",  // "chats" | "docs"
  selectedText: "",
};

// ---------- persistence ----------
function saveConversations() {
  try { localStorage.setItem(STORE_KEY, JSON.stringify(state.conversations)); } catch {}
}

function loadConversations() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE_KEY) || "[]");
    if (Array.isArray(raw)) state.conversations = raw;
  } catch {
    state.conversations = [];
  }
  if (!state.conversations.length) createConversation(false);
  else state.activeId = state.conversations[0].id;
}

function getActiveConv() {
  return state.conversations.find((c) => c.id === state.activeId) || state.conversations[0];
}

function nowTime() {
  return new Date().toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function dayBucket(ts) {
  const d = new Date(ts);
  const now = new Date();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const startYesterday = startToday - 86400000;
  if (d.getTime() >= startToday) return "TODAY";
  if (d.getTime() >= startYesterday) return "YESTERDAY";
  return "OLDER";
}

function createConversation(switchTo = true) {
  const conv = {
    id: `c_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    title: "New conversation",
    doc: state.activeDoc,
    createdAt: Date.now(),
    messages: [],
  };
  state.conversations.unshift(conv);
  if (switchTo) state.activeId = conv.id;
  saveConversations();
  renderConversations();
  if (switchTo) renderMessages();
  return conv;
}

// ---------- formatting ----------
function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function parseCitationTarget(raw) {
  // e.g. "Unit-5.pdf, p.9" or "Source 1: Unit-5.pdf, p.9"
  const m = raw.match(/([^,:]+?\.pdf)\s*,?\s*p\.?\s*(\d+)/i);
  if (m) return { doc: m[1].trim(), page: parseInt(m[2], 10) };
  const p = raw.match(/p\.?\s*(\d+)/i);
  if (p && state.activeDoc) return { doc: state.activeDoc, page: parseInt(p[1], 10) };
  return null;
}

function formatAnswer(text) {
  let html = escapeHtml(text);
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\[([^\]]*?p\.?\s?\d+[^\]]*)\]/gi, (_, inner) => {
    const target = parseCitationTarget(inner);
    if (target) {
      const safeDoc = escapeHtml(target.doc).replace(/"/g, "&quot;");
      return `<button type="button" class="cite" data-doc="${safeDoc}" data-page="${target.page}" title="Jump to ${safeDoc}, page ${target.page}">${inner}</button>`;
    }
    return `<span class="cite">${inner}</span>`;
  });
  return html.replace(/\n/g, "<br>");
}

// ---------- sidebar ----------
function switchSidebarTab(tab) {
  state.sidebarTab = tab;
  $("chatsPanel").classList.toggle("hidden", tab !== "chats");
  $("docsPanel").classList.toggle("hidden", tab !== "docs");
  $("navChats").classList.toggle("active", tab === "chats");
  $("navDocs").classList.toggle("active", tab === "docs");

  if (window.innerWidth <= 720) {
    $("sidebar").classList.add("mobile-open");
  }
}

function renderConversations() {
  $("chatCount").textContent = String(state.conversations.length);
  const query = $("searchChats").value.trim().toLowerCase();
  const container = $("convGroups");
  container.innerHTML = "";

  const filtered = state.conversations.filter((c) => {
    if (!query) return true;
    return c.title.toLowerCase().includes(query) ||
      c.messages.some((m) => m.content.toLowerCase().includes(query));
  });

  const order = ["TODAY", "YESTERDAY", "OLDER"];
  const buckets = { TODAY: [], YESTERDAY: [], OLDER: [] };
  filtered.forEach((c) => buckets[dayBucket(c.createdAt)].push(c));

  let rendered = 0;
  order.forEach((label) => {
    if (!buckets[label].length) return;
    rendered += buckets[label].length;
    const hdr = document.createElement("div");
    hdr.className = "group-label";
    hdr.textContent = label;
    container.appendChild(hdr);

    buckets[label].forEach((conv) => {
      const row = document.createElement("div");
      row.className = `conv-item${conv.id === state.activeId ? " active" : ""}`;
      const title = document.createElement("span");
      title.className = "conv-title";
      title.textContent = conv.title;
      title.title = conv.title;

      const del = document.createElement("button");
      del.className = "conv-del";
      del.type = "button";
      del.textContent = "×";
      del.title = "Delete conversation";
      del.addEventListener("click", (e) => {
        e.stopPropagation();
        state.conversations = state.conversations.filter((x) => x.id !== conv.id);
        if (!state.conversations.length) createConversation(true);
        else if (state.activeId === conv.id) state.activeId = state.conversations[0].id;
        saveConversations();
        renderConversations();
        renderMessages();
      });

      row.appendChild(title);
      row.appendChild(del);
      row.addEventListener("click", () => {
        state.activeId = conv.id;
        if (conv.doc && state.docs.some((d) => d.name === conv.doc)) {
          openDocument(conv.doc, 1, false);
        }
        renderConversations();
        renderMessages();
        $("sidebar").classList.remove("mobile-open");
      });
      container.appendChild(row);
    });
  });

  if (!rendered) {
    const empty = document.createElement("div");
    empty.className = "doc-none";
    empty.textContent = "No matching conversations";
    container.appendChild(empty);
  }
}

// ---------- documents ----------
function setStatus(msg, kind = "") {
  const el = $("uploadStatus");
  el.textContent = msg;
  el.className = `status ${kind}`;
}

async function loadHealth() {
  try {
    const res = await fetch("/health");
    if (!res.ok) return;
    const data = await res.json();
    $("chunkBadge").textContent = `${data.chunks} chunks indexed`;
    if (data.model) $("modelName").textContent = data.model;
  } catch {
    $("chunkBadge").textContent = "offline";
  }
}

async function loadDocs() {
  const list = $("docList");
  list.innerHTML = "";
  try {
    const res = await fetch("/documents");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.docs = data.details || (data.documents || []).map((name) => ({
      name, chunks: 0, pages: 0, has_file: false,
    }));

    if (!state.docs.length) {
      list.innerHTML = '<li class="doc-none">No documents yet</li>';
      state.activeDoc = null;
      updateViewerUI();
      return;
    }

    if (!state.activeDoc || !state.docs.some((d) => d.name === state.activeDoc)) {
      const withFile = state.docs.find((d) => d.has_file);
      state.activeDoc = (withFile || state.docs[0]).name;
    }

    state.docs.forEach((doc) => {
      const li = document.createElement("li");
      li.className = `doc-item${doc.name === state.activeDoc ? " active" : ""}`;

      const meta = document.createElement("div");
      meta.className = "doc-meta-wrap";
      const nameEl = document.createElement("div");
      nameEl.className = "doc-name";
      nameEl.textContent = doc.name;
      nameEl.title = doc.name;

      const subEl = document.createElement("div");
      subEl.className = "doc-sub";
      const bits = [];
      if (doc.pages) bits.push(`${doc.pages} pages`);
      if (doc.chunks) bits.push(`${doc.chunks} chunks`);
      if (!doc.has_file) bits.push("no PDF preview");
      subEl.textContent = bits.join(" · ") || "Indexed";

      meta.appendChild(nameEl);
      meta.appendChild(subEl);

      const del = document.createElement("button");
      del.className = "doc-del";
      del.type = "button";
      del.textContent = "×";
      del.title = `Remove ${doc.name}`;
      del.addEventListener("click", async (e) => {
        e.stopPropagation();
        if (!confirm(`Remove "${doc.name}" from StudyMate AI?`)) return;
        try {
          const r = await fetch(`/documents/${encodeURIComponent(doc.name)}`, { method: "DELETE" });
          if (r.ok) {
            if (state.activeDoc === doc.name) state.activeDoc = null;
            await loadDocs();
            await loadHealth();
          }
        } catch {}
      });

      li.appendChild(meta);
      li.appendChild(del);
      li.addEventListener("click", () => {
        openDocument(doc.name, 1, true);
        $("sidebar").classList.remove("mobile-open");
      });
      list.appendChild(li);
    });

    updateViewerUI();
  } catch {
    list.innerHTML = '<li class="doc-none">Backend not reachable</li>';
  }
}

async function uploadFile(file) {
  if (!file || !file.name.toLowerCase().endsWith(".pdf")) {
    setStatus("Please choose a PDF file.", "err");
    return;
  }
  setStatus(`Indexing ${file.name}...`, "busy");

  const form = new FormData();
  form.append("file", file);

  try {
    const res = await fetch("/upload", { method: "POST", body: form });
    const data = await res.json().catch(() => ({}));
    if (res.ok) {
      setStatus(`Indexed ${data.chunks_indexed} chunks from ${data.document}`, "ok");
      state.activeDoc = data.document;
      await loadDocs();
      await loadHealth();
      openDocument(data.document, 1, true);
    } else {
      setStatus(data.detail || `Upload failed (HTTP ${res.status})`, "err");
    }
  } catch {
    setStatus("Could not reach the backend.", "err");
  }
}

// ---------- viewer ----------
function openDocument(docName, page = 1, ensureOpen = true) {
  state.activeDoc = docName;
  state.page = Math.max(1, page);
  const docInfo = state.docs.find((d) => d.name === docName);
  state.totalPages = (docInfo && docInfo.pages) || 1;
  if (ensureOpen) state.viewerOpen = true;

  document.querySelectorAll(".doc-item").forEach((el) => {
    const name = el.querySelector(".doc-name")?.textContent;
    el.classList.toggle("active", name === docName);
  });

  updateViewerUI();
}

function updateViewerUI() {
  $("workspace").classList.toggle("no-viewer", !state.viewerOpen);
  $("viewDocBtn").textContent = state.viewerOpen ? "Hide Doc" : "View Doc";
  $("bannerDocName").textContent = state.activeDoc || "your documents";

  $("modePdfBtn").classList.toggle("active", state.viewerMode === "pdf");
  $("modeTextBtn").classList.toggle("active", state.viewerMode === "text");

  const docInfo = state.docs.find((d) => d.name === state.activeDoc);
  $("pageNum").textContent = String(state.page);
  $("pageTotal").textContent = String(state.totalPages);
  $("prevPageBtn").disabled = !docInfo || !docInfo.has_file || state.page <= 1;
  $("nextPageBtn").disabled = !docInfo || !docInfo.has_file || state.page >= state.totalPages;
  $("zoomResetBtn").textContent = `${Math.round(state.zoom * 100)}%`;

  hidePopover();

  if (!docInfo) {
    $("viewerEmpty").classList.remove("hidden");
    $("viewerEmpty").innerHTML = "<p>Select or upload a PDF to preview it here.</p>";
    $("pdfFrame").classList.add("hidden");
    $("textReader").classList.add("hidden");
    return;
  }

  if (!docInfo.has_file) {
    $("viewerEmpty").classList.remove("hidden");
    $("viewerEmpty").innerHTML = `<p><strong>${escapeHtml(docInfo.name)}</strong> is indexed in the database, but its original PDF file isn't in <code>uploads/</code> or <code>documents/</code>.</p>`;
    $("pdfFrame").classList.add("hidden");
    $("textReader").classList.add("hidden");
    return;
  }

  $("viewerEmpty").classList.add("hidden");
  state.totalPages = docInfo.pages || 1;
  $("pageTotal").textContent = String(state.totalPages);

  if (state.viewerMode === "pdf") {
    $("textReader").classList.add("hidden");
    const frame = $("pdfFrame");
    frame.classList.remove("hidden");
    const target = `/pdf/${encodeURIComponent(docInfo.name)}#page=${state.page}&zoom=${Math.round(state.zoom * 100)}`;
    if (frame.dataset.src !== target) {
      frame.dataset.src = target;
      frame.src = target;
    }
  } else {
    $("pdfFrame").classList.add("hidden");
    $("textReader").classList.remove("hidden");
    loadPageText(docInfo.name, state.page);
  }
}

async function loadPageText(docName, pageNum) {
  const paper = $("paperContent");
  paper.textContent = "Loading page...";
  paper.style.fontSize = `${(14.5 * state.zoom).toFixed(1)}px`;
  try {
    const res = await fetch(`/pdf/${encodeURIComponent(docName)}/page/${pageNum}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    state.totalPages = data.total_pages;
    $("pageTotal").textContent = String(state.totalPages);
    paper.textContent = data.text || "(No extractable text on this page — it may be an image or scanned page.)";
  } catch {
    paper.textContent = "Could not load page text.";
  }
}

// ---------- floating selection popover ----------
function hidePopover() {
  $("selPopover").classList.add("hidden");
  state.selectedText = "";
}

$("textReader").addEventListener("mouseup", () => {
  const sel = window.getSelection();
  const txt = sel ? sel.toString().trim() : "";
  if (!txt || txt.length < 3) {
    hidePopover();
    return;
  }
  state.selectedText = txt;
  const range = sel.getRangeAt(0);
  const rect = range.getBoundingClientRect();
  const stageRect = $("viewerStage").getBoundingClientRect();
  const pop = $("selPopover");
  pop.classList.remove("hidden");
  const top = Math.max(8, rect.top - stageRect.top - pop.offsetHeight - 8);
  const left = Math.min(
    Math.max(8, rect.left - stageRect.left + rect.width / 2 - pop.offsetWidth / 2),
    stageRect.width - pop.offsetWidth - 8
  );
  pop.style.top = `${top}px`;
  pop.style.left = `${left}px`;
});

$("selPopover").addEventListener("click", async (e) => {
  const btn = e.target.closest("button[data-action]");
  if (!btn || !state.selectedText || state.busy) return;
  const action = btn.dataset.action;
  const passage = state.selectedText;
  hidePopover();
  window.getSelection()?.removeAllRanges();
  await sendTextAction(action, passage);
});

// ---------- messages ----------
function renderMessages() {
  const box = $("messages");
  box.innerHTML = "";
  const conv = getActiveConv();

  if (!conv || !conv.messages.length) {
    const docLabel = state.activeDoc ? `<strong>${escapeHtml(state.activeDoc)}</strong>` : "your uploaded documents";
    box.appendChild(createMessageRow({
      role: "bot",
      content: `Hello! I'm StudyMate AI. Ask me anything about ${docLabel} and I'll answer strictly from your notes with clickable page citations.\n\nTip: Switch the viewer to **Select text** mode and highlight any passage to **Explain**, **Summarise**, or **Rewrite** it.`,
      time: nowTime(),
      sources: [],
      isHtml: true,
    }));
    return;
  }

  conv.messages.forEach((m, idx) => {
    box.appendChild(createMessageRow(m, idx));
  });
  box.scrollTop = box.scrollHeight;
}

function createMessageRow(m, idx = -1) {
  const row = document.createElement("div");
  row.className = `msg-row ${m.role}`;

  if (m.role === "bot") {
    const av = document.createElement("div");
    av.className = "msg-avatar bot";
    av.textContent = "S";
    row.appendChild(av);
  }

  const col = document.createElement("div");
  col.className = "msg-col";

  const bubble = document.createElement("div");
  bubble.className = `bubble ${m.role}${m.isError ? " error" : ""}${m.typing ? " typing" : ""}`;
  if (m.role === "user") {
    bubble.textContent = m.content;
  } else if (m.isHtml) {
    bubble.innerHTML = m.content.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\n/g, "<br>");
  } else {
    bubble.innerHTML = formatAnswer(m.content);
  }

  // Source chips
  if (m.sources && m.sources.length) {
    const srcWrap = document.createElement("div");
    srcWrap.className = "sources";
    m.sources.forEach((s) => {
      const chip = document.createElement("button");
      chip.type = "button";
      chip.className = "src";
      chip.textContent = `${s.doc} · p.${s.page}`;
      chip.title = `Jump to page ${s.page} (distance ${s.distance})`;
      chip.addEventListener("click", () => openDocument(s.doc, s.page, true));
      srcWrap.appendChild(chip);
    });
    bubble.appendChild(srcWrap);
  }

  // Clickable inline citations
  bubble.querySelectorAll("button.cite").forEach((btn) => {
    btn.addEventListener("click", () => {
      const doc = btn.dataset.doc;
      const page = parseInt(btn.dataset.page, 10) || 1;
      openDocument(doc, page, true);
    });
  });

  col.appendChild(bubble);

  if (!m.typing) {
    const footer = document.createElement("div");
    footer.className = "msg-footer";
    const time = document.createElement("span");
    time.textContent = m.time || "";
    footer.appendChild(time);

    if (m.role === "bot" && !m.isHtml) {
      const acts = document.createElement("div");
      acts.className = "msg-actions";

      const copy = document.createElement("button");
      copy.type = "button";
      copy.className = "icon-act";
      copy.title = "Copy answer";
      copy.textContent = "Copy";
      copy.addEventListener("click", () => {
        navigator.clipboard?.writeText(m.content).then(() => {
          copy.textContent = "Copied";
          setTimeout(() => (copy.textContent = "Copy"), 1200);
        });
      });

      const up = document.createElement("button");
      up.type = "button";
      up.className = `icon-act${m.vote === "up" ? " active" : ""}`;
      up.textContent = "👍";
      up.title = "Helpful";
      up.addEventListener("click", () => {
        if (idx >= 0) {
          m.vote = m.vote === "up" ? null : "up";
          saveConversations();
          renderMessages();
        }
      });

      const down = document.createElement("button");
      down.type = "button";
      down.className = `icon-act${m.vote === "down" ? " active" : ""}`;
      down.textContent = "👎";
      down.title = "Needs improvement";
      down.addEventListener("click", () => {
        if (idx >= 0) {
          m.vote = m.vote === "down" ? null : "down";
          saveConversations();
          renderMessages();
        }
      });

      acts.appendChild(copy);
      acts.appendChild(up);
      acts.appendChild(down);
      footer.appendChild(acts);
    }

    col.appendChild(footer);
  }

  row.appendChild(col);

  if (m.role === "user") {
    const av = document.createElement("div");
    av.className = "msg-avatar user";
    av.textContent = "U";
    row.appendChild(av);
  }

  return row;
}

// ---------- chat & actions ----------
function setBusy(v) {
  state.busy = v;
  $("sendBtn").disabled = v;
}

async function sendQuestion(question) {
  if (state.busy || !question) return;
  const conv = getActiveConv();
  if (!conv.messages.length) {
    conv.title = question.length > 42 ? `${question.slice(0, 42)}…` : question;
    conv.doc = state.activeDoc;
  }

  // Previous messages for follow-ups (taken before adding the new question)
  const history = conv.messages
    .filter((m) => !m.isError)
    .slice(-6)
    .map(({ role, content }) => ({ role, content }));

  conv.messages.push({ role: "user", content: question, time: nowTime(), sources: [] });
  saveConversations();
  renderConversations();
  renderMessages();

  const typingRow = createMessageRow({ role: "bot", content: "Thinking...", typing: true });
  $("messages").appendChild(typingRow);
  $("messages").scrollTop = $("messages").scrollHeight;

  setBusy(true);
  try {
    const payload = { question, history };
    if (state.searchScope === "current" && state.activeDoc) payload.doc = state.activeDoc;
    const res = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    typingRow.remove();

    if (res.ok) {
      conv.messages.push({
        role: "bot",
        content: data.answer || "No answer returned.",
        sources: data.sources || [],
        time: nowTime(),
      });
    } else {
      conv.messages.push({
        role: "bot",
        content: data.detail || `Something went wrong (HTTP ${res.status}).`,
        sources: [],
        time: nowTime(),
        isError: true,
      });
    }
  } catch {
    typingRow.remove();
    conv.messages.push({
      role: "bot",
      content: "Could not reach the backend.",
      sources: [],
      time: nowTime(),
      isError: true,
    });
  }

  saveConversations();
  renderMessages();
  setBusy(false);
  $("question").focus();
}

async function sendTextAction(action, passage) {
  const conv = getActiveConv();
  const label = action.charAt(0).toUpperCase() + action.slice(1);
  const snippet = passage.length > 140 ? `${passage.slice(0, 140)}…` : passage;
  if (!conv.messages.length) {
    conv.title = `${label}: ${snippet.slice(0, 30)}…`;
    conv.doc = state.activeDoc;
  }

  conv.messages.push({
    role: "user",
    content: `${label} this passage (p.${state.page}): "${snippet}"`,
    time: nowTime(),
    sources: [],
  });
  saveConversations();
  renderConversations();
  renderMessages();

  const typingRow = createMessageRow({ role: "bot", content: `${label}ing...`, typing: true });
  $("messages").appendChild(typingRow);
  $("messages").scrollTop = $("messages").scrollHeight;

  setBusy(true);
  try {
    const res = await fetch("/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        text: passage,
        doc: state.activeDoc,
        page: state.page,
      }),
    });
    const data = await res.json().catch(() => ({}));
    typingRow.remove();

    if (res.ok) {
      conv.messages.push({
        role: "bot",
        content: data.answer || "No response generated.",
        sources: data.sources || [],
        time: nowTime(),
      });
    } else {
      conv.messages.push({
        role: "bot",
        content: data.detail || `Action failed (HTTP ${res.status}).`,
        sources: [],
        time: nowTime(),
        isError: true,
      });
    }
  } catch {
    typingRow.remove();
    conv.messages.push({
      role: "bot",
      content: "Could not reach the backend.",
      sources: [],
      time: nowTime(),
      isError: true,
    });
  }

  saveConversations();
  renderMessages();
  setBusy(false);
}

// ---------- event wiring ----------
$("navChats").addEventListener("click", () => switchSidebarTab("chats"));
$("navDocs").addEventListener("click", () => switchSidebarTab("docs"));
$("headerDocsBtn").addEventListener("click", () => {
  switchSidebarTab(state.sidebarTab === "docs" ? "chats" : "docs");
});
$("navToggleViewer").addEventListener("click", () => {
  state.viewerOpen = !state.viewerOpen;
  updateViewerUI();
});
$("viewDocBtn").addEventListener("click", () => {
  state.viewerOpen = !state.viewerOpen;
  updateViewerUI();
});

$("themeBtn").addEventListener("click", () => {
  const dark = document.body.classList.toggle("dark");
  localStorage.setItem(THEME_KEY, dark ? "dark" : "light");
});

$("newChatBtn").addEventListener("click", () => createConversation(true));
$("searchChats").addEventListener("input", renderConversations);
$("clearChatBtn").addEventListener("click", () => {
  const conv = getActiveConv();
  if (!conv) return;
  conv.messages = [];
  conv.title = "New conversation";
  saveConversations();
  renderConversations();
  renderMessages();
});

$("scopeAll").addEventListener("click", () => {
  state.searchScope = "all";
  $("scopeAll").classList.add("active");
  $("scopeCurrent").classList.remove("active");
});
$("scopeCurrent").addEventListener("click", () => {
  state.searchScope = "current";
  $("scopeCurrent").classList.add("active");
  $("scopeAll").classList.remove("active");
});

$("modePdfBtn").addEventListener("click", () => {
  state.viewerMode = "pdf";
  updateViewerUI();
});
$("modeTextBtn").addEventListener("click", () => {
  state.viewerMode = "text";
  updateViewerUI();
});

$("prevPageBtn").addEventListener("click", () => {
  if (state.page > 1) { state.page -= 1; updateViewerUI(); }
});
$("nextPageBtn").addEventListener("click", () => {
  if (state.page < state.totalPages) { state.page += 1; updateViewerUI(); }
});
$("zoomInBtn").addEventListener("click", () => {
  state.zoom = Math.min(2, +(state.zoom + 0.15).toFixed(2));
  updateViewerUI();
});
$("zoomOutBtn").addEventListener("click", () => {
  state.zoom = Math.max(0.7, +(state.zoom - 0.15).toFixed(2));
  updateViewerUI();
});
$("zoomResetBtn").addEventListener("click", () => {
  state.zoom = 1;
  updateViewerUI();
});

const fileInput = $("fileInput");
fileInput.addEventListener("change", () => {
  uploadFile(fileInput.files[0]);
  fileInput.value = "";
});

const dz = $("dropzone");
["dragenter", "dragover"].forEach((ev) =>
  dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("drag"); })
);
["dragleave", "drop"].forEach((ev) =>
  dz.addEventListener(ev, (e) => {
    e.preventDefault();
    if (ev === "drop" || !dz.contains(e.relatedTarget)) dz.classList.remove("drag");
  })
);
dz.addEventListener("drop", (e) => uploadFile(e.dataTransfer.files[0]));

$("askForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("question").value.trim();
  if (!q || state.busy) return;
  $("question").value = "";
  sendQuestion(q);
});

// ---------- init ----------
if (localStorage.getItem(THEME_KEY) === "dark") {
  document.body.classList.add("dark");
}
loadConversations();
renderConversations();
renderMessages();
loadHealth();
loadDocs();
(() => {
  const el = (tag, text = "", cls = "") => {
    const node = document.createElement(tag);
    node.textContent = text;
    node.className = cls;
    return node;
  };
  const post = (url, body) => fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

  const dialog = el("dialog");
  dialog.style.cssText = "width:min(560px,92vw);max-height:85vh;border:1px solid var(--border);border-radius:14px;background:var(--panel);color:var(--text);padding:22px";
  document.body.appendChild(dialog);

  const openBtn = el("button", "Quiz me", "docs-toggle-btn");
  document.querySelector(".topbar-right").prepend(openBtn);

  function show(...nodes) {
    const close = el("button", "Close", "link-btn");
    close.onclick = () => dialog.close();
    dialog.replaceChildren(...nodes, el("br"), close);
    if (!dialog.open) dialog.showModal();
  }

  openBtn.onclick = async () => {
    const doc = state.activeDoc;
    if (!doc) return show(el("p", "Select a document first."));
    show(el("p", `Making a quiz from ${doc}...`));
    try {
      const res = await post("/quiz", { doc });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail);
      ask(doc, data.questions, 0, 0);
    } catch (e) {
      show(el("p", e.message || "Could not make a quiz."));
    }
  };

  function ask(doc, questions, i, score) {
    if (i >= questions.length) {
      return show(el("h3", `Score: ${score} / ${questions.length}`));
    }
    const q = questions[i];
    const feedback = el("div");
    const buttons = q.options.map((option) => {
      const b = el("button", option, "docs-toggle-btn");
      b.style.cssText = "display:block;width:100%;margin:8px 0;text-align:left";
      b.onclick = () => {
        const correct = option === q.answer;
        buttons.forEach((x) => (x.disabled = true));
        b.style.borderColor = correct ? "var(--ok)" : "var(--err)";
        post("/quiz/result", { doc, page: q.page, correct }).catch(() => {});

        const source = el("button", `View p.${q.page}`, "src");
        source.onclick = () => { dialog.close(); openDocument(doc, q.page, true); };
        const next = el("button", "Next", "docs-toggle-btn");
        next.onclick = () => ask(doc, questions, i + 1, score + (correct ? 1 : 0));
        feedback.replaceChildren(
          el("p", correct ? "Correct!" : `Answer: ${q.answer}`),
          el("p", q.explanation), source, " ", next
        );
      };
      return b;
    });
    show(el("h3", `${i + 1}. ${q.question}`), ...buttons, feedback);
  }
})();