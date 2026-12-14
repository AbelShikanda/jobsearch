/* Sales pipeline board with drag-to-stage updates. */
import { icon } from "../../lib/dom.js";
import { formatDate, formatNumber, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, loadingBlock, pageHead,
  toneForScore, workspaceLine,
} from "./shared.js";
import { showAlert } from "../../lib/alert.js";

const STAGES = ["discovered", "qualified", "contacted", "replied", "meeting", "won", "lost"];
const STAGE_TONES = {
  qualified: "success", contacted: "accent", replied: "accent",
  meeting: "accent", won: "success", lost: "danger",
};
const state = { accounts: [], dragging: null, query: "" };

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function cardMarkup(account) {
  return `<a class="lf-pipeline-card${state.dragging === account.id ? " is-dragging" : ""}"
    href="/accounts/${encodeURIComponent(account.id)}" draggable="true"
    data-id="${escapeText(account.id)}" data-stage="${escapeText(account.stage)}">
    <span class="lf-pipeline-card-top">
      <strong>${escapeText(account.name)}</strong>
      <span class="lf-score-pill lf-score-pill--${toneForScore(account.lead_score)}">${formatNumber(account.lead_score)}</span>
    </span>
    <span class="lf-pipeline-card-meta">
      ${account.domain ? `<span>${escapeText(account.domain)}</span>` : ""}
      ${account.location ? `<span>${escapeText(account.location)}</span>` : ""}
    </span>
    <span class="lf-pipeline-card-counts">
      <span>${formatNumber(account.contact_count || 0)} contacts</span>
      <span>${formatNumber(account.signal_count || 0)} signals</span>
      ${account.next_follow_up ? `<span>${icon("target", 10)} ${escapeText(formatDate(account.next_follow_up))}</span>` : ""}
    </span>
  </a>`;
}

function column(stage) {
  const accounts = state.accounts.filter((account) => account.stage === stage);
  return `<section class="lf-pipeline-column" data-stage="${stage}">
    <header class="lf-pipeline-column-head">
      ${badge(titleCase(stage), STAGE_TONES[stage] || "")}
      <span>${formatNumber(accounts.length)}</span>
    </header>
    <div class="lf-pipeline-drop" data-stage="${stage}">
      ${accounts.length ? accounts.map(cardMarkup).join("") : `<div class="lf-pipeline-empty">Drop a lead here</div>`}
    </div>
  </section>`;
}

function board() {
  return `<div class="lf-pipeline-wrap"><div class="lf-pipeline-board">${STAGES.map(column).join("")}</div></div>`;
}

function stats() {
  const total = state.accounts.length;
  const qualified = state.accounts.filter((account) => account.stage === "qualified").length;
  const inConversation = state.accounts.filter((account) => ["contacted", "replied", "meeting"].includes(account.stage)).length;
  const won = state.accounts.filter((account) => account.stage === "won").length;
  return `<div class="lf-mini-stats">
    <div><strong>${formatNumber(total)}</strong><span>Accounts in board</span></div>
    <div><strong>${formatNumber(qualified)}</strong><span>Qualified</span></div>
    <div><strong>${formatNumber(inConversation)}</strong><span>In conversation</span></div>
    <div><strong>${formatNumber(won)}</strong><span>Won</span></div>
  </div>`;
}

function applyFilter() {
  if (!state.query.trim()) return state.accounts;
  const needle = state.query.trim().toLowerCase();
  return state.accounts.filter((account) => [account.name, account.domain, account.location, account.category]
    .some((value) => String(value || "").toLowerCase().includes(needle)));
}

function renderBoard(root) {
  const wrap = root.querySelector("#pipeline-board-root");
  if (!wrap) return;
  const filtered = applyFilter();
  const saved = state.accounts;
  state.accounts = filtered;
  wrap.innerHTML = board();
  state.accounts = saved;
  bindBoard(root);
}

async function move(root, ctx, accountId, stage) {
  const account = state.accounts.find((item) => item.id === accountId);
  if (!account || account.stage === stage) return;
  try {
    await ctx.api(`/api/accounts/${encodeURIComponent(accountId)}/stage`, {
      method: "POST", body: { stage },
    });
    await loadBoard(root, ctx);
    await ctx.refreshShell();
  } catch (error) {
    showAlert(error.message || "Could not move that account.");
  }
}

function bindBoard(root) {
  const board = root.querySelector("#pipeline-board-root");
  if (!board || board.dataset.bound) return;
  board.dataset.bound = "1";
  board.addEventListener("dragstart", (event) => {
    const card = event.target.closest(".lf-pipeline-card");
    if (!card) return;
    state.dragging = card.dataset.id;
    card.classList.add("is-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", state.dragging);
  });
  board.addEventListener("dragend", (event) => {
    event.target.closest(".lf-pipeline-card")?.classList.remove("is-dragging");
    state.dragging = null;
    board.querySelectorAll(".lf-pipeline-column.is-over").forEach((node) => node.classList.remove("is-over"));
  });
  board.addEventListener("dragover", (event) => {
    const column = event.target.closest(".lf-pipeline-drop");
    if (!column) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    column.closest(".lf-pipeline-column")?.classList.add("is-over");
  });
  board.addEventListener("dragleave", (event) => {
    const column = event.target.closest(".lf-pipeline-drop");
    if (!column || column.contains(event.relatedTarget)) return;
    column.closest(".lf-pipeline-column")?.classList.remove("is-over");
  });
  board.addEventListener("drop", async (event) => {
    const column = event.target.closest(".lf-pipeline-drop");
    if (!column) return;
    event.preventDefault();
    const accountId = event.dataTransfer.getData("text/plain") || state.dragging;
    column.closest(".lf-pipeline-column")?.classList.remove("is-over");
    await move(root, root._lfCtx, accountId, column.dataset.stage);
  });
}

async function loadBoard(root, ctx) {
  root._lfCtx = ctx;
  const payload = await ctx.api("/api/accounts?limit=1000&sort=lead_desc");
  state.accounts = payload.accounts || [];
  renderBoard(root);
  const statsNode = root.querySelector("#pipeline-stats");
  if (statsNode) {
    const saved = state.accounts;
    state.accounts = applyFilter();
    statsNode.innerHTML = stats();
    state.accounts = saved;
  }
}

export async function renderPipeline(root, ctx) {
  root.innerHTML = loadingBlock("Loading pipeline", 3);
  try {
    const payload = await ctx.api("/api/accounts?limit=1000&sort=lead_desc");
    state.accounts = payload.accounts || [];
  } catch (error) {
    root.innerHTML = errorBlock("Pipeline could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderPipeline(root, ctx), { once: true });
    return;
  }
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Acquisition",
      title: "Sales Pipeline",
      subtitle: "Move the conversation. Drag an account between stages or open it to review evidence, contacts, signals, and draft pitches.",
      actions: `<input class="lf-input lf-input--sm" type="search" id="pipeline-search" placeholder="Filter this board…">
        <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts">Accounts & Results</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Sales Pipeline" }],
    })}
    ${workspaceLine(ctx)}
    <div id="pipeline-stats">${stats()}</div>
    <div id="pipeline-board-root">${board()}</div>
    <div class="lf-hint lf-pipeline-hint">Drag a card to change its stage, or click it to open the account. Suppressed contacts still block outreach stages in the API.</div>`;

  root.querySelector("#pipeline-search")?.addEventListener("input", (event) => {
    state.query = event.target.value;
    renderBoard(root);
    const statsNode = root.querySelector("#pipeline-stats");
    if (statsNode) {
      const saved = state.accounts;
      state.accounts = applyFilter();
      statsNode.innerHTML = stats();
      state.accounts = saved;
    }
  });
  await loadBoard(root, ctx);
}
