/* Workspace contact directory. */
import { icon } from "../../lib/dom.js";
import { formatDate, formatNumber, titleCase } from "../../lib/format.js";
import {
  badge, emptyState, errorBlock, loadingBlock, pageHead, pagination,
  queryParams, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm } from "../../lib/alert.js";

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function contactRow(contact) {
  return `<tr>
    <td><span class="lf-table-primary"><span>${escapeText(contact.name || "Unnamed contact")}</span><small>${escapeText(contact.role || "Role not stored")}</small></span></td>
    <td><a href="/accounts/${encodeURIComponent(contact.account_id)}">${escapeText(contact.account_name)}</a><small>${escapeText(contact.account_domain || "")}</small></td>
    <td><span class="lf-table-cell-main">${contact.email ? `<a href="mailto:${escapeText(contact.email)}">${escapeText(contact.email)}</a>` : "No email"}</span><small>${escapeText(contact.phone || "")}</small></td>
    <td>${badge(titleCase(contact.email_status || "unknown"), contact.email_status === "verified" ? "success" : contact.email_status === "invalid" ? "danger" : "")} ${contact.suppressed ? badge("Suppressed", "danger") : ""}</td>
    <td><span class="lf-table-cell-main">${contact.is_primary ? badge("Primary", "accent") : "—"}</span><small>${escapeText(formatDate(contact.created_at))}</small></td>
    <td class="lf-table-actions"><a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts/${encodeURIComponent(contact.account_id)}#contacts">Open account</a>
      ${contact.email ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-suppress="${escapeText(contact.id)}">Suppress</button>` : ""}
    </td>
  </tr>`;
}

export async function renderContacts(root, ctx) {
  const params = queryParams();
  const query = new URLSearchParams(params);
  if (!query.get("page")) query.set("page", "1");
  if (!query.get("page_size")) query.set("page_size", "50");
  root.innerHTML = loadingBlock("Loading contacts", 2);
  let data;
  try {
    data = await ctx.api(`/api/contacts?${query.toString()}`);
  } catch (error) {
    root.innerHTML = errorBlock("Contacts could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderContacts(root, ctx), { once: true });
    return;
  }
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Acquisition",
      title: "Contacts",
      subtitle: "Every contact in the active workspace, linked to the business that owns it.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/accounts">Accounts & Results</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Contacts" }],
    })}
    ${workspaceLine(ctx)}
    <form class="lf-toolbar" id="contacts-filter">
      <div class="lf-filter-search">${icon("search", 15)}<input class="lf-input" type="search" name="q" value="${escapeText(params.get("q") || "")}" placeholder="Search contacts, emails, roles, or businesses…"></div>
      <select class="lf-select lf-select--sm" name="email_status">
        <option value="">Any email status</option>
        ${["verified", "inferred", "unverified", "invalid", "unknown"].map((status) => `<option value="${status}"${params.get("email_status") === status ? " selected" : ""}>${titleCase(status)}</option>`).join("")}
      </select>
      <button class="lf-btn lf-btn--sm" type="submit">Filter</button>
      ${Object.keys(Object.fromEntries(params)).length ? `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/contacts">Clear</a>` : ""}
    </form>
    <div class="lf-table-card">
      ${data.contacts?.length ? `<div class="lf-table-scroll"><table class="lf-data-table">
        <thead><tr><th>Contact</th><th>Business</th><th>Contact details</th><th>Email state</th><th>Primary / added</th><th></th></tr></thead>
        <tbody>${data.contacts.map(contactRow).join("")}</tbody>
      </table></div>` : emptyState({
        title: "No contacts yet",
        body: "Open an account to add a contact manually, or run enrichment when a provider is configured.",
        action: `<a class="lf-btn lf-btn--primary" href="/accounts">Open Accounts & Results</a>`,
        iconName: "target",
      })}
    </div>
    ${pagination({ page: data.page, pageSize: data.page_size, totalPages: data.total_pages, total: data.total })}`;

  root.querySelector("#contacts-filter")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const next = new URLSearchParams();
    for (const [key, value] of values.entries()) if (String(value).trim()) next.set(key, String(value));
    next.set("page", "1");
    next.set("page_size", query.get("page_size"));
    ctx.navigate(`/contacts?${next.toString()}`);
  });
  root.querySelector("[data-page-size]")?.addEventListener("change", (event) => {
    const next = new URLSearchParams(params);
    next.set("page_size", event.target.value);
    next.set("page", "1");
    ctx.navigate(`/contacts?${next.toString()}`);
  });
  root.querySelectorAll("[data-page]").forEach((button) => {
    button.addEventListener("click", () => {
      const next = new URLSearchParams(params);
      next.set("page", button.dataset.page);
      ctx.navigate(`/contacts?${next.toString()}`);
    });
  });
  root.querySelectorAll("[data-suppress]").forEach((button) => {
    button.addEventListener("click", async () => {
      const contact = data.contacts.find((item) => item.id === button.dataset.suppress);
      if (!contact?.email) return;
      const confirmed = await showConfirm(`Suppress ${contact.email}?`, {
        title: "Suppress contact", okLabel: "Suppress",
      });
      if (!confirmed) return;
      try {
        await ctx.api("/api/suppressions", { method: "POST", body: { email: contact.email, reason: "Suppressed from contact directory" } });
        await renderContacts(root, ctx);
      } catch (error) {
        showAlert(error.message);
      }
    });
  });
}
