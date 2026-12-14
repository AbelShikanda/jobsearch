/* Products, services, and skill-based offerings. */
import { icon } from "../../lib/dom.js";
import { formatNumber, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, formError, loadingBlock, openModal,
  pageHead, queryParams, showFormError, textField, textareaField,
  switchField, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

const TYPES = [["product", "Product"], ["service", "Service"], ["skill", "Skill-based offering"]];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function chips(items, tone = "") {
  return (items || []).map((item) => badge(item, tone)).join(" ");
}

function productCard(product) {
  return `<article class="lf-entity-card${product.active ? "" : " is-archived"}">
    <div class="lf-entity-card-head">
      <div>
        <div class="lf-entity-kicker">${escapeText(titleCase(product.type))}</div>
        <h3>${escapeText(product.name)}</h3>
      </div>
      ${product.active ? badge("Active", "success") : badge("Inactive", "muted")}
    </div>
    <p class="lf-entity-description">${escapeText(product.description || "No description yet.")}</p>
    ${product.features?.length ? `<div class="lf-chip-list">${chips(product.features)}</div>` : ""}
    <div class="lf-entity-meta">
      ${product.pricing ? `<span><strong>${escapeText(product.pricing)}</strong></span>` : ""}
      ${product.target_customers ? `<span>For ${escapeText(product.target_customers)}</span>` : ""}
      ${product.skill_ids?.length ? `<span>${formatNumber(product.skill_ids.length)} linked skill(s)</span>` : ""}
      ${product.document_ids?.length ? `<span>${formatNumber(product.document_ids.length)} knowledge document(s)</span>` : ""}
    </div>
    <div class="lf-entity-actions">
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-edit-product="${escapeText(product.id)}">${icon("edit", 13)} Edit</button>
      ${product.active ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-archive-product="${escapeText(product.id)}">Archive</button>` : ""}
    </div>
  </article>`;
}

function productForm(product) {
  const data = product || {};
  return `<form class="lf-form" id="product-form">${formError()}
    <div class="lf-row">
      ${textField({ name: "name", label: "Name", value: data.name || "", required: true, placeholder: "Automation Retainer" })}
      <label class="lf-field"><span class="lf-label">Type</span><select class="lf-select" name="type">${TYPES.map(([value, label]) => `<option value="${value}"${(data.type || "service") === value ? " selected" : ""}>${label}</option>`).join("")}</select></label>
    </div>
    ${textareaField({ name: "description", label: "Description", value: data.description || "", rows: 3 })}
    ${textareaField({ name: "features", label: "Features (one per line)", value: (data.features || []).join("\n"), rows: 3 })}
    ${textareaField({ name: "benefits", label: "Benefits (one per line)", value: (data.benefits || []).join("\n"), rows: 3 })}
    ${textField({ name: "pricing", label: "Pricing", value: data.pricing || "", placeholder: "From KES 45,000 / month" })}
    ${textareaField({ name: "target_customers", label: "Target customers", value: data.target_customers || "", rows: 2 })}
    ${textareaField({ name: "industry_relevance", label: "Industry relevance (one per line)", value: (data.industry_relevance || []).join("\n"), rows: 2 })}
    <div class="lf-row">
      ${textField({ name: "skill_ids", label: "Related skill IDs (one per line)", value: (data.skill_ids || []).join("\n") })}
      ${textField({ name: "document_ids", label: "Supporting knowledge document IDs (one per line)", value: (data.document_ids || []).join("\n") })}
    </div>
    ${textareaField({ name: "pitch", label: "Sales pitch", value: data.pitch || "", rows: 3 })}
    ${switchField({ name: "active", title: "Active offering", description: "Inactive products are hidden from pitch generation.", checked: data.active !== false })}
    <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">${product ? "Save product" : "Create product"}</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
  </form>`;
}

function listValue(value) {
  return String(value || "").split(/\n|,/).map((item) => item.trim()).filter(Boolean);
}

function bindProductForm(overlay, close, ctx, product, onDone) {
  overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
  const form = overlay.querySelector("#product-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const payload = {
      name: values.get("name"),
      type: values.get("type"),
      description: values.get("description"),
      features: listValue(values.get("features")),
      benefits: listValue(values.get("benefits")),
      pricing: values.get("pricing"),
      target_customers: values.get("target_customers"),
      industry_relevance: listValue(values.get("industry_relevance")),
      skill_ids: listValue(values.get("skill_ids")),
      document_ids: listValue(values.get("document_ids")),
      pitch: values.get("pitch"),
      active: values.get("active") === "on",
    };
    try {
      if (product) await ctx.api(`/api/products/${encodeURIComponent(product.id)}`, { method: "PUT", body: payload });
      else await ctx.api("/api/products", { method: "POST", body: payload });
      close();
      await onDone?.();
    } catch (error) {
      showFormError(form, error.message);
    }
  });
}

export async function renderProducts(root, ctx) {
  const params = queryParams();
  root.innerHTML = loadingBlock("Loading products", 2);
  let payload;
  try {
    payload = await ctx.api("/api/products");
    await ctx.api("/api/knowledge").catch(() => null);
  } catch (error) {
    root.innerHTML = errorBlock("Products could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderProducts(root, ctx), { once: true });
    return;
  }
  const products = payload.products || [];
  const active = products.filter((product) => product.active).length;
  root.innerHTML = `
    ${pageHead({
      eyebrow: "My Business",
      title: "Products & Services",
      subtitle: "Define what this workspace sells. These offerings are the only products the pitch generator may use.",
      actions: `<button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="new-product">${icon("plus", 14)} Add Product</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Products & Services" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-mini-stats">
      <div><strong>${formatNumber(products.length)}</strong><span>Total offerings</span></div>
      <div><strong>${formatNumber(active)}</strong><span>Active</span></div>
      <div><strong>${formatNumber(products.filter((product) => product.type === "product").length)}</strong><span>Products</span></div>
      <div><strong>${formatNumber(products.filter((product) => product.type === "service").length)}</strong><span>Services</span></div>
    </div>
    ${products.length ? `<div class="lf-entity-grid">${products.map(productCard).join("")}</div>` : emptyState({
      title: "No products or services yet",
      body: "Add the offerings this workspace sells so LeadForge can match them to real business needs.",
      action: `<button type="button" class="lf-btn lf-btn--primary" id="empty-new-product">Add your first product</button>`,
      iconName: "box",
    })}`;

  const openCreate = () => openModal({
    title: "Add product or service",
    size: "lg",
    body: productForm(null),
    onMount(overlay, close) {
      bindProductForm(overlay, close, ctx, null, async () => {
        await renderProducts(root, ctx);
        await ctx.refreshShell();
      });
    },
  });
  root.querySelector("#new-product")?.addEventListener("click", openCreate);
  root.querySelector("#empty-new-product")?.addEventListener("click", openCreate);
  if (params.get("new") === "1") openCreate();

  root.querySelectorAll("[data-edit-product]").forEach((button) => {
    button.addEventListener("click", () => {
      const product = products.find((item) => item.id === button.dataset.editProduct);
      if (!product) return;
      openModal({
        title: `Edit ${product.name}`,
        size: "lg",
        body: productForm(product),
        onMount(overlay, close) {
          bindProductForm(overlay, close, ctx, product, async () => {
            await renderProducts(root, ctx);
            await ctx.refreshShell();
          });
        },
      });
    });
  });
  root.querySelectorAll("[data-archive-product]").forEach((button) => {
    button.addEventListener("click", async () => {
      const product = products.find((item) => item.id === button.dataset.archiveProduct);
      if (!product) return;
      const confirmed = await showConfirm(`Archive “${product.name}”? It will no longer be used in pitches.`, {
        title: "Archive product", okLabel: "Archive", kind: "warning",
      });
      if (!confirmed) return;
      try {
        await ctx.api(`/api/products/${encodeURIComponent(product.id)}`, { method: "DELETE" });
        await renderProducts(root, ctx);
        await ctx.refreshShell();
      } catch (error) {
        showAlert(error.message);
      }
    });
  });

  const focusId = params.get("product");
  if (focusId) {
    const product = products.find((item) => item.id === focusId);
    if (product) {
      openModal({
        title: `Edit ${product.name}`,
        size: "lg",
        body: productForm(product),
        onMount(overlay, close) {
          bindProductForm(overlay, close, ctx, product, async () => {
            await renderProducts(root, ctx);
            await ctx.refreshShell();
          });
        },
      });
    }
  }
}
