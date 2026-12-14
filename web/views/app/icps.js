/* Ideal customer profiles scoped to the active workspace. */
import { icon } from "../../lib/dom.js";
import { formatNumber } from "../../lib/format.js";
import {
  badge, emptyState, errorBlock, formError, loadingBlock, openModal, pageHead,
  queryParams, showFormError, switchField, textField, textareaField, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function listValue(value) {
  return String(value || "").split(/\n|,/).map((item) => item.trim()).filter(Boolean);
}

function icpCard(icp) {
  return `<article class="lf-entity-card">
    <div class="lf-entity-card-head">
      <div><div class="lf-entity-kicker">Ideal Customer Profile</div><h3>${escapeText(icp.name)}</h3></div>
      <div>${icp.is_default ? badge("Default", "accent") : ""} ${badge(`Threshold ${icp.qualification_threshold}`, "muted")}</div>
    </div>
    <div class="lf-icp-grid">
      <div><span>Categories</span><p>${escapeText((icp.categories || []).join(", ") || "Any")}</p></div>
      <div><span>Locations</span><p>${escapeText((icp.locations || []).join(", ") || "Any")}</p></div>
      <div><span>Priority signals</span><p>${escapeText((icp.signals || []).join(", ") || "Any")}</p></div>
      <div><span>Disqualifiers</span><p>${escapeText((icp.disqualifiers || []).join(", ") || "None")}</p></div>
    </div>
    <div class="lf-entity-meta"><span>${formatNumber(icp.campaign_count || 0)} campaign(s)</span></div>
    <div class="lf-entity-actions">
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-edit-icp="${escapeText(icp.id)}">${icon("edit", 13)} Edit</button>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-icp="${escapeText(icp.id)}">${icon("trash", 13)} Delete</button>
      <a class="lf-btn lf-btn--ghost lf-btn--sm" href="/discover?icp=${encodeURIComponent(icp.id)}">Use in discovery</a>
    </div>
  </article>`;
}

function icpForm(icp) {
  const data = icp || {};
  return `<form class="lf-form" id="icp-form">${formError()}
    ${textField({ name: "name", label: "Profile name", value: data.name || "", required: true, placeholder: "Nairobi logistics operators" })}
    <div class="lf-row">
      ${textField({ name: "qualification_threshold", label: "Qualification threshold", type: "number", value: data.qualification_threshold ?? 45, min: 0, max: 100 })}
      ${switchField({ name: "is_default", title: "Default ICP", description: "Used when a campaign or discovery run has no ICP selected.", checked: Boolean(data.is_default) })}
    </div>
    ${textareaField({ name: "categories", label: "Target categories (one per line)", value: (data.categories || []).join("\n"), rows: 3 })}
    ${textareaField({ name: "locations", label: "Target locations (one per line)", value: (data.locations || []).join("\n"), rows: 2 })}
    ${textareaField({ name: "signals", label: "Buying signals to prioritise (one per line)", value: (data.signals || []).join("\n"), rows: 2 })}
    ${textareaField({ name: "disqualifiers", label: "Disqualifiers (one per line)", value: (data.disqualifiers || []).join("\n"), rows: 2 })}
    <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">${icp ? "Save ICP" : "Create ICP"}</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
  </form>`;
}

function bindIcpForm(overlay, close, ctx, icp, onDone) {
  overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
  const form = overlay.querySelector("#icp-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const payload = {
      name: values.get("name"),
      qualification_threshold: values.get("qualification_threshold"),
      is_default: values.get("is_default") === "on",
      categories: listValue(values.get("categories")),
      locations: listValue(values.get("locations")),
      signals: listValue(values.get("signals")),
      disqualifiers: listValue(values.get("disqualifiers")),
    };
    try {
      if (icp) await ctx.api(`/api/icps/${encodeURIComponent(icp.id)}`, { method: "PUT", body: payload });
      else await ctx.api("/api/icps", { method: "POST", body: payload });
      close();
      await onDone?.();
    } catch (error) {
      showFormError(form, error.message);
    }
  });
}

export async function renderIcps(root, ctx) {
  const params = queryParams();
  root.innerHTML = loadingBlock("Loading ideal customer profiles", 2);
  let payload;
  try {
    payload = await ctx.api("/api/icps");
  } catch (error) {
    root.innerHTML = errorBlock("ICP list could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderIcps(root, ctx), { once: true });
    return;
  }
  const icps = payload.icps || [];
  root.innerHTML = `
    ${pageHead({
      eyebrow: "My Business",
      title: "Ideal Customer Profiles",
      subtitle: "ICP rules are workspace-specific. Scoring uses them to explain fit, disqualification, and qualification thresholds.",
      actions: `<button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="new-icp">${icon("plus", 14)} Add ICP</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Ideal Customer Profiles" }],
    })}
    ${workspaceLine(ctx)}
    ${icps.length ? `<div class="lf-entity-grid">${icps.map(icpCard).join("")}</div>` : emptyState({
      title: "No ideal customer profile yet",
      body: "Define the industries, locations, signals, and disqualifiers that make a business relevant to this workspace.",
      action: `<button type="button" class="lf-btn lf-btn--primary" id="empty-new-icp">Create your first ICP</button>`,
      iconName: "target",
    })}`;
  const openCreate = () => openModal({
    title: "Add ideal customer profile",
    size: "lg",
    body: icpForm(null),
    onMount(overlay, close) {
      bindIcpForm(overlay, close, ctx, null, async () => {
        await renderIcps(root, ctx);
        await ctx.refreshShell();
      });
    },
  });
  root.querySelector("#new-icp")?.addEventListener("click", openCreate);
  root.querySelector("#empty-new-icp")?.addEventListener("click", openCreate);
  if (params.get("new") === "1") openCreate();
  root.querySelectorAll("[data-edit-icp]").forEach((button) => {
    button.addEventListener("click", () => {
      const icp = icps.find((item) => item.id === button.dataset.editIcp);
      if (!icp) return;
      openModal({
        title: `Edit ${icp.name}`, size: "lg", body: icpForm(icp),
        onMount(overlay, close) {
          bindIcpForm(overlay, close, ctx, icp, async () => {
            await renderIcps(root, ctx);
            await ctx.refreshShell();
          });
        },
      });
    });
  });
  root.querySelectorAll("[data-delete-icp]").forEach((button) => {
    button.addEventListener("click", async () => {
      const icp = icps.find((item) => item.id === button.dataset.deleteIcp);
      if (!icp) return;
      const confirmed = await showConfirm(`Delete “${icp.name}”? Campaigns keep their accounts but lose this ICP link.`, {
        title: "Delete ICP", okLabel: "Delete", kind: "danger",
      });
      if (!confirmed) return;
      try {
        await ctx.api(`/api/icps/${encodeURIComponent(icp.id)}`, { method: "DELETE" });
        await renderIcps(root, ctx);
        await ctx.refreshShell();
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
}
