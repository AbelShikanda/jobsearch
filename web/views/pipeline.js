/* Pipeline board grouped by lead stage. */

import { api } from "../lib/api.js";
import { esc, icon, qs, toast } from "../lib/dom.js";
import { formatDate, formatNumber, titleCase } from "../lib/format.js";

const STAGES = [
  "discovered", "qualified", "contacted", "replied", "meeting", "won", "lost",
];
const STAGE_TONES = {
  qualified: "success",
  contacted: "accent",
  replied: "accent",
  meeting: "accent",
  won: "success",
  lost: "danger",
};

const state = {
  accounts: [],
  workspace: null,
  draggingId: null,
  error: "",
};

function badge(text, tone = "") {
  return `<span class="lf-badge${tone ? ` lf-badge--${tone}` : ""}">${esc(text)}</span>`;
}

function scoreTone(score) {
  if (score >= 70) return "success";
  if (score >= 45) return "accent";
  if (score > 0) return "warning";
  return "";
}

function loadingBlock() {
  return `
    <div class="lf-loading" aria-label="Loading pipeline" aria-busy="true">
      <div class="lf-skeleton"></div>
      <div class="lf-skeleton"></div>
    </div>`;
}

function errorBlock(message) {
  return `
    <div class="lf-error-box" role="alert">
      <div class="lf-error-title">Pipeline could not load</div>
      <p>${esc(message || "The local server did not respond.")}</p>
      <button type="button" class="lf-btn lf-btn--primary" data-action="retry">Retry</button>
    </div>`;
}

function card(account) {
  return `
    <a class="lf-pipeline-card${state.draggingId === account.id ? " is-dragging" : ""}"
      href="/#${esc(account.id)}" draggable="true"
      data-id="${esc(account.id)}" data-stage="${esc(account.stage)}">
      <span class="lf-pipeline-card-top">
        <strong>${esc(account.name)}</strong>
        <span class="lf-pipeline-card-score lf-lead-score--${scoreTone(account.lead_score)}">${formatNumber(account.lead_score)}</span>
      </span>
      <span class="lf-pipeline-card-meta">
        ${account.domain ? `<span>${esc(account.domain)}</span>` : ""}
        ${account.location ? `<span>${esc(account.location)}</span>` : ""}
      </span>
      <span class="lf-pipeline-card-counts">
        <span>${formatNumber(account.contact_count || 0)} contacts</span>
        <span>${formatNumber(account.signal_count || 0)} signals</span>
        ${account.next_follow_up ? `<span>${icon("target", 11)} ${esc(formatDate(account.next_follow_up))}</span>` : ""}
      </span>
    </a>`;
}

function column(stage) {
  const accounts = state.accounts.filter((account) => account.stage === stage);
  const cards = accounts.length
    ? accounts.map(card).join("")
    : `<div class="lf-pipeline-empty">Drop a lead here</div>`;
  return `
    <section class="lf-pipeline-column" data-stage="${stage}">
      <header class="lf-pipeline-column-head">
        ${badge(titleCase(stage), STAGE_TONES[stage] || "")}
        <span>${formatNumber(accounts.length)}</span>
      </header>
      <div class="lf-pipeline-drop" data-stage="${stage}">${cards}</div>
    </section>`;
}

function stats() {
  const qualified = state.accounts.filter((account) => account.stage === "qualified").length;
  const active = state.accounts.filter((account) => (
    ["contacted", "replied", "meeting", "won"].includes(account.stage)
  )).length;
  return `
    <div class="lf-setup-stats">
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("database", 18)}</span><div><strong>${formatNumber(state.accounts.length)}</strong><span>Leads</span></div></div>
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("check", 18)}</span><div><strong>${formatNumber(qualified)}</strong><span>Qualified</span></div></div>
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("send", 18)}</span><div><strong>${formatNumber(active)}</strong><span>In conversation</span></div></div>
      <div class="lf-setup-stat"><span class="lf-setup-stat-icon">${icon("spark", 18)}</span><div><strong>${formatNumber(state.accounts.filter((account) => account.stage === "won").length)}</strong><span>Won</span></div></div>
    </div>`;
}

function markup() {
  return `
    ${stats()}
    <div class="lf-pipeline-wrap">
      <div class="lf-pipeline-board">
        ${STAGES.map(column).join("")}
      </div>
    </div>
    <div class="lf-hint lf-pipeline-hint">Drag a card to change its stage, or click to open the lead.</div>`;
}

function render() {
  const root = qs("#pipeline-root");
  if (root) root.innerHTML = markup();
}

async function load(root) {
  try {
    const [list, workspaces] = await Promise.all([
      api("/api/accounts?limit=500"),
      api("/api/workspaces").catch(() => null),
    ]);
    state.accounts = list.accounts || [];
    state.workspace = workspaces?.workspaces?.find(
      (item) => item.id === workspaces.current_workspace_id,
    ) || workspaces?.workspaces?.[0] || null;
    const name = qs("#lf-workspace-name");
    if (name && state.workspace) name.textContent = state.workspace.name;
    root.innerHTML = markup();
    if (!root.dataset.pipelineBound) {
      bind(root);
      root.dataset.pipelineBound = "1";
    }
  } catch (error) {
    root.innerHTML = errorBlock(error.message);
    root.querySelector('[data-action="retry"]')?.addEventListener(
      "click", () => load(root), { once: true },
    );
  }
}

async function move(accountId, stage, cardNode) {
  if (!accountId || !stage) return;
  const account = state.accounts.find((item) => item.id === accountId);
  if (!account || account.stage === stage) return;
  cardNode?.classList.add("is-moving");
  try {
    await api(`/api/accounts/${encodeURIComponent(accountId)}/stage`, {
      method: "POST",
      body: { stage },
    });
    await load(qs("#pipeline-root"));
    toast(`Moved to ${titleCase(stage)}.`, "success");
  } catch (error) {
    cardNode?.classList.remove("is-moving");
    toast(error.message || "Could not move that lead.", "danger");
  }
}

function bind(root) {
  root.addEventListener("dragstart", (event) => {
    const cardNode = event.target.closest(".lf-pipeline-card");
    if (!cardNode) return;
    state.draggingId = cardNode.dataset.id;
    cardNode.classList.add("is-dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", state.draggingId);
  });

  root.addEventListener("dragend", (event) => {
    const cardNode = event.target.closest(".lf-pipeline-card");
    if (cardNode) cardNode.classList.remove("is-dragging");
    state.draggingId = null;
    root.querySelectorAll(".lf-pipeline-column.is-over").forEach(
      (node) => node.classList.remove("is-over"),
    );
  });

  root.addEventListener("dragover", (event) => {
    const column = event.target.closest(".lf-pipeline-drop");
    if (!column) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "move";
    column.closest(".lf-pipeline-column")?.classList.add("is-over");
  });

  root.addEventListener("dragleave", (event) => {
    const column = event.target.closest(".lf-pipeline-drop");
    if (!column) return;
    if (column.contains(event.relatedTarget)) return;
    column.closest(".lf-pipeline-column")?.classList.remove("is-over");
  });

  root.addEventListener("drop", async (event) => {
    const column = event.target.closest(".lf-pipeline-drop");
    if (!column) return;
    event.preventDefault();
    const accountId = event.dataTransfer.getData("text/plain") || state.draggingId;
    const stage = column.dataset.stage;
    const cardNode = root.querySelector(`.lf-pipeline-card[data-id="${CSS.escape(accountId)}"]`);
    column.closest(".lf-pipeline-column")?.classList.remove("is-over");
    await move(accountId, stage, cardNode);
  });
}

export async function renderPipeline(root) {
  if (!root) return;
  root.innerHTML = loadingBlock();
  await load(root);
}
