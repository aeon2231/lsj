"use strict";

const AGENT_META = {
  lead: { emoji: "👔", name: "팀장", role: "기획 · 지시 · 검토 · 납품" },
  researcher: { emoji: "🔎", name: "자료조사원", role: "웹 검색 · 자료 정리" },
  writer: { emoji: "✍️", name: "작가", role: "블로그 원고 집필 · 수정" },
  notion: { emoji: "🗂️", name: "노션 담당", role: "노션 페이지 저장" },
  client: { emoji: "🙋", name: "의뢰인(나)" },
};
const STAGES = ["접수", "기획", "자료조사", "집필", "검토", "노션 저장", "납품"];
const STAGE_TAB = { 기획: "brief", 자료조사: "research", 집필: "draft", 검토: "review", 납품: "final" };
const STATUS_LABEL = { queued: "대기", running: "진행 중", done: "납품 완료", error: "오류", cancelled: "중단됨" };

const $ = (s) => document.querySelector(s);
const S = { status: null, job: null, es: null, tab: "brief", tabPinned: false, draftRound: null };

// ---------- utils ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtTime = (ts) => new Date(ts * 1000).toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const fmtDate = (ts) => new Date(ts * 1000).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
const api = async (path, opts = {}) => {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail ? JSON.stringify(body.detail) : res.statusText);
  return body;
};

function inline(s) {
  return esc(s)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^\w*])\*([^*\n]+)\*(?![\w*])/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}

function md(src) {
  const lines = String(src || "").split("\n");
  const out = [];
  let list = null, para = [];
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  const flushPara = () => { if (para.length) { out.push(`<p>${inline(para.join(" "))}</p>`); para = []; } };
  for (let i = 0; i < lines.length; i++) {
    const raw = lines[i], t = raw.trim();
    let m;
    if (t.startsWith("```")) {
      flushPara(); closeList();
      const code = [];
      while (++i < lines.length && !lines[i].trim().startsWith("```")) code.push(lines[i]);
      out.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
    } else if (!t) { flushPara(); closeList(); }
    else if ((m = t.match(/^(#{1,6})\s+(.*)$/))) { flushPara(); closeList(); const l = Math.min(m[1].length, 3); out.push(`<h${l}>${inline(m[2])}</h${l}>`); }
    else if (/^(-{3,}|\*{3,}|_{3,})$/.test(t)) { flushPara(); closeList(); out.push("<hr>"); }
    else if ((m = t.match(/^[-*+]\s+(.*)$/)) || (m = t.match(/^\d+[.)]\s+(.*)$/))) {
      flushPara();
      const kind = /^\d/.test(t) ? "ol" : "ul";
      if (list !== kind) { closeList(); out.push(`<${kind}>`); list = kind; }
      out.push(`<li>${inline(m[1])}</li>`);
    } else if (t.startsWith(">")) { flushPara(); closeList(); out.push(`<blockquote>${inline(t.replace(/^>\s?/, ""))}</blockquote>`); }
    else { closeList(); para.push(t); }
  }
  flushPara(); closeList();
  return `<div class="md">${out.join("")}</div>`;
}

// ---------- status & job list ----------
async function loadStatus() {
  S.status = await api("/api/status");
  const st = S.status;
  $("#chips").innerHTML = [
    `<span class="chip">모델 ${esc(st.model)}</span>`,
    st.anthropic ? `<span class="chip on">Claude API 연결됨</span>` : `<span class="chip off" title=".env에 ANTHROPIC_API_KEY를 넣으세요">Claude API 키 없음</span>`,
    st.notion ? `<span class="chip on">Notion 연결됨 (${st.notion_target === "database" ? "데이터베이스" : "페이지"})</span>` : `<span class="chip off" title="NOTION_TOKEN과 저장 위치를 설정하면 Notion에 저장됩니다">Notion 미설정 · 로컬 저장</span>`,
  ].join("");
  $("#demo-check").checked = !st.anthropic;
}

async function loadJobs() {
  const jobs = await api("/api/jobs");
  const ul = $("#job-list");
  if (!jobs.length) { ul.innerHTML = `<li class="empty">아직 맡긴 외주가 없습니다.</li>`; return; }
  ul.innerHTML = jobs.map((j) => `
    <li data-id="${esc(j.id)}" class="${S.job && S.job.id === j.id ? "active" : ""}">
      <div class="t">${esc(j.topic)}</div>
      <div class="m"><span class="badge ${esc(j.status)}">${STATUS_LABEL[j.status] || j.status}</span>
        ${j.status === "running" ? esc(j.stage) + " ·" : ""} ${fmtDate(j.created_at)} ${j.demo ? "· 데모" : ""}</div>
    </li>`).join("");
}
$("#job-list").addEventListener("click", (e) => {
  const li = e.target.closest("li[data-id]");
  if (li) location.hash = `#job/${li.dataset.id}`;
});

// ---------- views ----------
function showOrder() {
  closeStream();
  S.job = null;
  $("#order-view").hidden = false;
  $("#job-view").hidden = true;
  loadJobs();
}

$("#new-order-btn").addEventListener("click", () => { location.hash = "#new"; });

$("#order-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const body = Object.fromEntries(fd.entries());
  body.demo = $("#demo-check").checked;
  body.max_revisions = Number(body.max_revisions);
  const btn = e.target.querySelector("button[type=submit]");
  btn.disabled = true;
  try {
    const job = await api("/api/jobs", { method: "POST", body: JSON.stringify(body) });
    e.target.reset();
    $("#demo-check").checked = !S.status.anthropic;
    location.hash = `#job/${job.id}`;
  } catch (err) {
    alert("외주 접수 실패: " + err.message);
  } finally {
    btn.disabled = false;
  }
});

function closeStream() { if (S.es) { S.es.close(); S.es = null; } }

async function openJob(id) {
  closeStream();
  let snap;
  try { snap = await api(`/api/jobs/${id}`); } catch { location.hash = "#new"; return; }
  S.job = {
    id: snap.id, topic: snap.topic, demo: snap.demo, status: snap.status, order: snap.order,
    stage: -1, result: snap.result, error: snap.error, artifacts: {},
    agents: Object.fromEntries(Object.keys(AGENT_META).filter((k) => k !== "client").map((k) => [k, { state: "idle", task: "대기 중", input_tokens: 0, output_tokens: 0, thinking: "" }])),
    live: { researcher: "", writer: "" }, liveActive: { researcher: false, writer: false },
    feedCount: 0, seq: 0,
  };
  S.tab = "brief"; S.tabPinned = false; S.draftRound = null;
  $("#order-view").hidden = true;
  $("#job-view").hidden = false;
  $("#feed").innerHTML = "";
  buildTeam();
  renderHead(); renderStepper(); renderAgents(); renderTabs(); renderDoc();
  loadJobs();

  subscribe(id, 0);
}

function subscribe(id, since) {
  const es = new EventSource(`/api/jobs/${id}/events?since=${since}`);
  S.es = es;
  const mine = () => S.job && S.job.id === id && S.es === es;
  es.onmessage = (m) => {
    if (!mine()) return;
    const ev = JSON.parse(m.data);
    S.job.seq = ev.seq + 1;
    apply(ev);
  };
  es.addEventListener("end", () => { closeStream(); loadJobs(); });
  es.onerror = () => {
    // 연결이 끊기면 받은 곳 다음부터 다시 구독한다
    if (!mine()) return;
    closeStream();
    if (["queued", "running"].includes(S.job.status)) setTimeout(() => { if (S.job && S.job.id === id && !S.es) subscribe(id, S.job.seq); }, 1500);
  };
}

function route() {
  const m = location.hash.match(/^#job\/(.+)$/);
  if (m) openJob(decodeURIComponent(m[1])); else showOrder();
}
window.addEventListener("hashchange", route);

// ---------- apply events ----------
let raf = 0, dirty = {};
function schedule(...parts) {
  parts.forEach((p) => (dirty[p] = true));
  if (!raf) raf = requestAnimationFrame(() => {
    raf = 0;
    const d = dirty; dirty = {};
    if (d.head) renderHead();
    if (d.stepper) renderStepper();
    if (d.agents) renderAgents();
    if (d.tabs) renderTabs();
    if (d.doc) renderDoc();
  });
}

function apply(ev) {
  const j = S.job, a = ev.agent;
  switch (ev.type) {
    case "stage":
      j.stage = ev.index;
      feedDivider(`${ev.stage} 단계`);
      if (!S.tabPinned && STAGE_TAB[ev.stage]) S.tab = STAGE_TAB[ev.stage];
      schedule("stepper", "tabs", "doc");
      break;
    case "agent_status":
      Object.assign(j.agents[a], { state: ev.state, task: ev.task });
      j.agents[a].thinking = "";
      schedule("agents");
      break;
    case "usage":
      Object.assign(j.agents[a], { input_tokens: ev.input_tokens, output_tokens: ev.output_tokens });
      schedule("agents");
      break;
    case "llm_start":
      j.agents[a].thinking = "";
      if (a in j.live) { j.live[a] = ""; j.liveActive[a] = true; }
      schedule("agents", "doc");
      break;
    case "thinking_delta":
      j.agents[a].thinking = (j.agents[a].thinking + ev.text).slice(-320);
      schedule("agents");
      break;
    case "text_delta":
      if (a in j.live) { j.live[a] += ev.text; schedule("doc"); }
      break;
    case "message": feedMessage(ev); break;
    case "search": feedLine(`🔎 <b>${esc(AGENT_META[a].name)}</b> 검색: “${esc(ev.query)}”`); break;
    case "fetch": feedLine(`🌐 페이지 열람: <a href="${esc(ev.url)}" target="_blank" rel="noopener">${esc(ev.url)}</a>`); break;
    case "source": feedLine(`📎 <a href="${esc(ev.url)}" target="_blank" rel="noopener">${esc(ev.title)}</a>`); break;
    case "log": feedLine(`ℹ️ ${esc(AGENT_META[a]?.name || "")} ${esc(ev.text)}`); break;
    case "artifact":
      j.artifacts[ev.key] = ev.value;
      if (ev.key === "research") j.liveActive.researcher = false;
      if (ev.key === "drafts") { j.liveActive.writer = false; S.draftRound = null; }
      schedule("tabs", "doc");
      break;
    case "job_status":
      j.status = ev.status;
      if (ev.result) j.result = ev.result;
      if (ev.error) j.error = ev.error;
      j.liveActive = { researcher: false, writer: false };
      if (ev.status === "done") { feedLine("✅ 납품 완료!", "ok"); if (!S.tabPinned) S.tab = "final"; }
      else if (ev.status === "error") feedLine(`⛔ 오류: ${esc(ev.error)}`, "err");
      else if (ev.status === "cancelled") feedLine("⏹ 작업이 중단되었습니다.", "err");
      schedule("head", "tabs", "doc", "stepper");
      loadJobs();
      break;
  }
}

// ---------- feed ----------
function feedAppend(node) {
  const feed = $("#feed");
  const nearBottom = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 80;
  feed.appendChild(node);
  S.job.feedCount++;
  $("#feed-count").textContent = `· ${S.job.feedCount}`;
  if (nearBottom) feed.scrollTop = feed.scrollHeight;
}
function feedMessage(ev) {
  const from = AGENT_META[ev.agent], to = ev.to ? AGENT_META[ev.to] : null;
  const el = document.createElement("div");
  el.className = "msg" + (ev.to === "client" ? " to-client" : "");
  el.innerHTML = `<div class="av">${from.emoji}</div><div style="min-width:0;flex:1">
    <div class="who">${esc(from.name)}${to ? ` <span class="to">→ ${esc(to.name)}</span>` : ""}<time>${fmtTime(ev.ts)}</time></div>
    <div class="bubble">${esc(ev.text)}</div></div>`;
  feedAppend(el);
}
function feedLine(html, cls = "") {
  const el = document.createElement("div");
  el.className = "line " + cls;
  el.innerHTML = html;
  feedAppend(el);
}
function feedDivider(text) {
  const el = document.createElement("div");
  el.className = "divider";
  el.textContent = text;
  feedAppend(el);
}

// ---------- header / stepper / team ----------
function renderHead() {
  const j = S.job;
  $("#job-id").textContent = `외주 #${j.id}`;
  $("#job-topic").textContent = j.topic;
  $("#job-badge").className = `badge ${j.status}`;
  $("#job-badge").textContent = (STATUS_LABEL[j.status] || j.status) + (j.demo ? " · 데모" : "");
  const live = ["queued", "running"].includes(j.status);
  $("#cancel-btn").hidden = !live;
  $("#delete-btn").hidden = live;
}

function renderStepper() {
  const j = S.job;
  const finished = j.status === "done";
  $("#stepper").innerHTML = STAGES.map((s, i) => {
    const cls = finished || i < j.stage ? "done" : i === j.stage ? "current" : "";
    return `<li class="${cls}" data-n="${i + 1}">${s}</li>`;
  }).join("");
}

function agentCard(key) {
  const m = AGENT_META[key];
  return `<div class="agent" data-key="${key}">
    <div class="top"><div class="avatar">${m.emoji}</div>
      <div><div class="name">${m.name}</div><div class="role">${m.role}</div></div>
      <div class="state"><span class="dot"></span><span class="state-text">대기</span></div></div>
    <div class="task"></div><div class="thinking"></div><div class="tokens"></div></div>`;
}
function buildTeam() {
  $("#lead-slot").innerHTML = agentCard("lead");
  $("#member-slot").innerHTML = ["researcher", "writer", "notion"].map(agentCard).join("");
}
const STATE_LABEL = { idle: "대기", working: "작업 중", done: "완료", error: "오류" };
function renderAgents() {
  for (const [key, a] of Object.entries(S.job.agents)) {
    const el = document.querySelector(`.agent[data-key="${key}"]`);
    if (!el) continue;
    el.className = `agent ${a.state}`;
    el.querySelector(".state-text").textContent = STATE_LABEL[a.state] || a.state;
    el.querySelector(".task").textContent = a.task;
    el.querySelector(".thinking").textContent = a.state === "working" && a.thinking ? "💭 " + a.thinking.trim() : "";
    const tot = a.input_tokens + a.output_tokens;
    el.querySelector(".tokens").textContent = tot ? `토큰 입력 ${a.input_tokens.toLocaleString()} · 출력 ${a.output_tokens.toLocaleString()}` : "";
  }
}

$("#cancel-btn").addEventListener("click", async () => {
  if (S.job && confirm("진행 중인 외주를 중단할까요?")) await api(`/api/jobs/${S.job.id}/cancel`, { method: "POST" });
});
$("#delete-btn").addEventListener("click", async () => {
  if (S.job && confirm("이 외주 기록을 삭제할까요?")) {
    await api(`/api/jobs/${S.job.id}`, { method: "DELETE" });
    location.hash = "#new";
  }
});

// ---------- documents ----------
function renderTabs() {
  const j = S.job, A = j.artifacts;
  const has = { brief: !!A.brief, research: !!A.research || j.liveActive.researcher, draft: !!A.drafts || j.liveActive.writer, review: !!A.reviews, final: !!j.result || !!j.error };
  document.querySelectorAll("#tabs button").forEach((b) => {
    const t = b.dataset.tab;
    b.classList.toggle("active", t === S.tab);
    const label = b.textContent.replace(/\s*$/, "");
    b.innerHTML = esc(label) + (has[t] && t !== S.tab ? '<span class="n"></span>' : "");
  });
}
$("#tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-tab]");
  if (!b) return;
  S.tab = b.dataset.tab;
  S.tabPinned = ["queued", "running"].includes(S.job.status);
  renderTabs(); renderDoc();
});

const placeholder = (text) => `<div class="placeholder">${text}</div>`;
const live = (label) => `<div class="live-label"><span class="dot"></span>${label}</div>`;

function renderDoc() {
  const j = S.job, A = j.artifacts, doc = $("#doc");
  const nearBottom = doc.scrollHeight - doc.scrollTop - doc.clientHeight < 120;
  let html = "", streaming = false;

  if (S.tab === "brief") {
    const b = A.brief;
    html = !b ? placeholder(j.stage >= 1 && j.status === "running" ? "👔 팀장이 기획서를 작성하고 있습니다…" : "아직 기획서가 없습니다.") : `
      <h1>${esc(b.working_title)}</h1>
      <dl class="meta">
        <dt>관점</dt><dd>${esc(b.angle)}</dd>
        <dt>대상 독자</dt><dd>${esc(b.target_reader)}</dd>
        <dt>톤</dt><dd>${esc(b.tone)}</dd>
        <dt>분량</dt><dd>${esc(b.length)}</dd>
        <dt>키워드</dt><dd>${b.keywords.map((k) => `<span class="pill">${esc(k)}</span>`).join("")}</dd>
      </dl>
      <h3>목차</h3>
      <div class="md"><ol>${b.outline.map((s) => `<li><b>${esc(s.heading)}</b><ul>${s.points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></li>`).join("")}</ol></div>
      <h3>조사 질문</h3><div class="md"><ul>${b.research_questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></div>
      <h3>합격 기준</h3><div class="md"><ul>${b.acceptance_criteria.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></div>
      <div class="card"><b>🔎 자료조사원에게</b><br>${esc(b.research_brief)}</div>
      <div class="card"><b>✍️ 작가에게</b><br>${esc(b.writing_brief)}</div>`;
  } else if (S.tab === "research") {
    if (j.liveActive.researcher) {
      streaming = true;
      html = live("자료조사원이 조사 노트를 작성 중") + (j.live.researcher ? md(j.live.researcher) : placeholder("🔎 웹을 검색하고 있습니다…"));
    } else if (A.research) {
      const r = A.research;
      html = `<div class="card"><b>출처 ${r.sources.length}개</b><div class="md"><ul>${r.sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a></li>`).join("")}</ul></div></div>` + md(r.notes);
    } else html = placeholder("아직 조사 자료가 없습니다.");
  } else if (S.tab === "draft") {
    const drafts = A.drafts || [];
    if (j.liveActive.writer) {
      streaming = true;
      html = live(drafts.length ? `작가가 ${drafts.length}차 수정본을 쓰는 중` : "작가가 초고를 쓰는 중") + (j.live.writer ? md(j.live.writer) : placeholder("✍️ 구상 중…"));
    } else if (drafts.length) {
      const idx = S.draftRound ?? drafts.length - 1;
      const d = drafts[Math.min(idx, drafts.length - 1)];
      html = `<div class="round-tabs">${drafts.map((x, i) => `<button data-round="${i}" class="${i === idx ? "active" : ""}">${x.round === 0 ? "초고" : x.round + "차 수정"}</button>`).join("")}</div>
        <div class="actions"><button class="btn" data-copy="${idx}">Markdown 복사</button><span class="muted">${d.markdown.length.toLocaleString()}자</span></div>` + md(d.markdown);
    } else html = placeholder("아직 원고가 없습니다.");
  } else if (S.tab === "review") {
    const rs = A.reviews || [];
    html = !rs.length ? placeholder(j.stage === 4 ? "👔 팀장이 원고를 검토하고 있습니다…" : "아직 검토 기록이 없습니다.") : rs.map((r, i) => `
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center"><b>${i + 1}차 검토</b>
          <span class="badge ${r.approved ? "done" : "error"}">${r.approved ? "승인" : "수정 요청"}</span></div>
        <div class="score">${r.score}<span class="muted" style="font-size:14px">/10</span></div>
        <p>${esc(r.summary)}</p>
        ${r.strengths.length ? `<b>좋은 점</b><div class="md"><ul>${r.strengths.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${r.issues.length ? `<b>지적 사항</b><div class="md"><ul>${r.issues.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${r.revision_instructions ? `<b>수정 지시</b><p>${esc(r.revision_instructions)}</p>` : ""}
      </div>`).join("");
  } else if (S.tab === "final") {
    const r = j.result;
    if (r) {
      const fin = A.final;
      html = `<div class="card">
          <div class="actions">
            ${r.notion_url ? `<a class="btn primary" href="${esc(r.notion_url)}" target="_blank" rel="noopener">Notion에서 열기 ↗</a>` : ""}
            ${fin ? `<button class="btn" data-copy-final>Markdown 복사</button><button class="btn" data-download>.md 다운로드</button>` : ""}
          </div>
          <dl class="meta" style="margin:0">
            <dt>최종 제목</dt><dd><b>${esc(r.title)}</b></dd>
            <dt>검토 점수</dt><dd>${r.score}/10 (검토 ${r.rounds}회)</dd>
            <dt>분량</dt><dd>${(r.chars || 0).toLocaleString()}자</dd>
            <dt>저장 위치</dt><dd>${r.notion_url ? `<a href="${esc(r.notion_url)}" target="_blank" rel="noopener">${esc(r.notion_url)}</a>` : esc(r.local_path)}</dd>
          </dl></div>
        <h3>👔 팀장의 납품 보고</h3>${md(r.report)}`;
    } else if (j.error) {
      html = `<div class="card" style="border-color:var(--err)"><b style="color:var(--err)">작업이 끝나지 못했습니다</b><p>${esc(j.error)}</p></div>`;
    } else html = placeholder("납품 전입니다. 팀이 작업 중이에요.");
  }

  doc.innerHTML = html;
  if (streaming && nearBottom) doc.scrollTop = doc.scrollHeight;
}

$("#doc").addEventListener("click", async (e) => {
  const j = S.job;
  const round = e.target.closest("[data-round]");
  if (round) { S.draftRound = Number(round.dataset.round); renderDoc(); return; }
  const copy = e.target.closest("[data-copy]");
  if (copy) { await navigator.clipboard.writeText(j.artifacts.drafts[Number(copy.dataset.copy)].markdown); copy.textContent = "복사됨 ✓"; return; }
  if (e.target.closest("[data-copy-final]")) { await navigator.clipboard.writeText(j.artifacts.final.markdown); e.target.textContent = "복사됨 ✓"; return; }
  if (e.target.closest("[data-download]")) {
    const blob = new Blob([j.artifacts.final.markdown], { type: "text/markdown" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${j.artifacts.final.title.replace(/[\\/:*?"<>|]/g, "_")}.md`;
    a.click();
    URL.revokeObjectURL(a.href);
  }
});

// ---------- boot ----------
(async () => {
  await loadStatus();
  route();
  setInterval(loadJobs, 5000);
})();
