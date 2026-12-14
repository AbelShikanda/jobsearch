/* Workspace skills and capabilities. */
import { icon } from "../../lib/dom.js";
import { formatNumber, titleCase } from "../../lib/format.js";
import {
  badge, emptyState, errorBlock, formError, loadingBlock, openModal, pageHead,
  queryParams, showFormError, textField, textareaField, switchField,
  workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

const PROFICIENCY = ["beginner", "intermediate", "advanced", "expert"];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function skillCard(skill) {
  return `<article class="lf-entity-card${skill.active ? "" : " is-archived"}">
    <div class="lf-entity-card-head">
      <div><div class="lf-entity-kicker">${escapeText(skill.category || "Uncategorised")}</div><h3>${escapeText(skill.name)}</h3></div>
      ${badge(titleCase(skill.proficiency), skill.proficiency === "expert" ? "success" : skill.proficiency === "advanced" ? "accent" : "")}
    </div>
    <p class="lf-entity-description">${escapeText(skill.description || "No description yet.")}</p>
    ${skill.capabilities?.length ? `<div class="lf-chip-list">${skill.capabilities.map((item) => badge(item)).join(" ")}</div>` : ""}
    ${skill.experience ? `<div class="lf-entity-note">${escapeText(skill.experience)}</div>` : ""}
    <div class="lf-entity-meta">
      ${skill.document_ids?.length ? `<span>${formatNumber(skill.document_ids.length)} knowledge document(s)</span>` : ""}
      ${skill.product_ids?.length ? `<span>${formatNumber(skill.product_ids.length)} linked product(s)</span>` : ""}
      ${skill.project_refs?.length ? `<span>${formatNumber(skill.project_refs.length)} project reference(s)</span>` : ""}
    </div>
    <div class="lf-entity-actions">
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-edit-skill="${escapeText(skill.id)}">${icon("edit", 13)} Edit</button>
      <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-delete-skill="${escapeText(skill.id)}">${icon("trash", 13)} Delete</button>
    </div>
  </article>`;
}

function skillForm(skill) {
  const data = skill || {};
  return `<form class="lf-form" id="skill-form">${formError()}
    <div class="lf-row">
      ${textField({ name: "name", label: "Skill name", value: data.name || "", required: true, placeholder: "Python Development" })}
      ${textField({ name: "category", label: "Category", value: data.category || "", placeholder: "Software Engineering" })}
    </div>
    ${textareaField({ name: "description", label: "Description", value: data.description || "", rows: 3, placeholder: "Backend development, automation, integrations, and data processing." })}
    <label class="lf-field"><span class="lf-label">Proficiency</span><select class="lf-select" name="proficiency">${PROFICIENCY.map((level) => `<option value="${level}"${(data.proficiency || "intermediate") === level ? " selected" : ""}>${titleCase(level)}</option>`).join("")}</select></label>
    ${textareaField({ name: "experience", label: "Experience", value: data.experience || "", rows: 2, placeholder: "Years, contexts, outcomes, qualifications." })}
    ${textareaField({ name: "capabilities", label: "Related capabilities (one per line)", value: (data.capabilities || []).join("\n"), rows: 2, placeholder: "Django\nFastAPI\nAPI integrations" })}
    ${textareaField({ name: "project_refs", label: "Project references (one per line)", value: (data.project_refs || []).join("\n"), rows: 2 })}
    <div class="lf-row">
      ${textField({ name: "document_ids", label: "Knowledge document IDs (one per line)", value: (data.document_ids || []).join("\n") })}
      ${textField({ name: "product_ids", label: "Product IDs (one per line)", value: (data.product_ids || []).join("\n") })}
    </div>
    ${switchField({ name: "active", title: "Active skill", description: "Inactive skills are excluded from matching.", checked: data.active !== false })}
    <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">${skill ? "Save skill" : "Create skill"}</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
  </form>`;
}

function listValue(value) {
  return String(value || "").split(/\n|,/).map((item) => item.trim()).filter(Boolean);
}

function bindSkillForm(overlay, close, ctx, skill, onDone) {
  overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
  const form = overlay.querySelector("#skill-form");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const payload = {
      name: values.get("name"),
      category: values.get("category"),
      description: values.get("description"),
      proficiency: values.get("proficiency"),
      experience: values.get("experience"),
      capabilities: listValue(values.get("capabilities")),
      project_refs: listValue(values.get("project_refs")),
      document_ids: listValue(values.get("document_ids")),
      product_ids: listValue(values.get("product_ids")),
      active: values.get("active") === "on",
    };
    try {
      if (skill) await ctx.api(`/api/skills/${encodeURIComponent(skill.id)}`, { method: "PUT", body: payload });
      else await ctx.api("/api/skills", { method: "POST", body: payload });
      close();
      await onDone?.();
    } catch (error) {
      showFormError(form, error.message);
    }
  });
}

export async function renderSkills(root, ctx) {
  const params = queryParams();
  root.innerHTML = loadingBlock("Loading skills", 2);
  let payload;
  try {
    const query = params.get("q") ? `?q=${encodeURIComponent(params.get("q"))}` : "";
    payload = await ctx.api(`/api/skills${query}`);
  } catch (error) {
    root.innerHTML = errorBlock("Skills could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderSkills(root, ctx), { once: true });
    return;
  }
  const skills = payload.skills || [];
  const categories = new Set(skills.map((skill) => skill.category).filter(Boolean));
  root.innerHTML = `
    ${pageHead({
      eyebrow: "My Business",
      title: "Skills",
      subtitle: "Capabilities this workspace can genuinely offer. Skills exist independently of products and are matched against business needs.",
      actions: `<form class="lf-toolbar lf-toolbar--inline" id="skill-search"><input class="lf-input lf-input--sm" type="search" name="q" value="${escapeText(params.get("q") || "")}" placeholder="Search skills…"><button class="lf-btn lf-btn--sm" type="submit">Search</button></form>
        <button type="button" class="lf-btn lf-btn--primary lf-btn--sm" id="new-skill">${icon("plus", 14)} Add Skill</button>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Skills" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-mini-stats">
      <div><strong>${formatNumber(skills.length)}</strong><span>Skills</span></div>
      <div><strong>${formatNumber(categories.size)}</strong><span>Categories</span></div>
      <div><strong>${formatNumber(skills.filter((skill) => skill.proficiency === "expert").length)}</strong><span>Expert</span></div>
      <div><strong>${formatNumber(skills.filter((skill) => skill.active).length)}</strong><span>Active</span></div>
    </div>
    ${skills.length ? `<div class="lf-entity-grid">${skills.map(skillCard).join("")}</div>` : emptyState({
      title: "No skills yet",
      body: "Add technical and professional capabilities. A skill can exist even when it is not currently sold as a formal service.",
      action: `<button type="button" class="lf-btn lf-btn--primary" id="empty-new-skill">Add your first skill</button>`,
      iconName: "spark",
    })}`;

  const openCreate = () => openModal({
    title: "Add skill",
    size: "lg",
    body: skillForm(null),
    onMount(overlay, close) {
      bindSkillForm(overlay, close, ctx, null, async () => {
        await renderSkills(root, ctx);
        await ctx.refreshShell();
      });
    },
  });
  root.querySelector("#new-skill")?.addEventListener("click", openCreate);
  root.querySelector("#empty-new-skill")?.addEventListener("click", openCreate);
  if (params.get("new") === "1") openCreate();
  root.querySelector("#skill-search")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = new FormData(event.currentTarget).get("q");
    ctx.navigate(value ? `/skills?q=${encodeURIComponent(value)}` : "/skills");
  });

  root.querySelectorAll("[data-edit-skill]").forEach((button) => {
    button.addEventListener("click", () => {
      const skill = skills.find((item) => item.id === button.dataset.editSkill);
      if (!skill) return;
      openModal({
        title: `Edit ${skill.name}`,
        size: "lg",
        body: skillForm(skill),
        onMount(overlay, close) {
          bindSkillForm(overlay, close, ctx, skill, async () => {
            await renderSkills(root, ctx);
            await ctx.refreshShell();
          });
        },
      });
    });
  });
  root.querySelectorAll("[data-delete-skill]").forEach((button) => {
    button.addEventListener("click", async () => {
      const skill = skills.find((item) => item.id === button.dataset.deleteSkill);
      if (!skill) return;
      const confirmed = await showConfirm(`Delete “${skill.name}”? This removes it from matching.`, {
        title: "Delete skill", okLabel: "Delete", kind: "danger",
      });
      if (!confirmed) return;
      try {
        await ctx.api(`/api/skills/${encodeURIComponent(skill.id)}`, { method: "DELETE" });
        await renderSkills(root, ctx);
        await ctx.refreshShell();
      } catch (error) {
        showAlert(error.message);
      }
    });
  });

  const focusId = params.get("skill");
  if (focusId) {
    const skill = skills.find((item) => item.id === focusId);
    if (skill) {
      openModal({
        title: `Edit ${skill.name}`,
        size: "lg",
        body: skillForm(skill),
        onMount(overlay, close) {
          bindSkillForm(overlay, close, ctx, skill, async () => {
            await renderSkills(root, ctx);
            await ctx.refreshShell();
          });
        },
      });
    }
  }
}
