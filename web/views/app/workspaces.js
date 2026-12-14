/* Workspace creation, editing, archiving, and switching. */
import { icon } from "../../lib/dom.js";
import { formatDate, formatNumber } from "../../lib/format.js";
import {
  badge, emptyState, errorBlock, formError, loadingBlock, openModal, pageHead,
  queryParams, showFormError, switchField, textField, textareaField,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

const COLORS = [
  ["amber", "Amber"], ["blue", "Blue"], ["green", "Green"],
  ["rose", "Rose"], ["violet", "Violet"], ["slate", "Slate"],
];
const ICONS = ["briefcase", "box", "spark", "target", "send", "shield", "database", "lock"];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function workspaceCard(workspace, activeId) {
  const active = workspace.id === activeId;
  const stats = workspace.stats || {};
  return `<article class="lf-workspace-card${active ? " is-active" : ""}${workspace.archived ? " is-archived" : ""}" data-color="${escapeText(workspace.color || "amber")}">
    <div class="lf-workspace-card-head">
      <span class="lf-workspace-card-icon">${icon(workspace.icon || "briefcase", 20)}</span>
      <div class="lf-workspace-card-title">
        <h3>${escapeText(workspace.name)}</h3>
        <span>${workspace.is_default ? "Default workspace" : escapeText(formatDate(workspace.created_at))}</span>
      </div>
      ${active ? badge("Active", "accent") : workspace.archived ? badge("Archived", "muted") : badge("Available")}
    </div>
    <p class="lf-workspace-card-description">${escapeText(workspace.description || "No description yet. Add one so the workspace switcher explains what belongs here.")}</p>
    <div class="lf-workspace-stats">
      <span><strong>${formatNumber(stats.accounts || 0)}</strong> accounts</span>
      <span><strong>${formatNumber(stats.products || 0)}</strong> products</span>
      <span><strong>${formatNumber(stats.skills || 0)}</strong> skills</span>
      <span><strong>${formatNumber(stats.documents || 0)}</strong> docs</span>
      <span><strong>${formatNumber(stats.icps || 0)}</strong> ICPs</span>
      <span><strong>${formatNumber(stats.awaiting_review || 0)}</strong> review</span>
    </div>
    <div class="lf-workspace-card-meta">
      ${workspace.sender_name || workspace.sender_email ? `<span>Sender: ${escapeText(workspace.sender_name || workspace.sender_email)}</span>` : `<span>Sender identity not set</span>`}
      ${workspace.default_location ? `<span>Location: ${escapeText(workspace.default_location)}</span>` : ""}
    </div>
    <div class="lf-workspace-card-actions">
      ${active ? `<span class="lf-hint">All screens, searches, and AI context currently use this workspace.</span>` : `<button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-switch-workspace="${escapeText(workspace.id)}" ${workspace.archived ? "disabled" : ""}>Switch</button>`}
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-edit-workspace="${escapeText(workspace.id)}">${icon("edit", 13)} Edit</button>
      ${workspace.archived
        ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-restore-workspace="${escapeText(workspace.id)}">Restore</button>`
        : workspace.is_default ? "" : `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-archive-workspace="${escapeText(workspace.id)}">Archive</button>`}
    </div>
  </article>`;
}

function workspaceForm(workspace, { isNew = false } = {}) {
  const data = workspace || {};
  return `<form class="lf-form" id="workspace-form">${formError()}
    ${textField({ name: "name", label: "Workspace name", value: data.name || "", required: true, placeholder: "Software Development Agency" })}
    ${textareaField({ name: "description", label: "Description", value: data.description || "", rows: 2, placeholder: "What this workspace offers and who it targets." })}
    <div class="lf-row">
      <label class="lf-field"><span class="lf-label">Workspace icon</span><select class="lf-select" name="icon">${ICONS.map((name) => `<option value="${name}"${(data.icon || "briefcase") === name ? " selected" : ""}>${name}</option>`).join("")}</select></label>
      <label class="lf-field"><span class="lf-label">Colour</span><select class="lf-select" name="color">${COLORS.map(([value, label]) => `<option value="${value}"${(data.color || "amber") === value ? " selected" : ""}>${label}</option>`).join("")}</select></label>
    </div>
    <div class="lf-form-section-title">Sender identity</div>
    <div class="lf-row">
      ${textField({ name: "sender_name", label: "Sender name", value: data.sender_name || "" })}
      ${textField({ name: "sender_email", label: "Sender email", type: "email", value: data.sender_email || "" })}
    </div>
    <div class="lf-form-section-title">Defaults</div>
    <div class="lf-row">
      ${textField({ name: "default_location", label: "Default location", value: data.default_location || "", placeholder: "Nairobi, Kenya" })}
      ${textField({ name: "currency", label: "Currency", value: data.currency || "KES", max: 8 })}
    </div>
    <div class="lf-row">
      ${textField({ name: "timezone", label: "Timezone", value: data.timezone || "Africa/Nairobi" })}
      ${textField({ name: "owner_name", label: "Owner name", value: data.owner_name || "" })}
    </div>
    ${textField({ name: "owner_email", label: "Owner email", type: "email", value: data.owner_email || "" })}
    ${switchField({ name: "is_default", title: "Default workspace", description: "New sessions use this workspace unless another is selected.", checked: Boolean(data.is_default) })}
    ${isNew ? switchField({ name: "switch_after", title: "Switch to this workspace after creating it", checked: true }) : ""}
    <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">${isNew ? "Create workspace" : "Save workspace"}</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
  </form>`;
}

function bindWorkspaceForm(overlay, close, ctx, workspace, { isNew = false, onDone } = {}) {
  overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
  const form = overlay.querySelector("#workspace-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const payload = {
      name: values.get("name"),
      description: values.get("description"),
      icon: values.get("icon"),
      color: values.get("color"),
      sender_name: values.get("sender_name"),
      sender_email: values.get("sender_email"),
      default_location: values.get("default_location"),
      currency: values.get("currency"),
      timezone: values.get("timezone"),
      owner_name: values.get("owner_name"),
      owner_email: values.get("owner_email"),
      is_default: values.get("is_default") === "on",
    };
    try {
      let created = null;
      if (isNew) created = (await ctx.api("/api/workspaces", { method: "POST", body: payload })).workspace;
      else await ctx.api(`/api/workspaces/${encodeURIComponent(workspace.id)}`, { method: "PUT", body: payload });
      close();
      await ctx.refreshShell();
      if (created && values.get("switch_after") === "on") {
        await ctx.switchWorkspace(created.id);
      } else {
        await onDone?.();
      }
    } catch (error) {
      showFormError(form, error.message);
    }
  });
}

export async function renderWorkspaces(root, ctx) {
  const params = queryParams();
  root.innerHTML = loadingBlock("Loading workspaces", 2);
  let payload;
  try {
    payload = await ctx.api("/api/workspaces", { workspaceId: "" });
  } catch (error) {
    root.innerHTML = errorBlock("Workspaces could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderWorkspaces(root, ctx), { once: true });
    return;
  }
  const list = payload.workspaces || [];
  const activeId = ctx.workspace?.id;
  root.innerHTML = `
    ${pageHead({
      eyebrow: "My Business",
      title: "Workspaces",
      subtitle: "Your business activities deserve separate workspaces. Products, skills, knowledge, ICPs, campaigns, accounts, and AI context never cross workspace boundaries.",
      actions: `<button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="new-workspace">${icon("plus", 14)} Create Workspace</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Workspaces" }],
    })}
    <div class="lf-workspace-banner">
      <div><strong>One application, unrelated business offerings.</strong><span>Example: a software agency, a marketing practice, an IT support business, and an individual consultant each keep their own catalog and evidence.</span></div>
      <span class="lf-badge lf-badge--accent">Active: ${escapeText(ctx.workspace?.name || "—")}</span>
    </div>
    ${list.length ? `<div class="lf-workspace-grid">${list.map((workspace) => workspaceCard(workspace, activeId)).join("")}</div>` : emptyState({
      title: "Your business activities deserve separate workspaces.",
      body: "Create a workspace for each unrelated offering, product catalog, or professional profile.",
      action: `<button type="button" class="lf-btn lf-btn--primary" id="empty-new-workspace">Create Workspace</button>`,
      iconName: "box",
    })}`;

  const openCreate = () => openModal({
    title: "Create workspace",
    size: "lg",
    body: workspaceForm(null, { isNew: true }),
    onMount(overlay, close) {
      bindWorkspaceForm(overlay, close, ctx, null, {
        isNew: true,
        onDone: () => renderWorkspaces(root, ctx),
      });
    },
  });
  root.querySelector("#new-workspace")?.addEventListener("click", openCreate);
  root.querySelector("#empty-new-workspace")?.addEventListener("click", openCreate);
  if (params.get("new") === "1") openCreate();

  root.querySelectorAll("[data-switch-workspace]").forEach((button) => {
    button.addEventListener("click", async () => {
      await ctx.switchWorkspace(button.dataset.switchWorkspace);
    });
  });
  root.querySelectorAll("[data-edit-workspace]").forEach((button) => {
    button.addEventListener("click", () => {
      const workspace = list.find((item) => item.id === button.dataset.editWorkspace);
      if (!workspace) return;
      openModal({
        title: `Edit ${workspace.name}`, size: "lg", body: workspaceForm(workspace),
        onMount(overlay, close) {
          bindWorkspaceForm(overlay, close, ctx, workspace, {
            onDone: () => renderWorkspaces(root, ctx),
          });
        },
      });
    });
  });
  root.querySelectorAll("[data-archive-workspace]").forEach((button) => {
    button.addEventListener("click", async () => {
      const workspace = list.find((item) => item.id === button.dataset.archiveWorkspace);
      if (!workspace) return;
      const confirmed = await showConfirm(`Archive “${workspace.name}”? Its data is preserved but it cannot be selected until restored.`, {
        title: "Archive workspace", okLabel: "Archive", kind: "warning",
      });
      if (!confirmed) return;
      try {
        await ctx.api(`/api/workspaces/${encodeURIComponent(workspace.id)}`, { method: "DELETE" });
        await ctx.refreshShell();
        await renderWorkspaces(root, ctx);
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
  root.querySelectorAll("[data-restore-workspace]").forEach((button) => {
    button.addEventListener("click", async () => {
      try {
        await ctx.api(`/api/workspaces/${encodeURIComponent(button.dataset.restoreWorkspace)}/restore`, { method: "POST", body: {} });
        await ctx.refreshShell();
        await renderWorkspaces(root, ctx);
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
}
