/* Review & Processing: validated findings before promotion to accounts. */
import { icon } from "../../lib/dom.js";
import { formatNumber, relativeTime, titleCase } from "../../lib/format.js";
import {
  badge, card, emptyState, errorBlock, formError, loadingBlock, openModal,
  pageHead, queryParams, showFormError, statusBadge, textField, textareaField,
  toneForScore, workspaceLine,
} from "./shared.js";
import { showAlert, showConfirm, showPrompt } from "../../lib/alert.js";

const STATUSES = [
  ["pending", "Pending"], ["accepted", "Accepted"], ["rejected", "Rejected"],
  ["duplicate", "Duplicate"], ["more_research", "More research"], ["all", "All"],
];

function escapeText(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function matchPercent(item) {
  const direct = Number(item?.match_percent);
  if (Number.isFinite(direct) && direct > 0) return Math.round(direct);
  const score = Number(item?.score);
  if (Number.isFinite(score) && score > 0 && score <= 1) {
    return Math.max(1, Math.min(100, Math.round(score * 100)));
  }
  return 0;
}

function groupDocuments(items) {
  const groups = new Map();
  const seen = new Map();
  for (const item of items || []) {
    if (!item) continue;
    const key = String(item.document_id || item.id || "");
    if (!key) continue;
    if (!groups.has(key)) {
      groups.set(key, {
        id: key,
        document_id: key,
        filename: item.filename || "Knowledge document",
        category: item.category || "",
        matched_terms: [],
        matches: [],
        score: item.score,
        match_percent: item.match_percent,
      });
      seen.set(key, new Set());
    }
    const group = groups.get(key);
    for (const term of item.matched_terms || []) {
      const clean = String(term || "").trim().toLowerCase();
      if (clean && !group.matched_terms.includes(clean)) group.matched_terms.push(clean);
    }
    const rawMatches = Array.isArray(item.matches) && item.matches.length
      ? item.matches
      : [{
          excerpt: item.excerpt || item.content || "",
          matched_terms: item.matched_terms || [],
          score: item.score,
          match_percent: item.match_percent,
          chunk_index: item.chunk_index,
        }];
    for (const match of rawMatches) {
      if (!match) continue;
      const terms = [];
      for (const term of match.matched_terms || []) {
        const clean = String(term || "").trim().toLowerCase();
        if (clean && !terms.includes(clean)) terms.push(clean);
        if (clean && !group.matched_terms.includes(clean)) group.matched_terms.push(clean);
      }
      const excerpt = String(match.excerpt || match.content || "").trim();
      const signature = `${excerpt.slice(0, 240)}|${terms.join(",")}`;
      if (seen.get(key).has(signature)) continue;
      seen.get(key).add(signature);
      group.matches.push({
        excerpt,
        matched_terms: terms,
        score: match.score,
        match_percent: match.match_percent,
        chunk_index: match.chunk_index,
      });
    }
  }
  for (const group of groups.values()) {
    group.match_count = group.matches.length;
    group.matches.sort((a, b) => (matchPercent(b) - matchPercent(a)));
    if (!matchPercent(group) && group.matches.length) {
      group.match_percent = Math.max(...group.matches.map((match) => matchPercent(match)));
    }
  }
  return [...groups.values()];
}

function documentExcerpts(item) {
  const matches = Array.isArray(item.matches) ? item.matches : [];
  if (!matches.length) return "";
  return `<div class="lf-match-snippets">${matches.slice(0, 6).map((match, index) => {
    const percent = matchPercent(match);
    const terms = (match.matched_terms || []).slice(0, 8).join(", ");
    return `<div class="lf-match-snippet"><span>Excerpt ${index + 1}${percent ? ` · ${percent}%` : ""}${terms ? ` · ${escapeText(terms)}` : ""}</span><p>${escapeText(match.excerpt || match.content || "")}</p></div>`;
  }).join("")}</div>`;
}

function matchCard(item, kind = "skill") {
  const percent = matchPercent(item);
  const terms = (item.matched_terms || []).slice(0, 12);
  const label = kind === "document" ? item.filename : item.name;
  const type = kind === "product" && item.type ? `${titleCase(item.type)} · ` : "";
  return `<div class="lf-match-item">
    <div class="lf-match-head"><strong>${escapeText(label || "Match")}</strong>${percent ? `<span class="lf-match-score">${percent}% match</span>` : ""}</div>
    <small>${type}${terms.length ? `Matched: ${escapeText(terms.join(", "))}` : "No matching terms recorded"}</small>
    ${kind === "document" ? documentExcerpts(item) : ""}
  </div>`;
}

function reviewRow(review) {
  const candidate = review.candidate_data || {};
  const skills = review.matched_skills || [];
  const products = review.matched_products || [];
  const documents = groupDocuments(review.matched_documents || []);
  return `<tr>
    <td><button type="button" class="lf-table-primary lf-link-button" data-review-detail="${escapeText(review.id)}">
      <span>${escapeText(candidate.name || "Unnamed finding")}</span>
      <small>${escapeText(candidate.website || candidate.source_url || "No website")}</small>
    </button></td>
    <td><span class="lf-table-cell-main">${escapeText(candidate.category || "Uncategorised")}</span><small>${escapeText(candidate.location || "Location unknown")}</small></td>
    <td><span class="lf-score-pill lf-score-pill--${toneForScore(review.lead_score)}">${formatNumber(review.lead_score)}</span><small>Fit ${formatNumber(review.fit_score)} · Intent ${formatNumber(review.intent_score)}</small></td>
    <td><span class="lf-table-cell-main">${formatNumber(Math.round(Number(review.confidence || 0) * 100))}%</span><small>${escapeText(relativeTime(review.created_at))}</small></td>
    <td>${statusBadge(review.status)}${candidate.duplicate ? ` ${badge("Existing", "muted")}` : ""}</td>
    <td><span class="lf-table-cell-main">${formatNumber(skills.length)} skill(s) · ${formatNumber(products.length)} product(s)</span><small>${formatNumber(documents.length)} evidence document(s)</small></td>
    <td class="lf-table-actions"><button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-review-detail="${escapeText(review.id)}">Review</button></td>
  </tr>`;
}

function detailHtml(review) {
  const candidate = review.candidate_data || {};
  const extracted = review.extracted_data || {};
  const evidence = review.evidence || [];
  const contacts = candidate.contacts || [];
  const skills = review.matched_skills || [];
  const products = review.matched_products || [];
  const documents = groupDocuments(review.matched_documents || []);
  return `<div class="lf-review-detail">
    <div class="lf-review-summary">
      <div class="lf-account-hero-main">
        <div class="lf-account-hero-meta">
          ${statusBadge(review.status)}
          ${badge(titleCase(candidate.category || "uncategorised"))}
          ${candidate.location ? badge(candidate.location) : ""}
          ${candidate.duplicate ? badge("Matches an existing account", "warning") : ""}
        </div>
        <h3>${escapeText(candidate.name || "Unnamed finding")}</h3>
        <p>${escapeText(candidate.description || extracted.description || "No description extracted.")}</p>
        <div class="lf-account-hero-stats">
          <span><strong>${formatNumber(Math.round(Number(review.confidence || 0) * 100))}%</strong> confidence</span>
          <span><strong>${formatNumber(review.fit_score)}</strong> fit</span>
          <span><strong>${formatNumber(review.intent_score)}</strong> intent</span>
          <span><strong>${formatNumber(review.lead_score)}</strong> lead score</span>
        </div>
      </div>
      <div class="lf-review-actions">
        ${review.status === "pending" ? `<button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-review-action="accept">Accept & promote</button>` : ""}
        ${review.status === "more_research" ? `<button type="button" class="lf-btn lf-btn--primary lf-btn--sm" data-review-action="accept">Accept & promote</button>` : ""}
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-review-action="edit">Edit information</button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-review-action="research">Request more research</button>
        <button type="button" class="lf-btn lf-btn--ghost lf-btn--sm" data-review-action="duplicate">Mark duplicate</button>
        ${!["accepted", "rejected", "duplicate"].includes(review.status) ? `<button type="button" class="lf-btn lf-btn--ghost lf-btn--sm lf-text-danger" data-review-action="reject">Reject</button>` : ""}
      </div>
    </div>
    <div class="lf-detail-grid lf-detail-grid--v2">
      <section>
        <div class="lf-form-section-title">Extracted information</div>
        <div class="lf-kv"><span>Website</span><strong>${escapeText(extracted.domain || candidate.website || "—")}</strong></div>
        <div class="lf-kv"><span>Industry</span><strong>${escapeText(extracted.industry || "—")}</strong></div>
        <div class="lf-kv"><span>Location</span><strong>${escapeText(extracted.location || "—")}</strong></div>
        <div class="lf-kv"><span>Discovery source</span><strong>${escapeText(extracted.source || "—")}</strong></div>
        <div class="lf-kv"><span>Potential needs</span><strong>${escapeText((extracted.potential_needs || []).join("; ") || "None extracted")}</strong></div>
        <div class="lf-form-section-title lf-mt">Why this matches</div>
        <ul class="lf-reason-list">${(review.reasons || []).length ? review.reasons.map((reason) => `<li>${escapeText(reason)}</li>`).join("") : `<li>No qualification reasons were recorded.</li>`}</ul>
      </section>
      <section>
        <div class="lf-form-section-title">Matching capabilities</div>
        <div class="lf-match-groups">
          <div><span>Skills</span>${skills.length ? skills.map((item) => matchCard(item, "skill")).join("") : `<small>No skill terms matched this finding.</small>`}</div>
          <div><span>Products / services</span>${products.length ? products.map((item) => matchCard(item, "product")).join("") : `<small>No product/service terms matched this finding.</small>`}</div>
          <div><span>Knowledge documents</span>${documents.length ? documents.map((item) => matchCard(item, "document")).join("") : `<small>No document evidence matched.</small>`}</div>
        </div>
        <div class="lf-hint lf-mt">Match % is the share of finding terms found in the capability or document. Weak matches are shown, not hidden. To widen matching, add industry terms, capabilities, or product features, or link a supporting document.</div>
        <div class="lf-form-section-title lf-mt">Evidence sources</div>
        <div class="lf-source-list">${evidence.length ? evidence.map((url) => `<a class="lf-source-item" href="${escapeText(url)}" target="_blank" rel="noreferrer"><strong>${escapeText(url)}</strong><span>Observed evidence URL</span></a>`).join("") : `<div class="lf-hint">No evidence URL was supplied.</div>`}</div>
        <div class="lf-form-section-title lf-mt">Potential contacts</div>
        ${contacts.length ? contacts.map((contact) => `<div class="lf-kv"><span>${escapeText(contact.name || "Extracted contact")}</span><strong>${escapeText(contact.email || "")}</strong></div>`).join("") : `<div class="lf-hint">No contact evidence was extracted. Add one after promotion or request more research.</div>`}
      </section>
    </div>
    ${review.rejection_reason ? `<div class="lf-inline-note lf-inline-note--warning"><strong>Reviewer note:</strong> ${escapeText(review.rejection_reason)}</div>` : ""}
    ${review.promoted_account_id ? `<div class="lf-inline-note"><strong>Promoted.</strong> <a href="/accounts/${encodeURIComponent(review.promoted_account_id)}">Open the account</a></div>` : ""}
  </div>`;
}

async function openReviewDetail(ctx, review, onChanged) {
  const modal = openModal({
    title: "Review finding",
    size: "xl",
    body: detailHtml(review),
    onMount(overlay, close) {
      overlay.querySelector('[data-review-action="accept"]')?.addEventListener("click", async () => {
        const confirmed = await showConfirm(
          `Promote “${review.candidate_data?.name || "this finding"}” into Accounts & Results?`,
          { title: "Accept finding", okLabel: "Accept & promote" },
        );
        if (!confirmed) return;
        try {
          const payload = await ctx.api(`/api/review/${encodeURIComponent(review.id)}/accept`, { method: "POST", body: {} });
          close();
          await onChanged?.();
          await ctx.refreshShell();
          if (payload.account?.id) ctx.navigate(`/accounts/${encodeURIComponent(payload.account.id)}`);
        } catch (error) {
          showAlert(error.message);
        }
      });
      overlay.querySelector('[data-review-action="reject"]')?.addEventListener("click", async () => {
        const reason = await showPrompt(
          "Why are you rejecting this finding? The record is preserved with the reason.",
          {
            title: "Reject finding",
            okLabel: "Reject",
            multiline: true,
            placeholder: "Reason kept with the review record",
          },
        );
        if (reason == null) return;
        try {
          await ctx.api(`/api/review/${encodeURIComponent(review.id)}/reject`, { method: "POST", body: { reason: reason.trim() || "Rejected by reviewer" } });
          close();
          await onChanged?.();
          await ctx.refreshShell();
        } catch (error) {
          showAlert(error.message);
        }
      });
      overlay.querySelector('[data-review-action="duplicate"]')?.addEventListener("click", async () => {
        const existing = review.candidate_data?.existing_account_id;
        const confirmed = await showConfirm(
          existing ? "Mark as a duplicate of the existing account and preserve the research evidence?" : "Mark this finding as a duplicate?",
          { title: "Mark duplicate", okLabel: "Mark duplicate" },
        );
        if (!confirmed) return;
        try {
          await ctx.api(`/api/review/${encodeURIComponent(review.id)}/duplicate`, { method: "POST", body: {} });
          close();
          await onChanged?.();
          await ctx.refreshShell();
        } catch (error) {
          showAlert(error.message);
        }
      });
      overlay.querySelector('[data-review-action="research"]')?.addEventListener("click", async () => {
        const keywords = await showPrompt(
          "Add keywords or a narrower angle for more research.",
          {
            title: "Request more research",
            okLabel: "Start research",
            value: review.candidate_data?.name || "",
            placeholder: "Keywords or narrower angle",
          },
        );
        if (keywords == null) return;
        try {
          const payload = await ctx.api(`/api/review/${encodeURIComponent(review.id)}/request-research`, { method: "POST", body: { keywords, limit: 5 } });
          close();
          await onChanged?.();
          await ctx.refreshShell();
          ctx.navigate(`/intelligence?job=${encodeURIComponent(payload.job.id)}`);
        } catch (error) {
          showAlert(error.message);
        }
      });
      overlay.querySelector('[data-review-action="edit"]')?.addEventListener("click", () => {
        close();
        openReviewEdit(ctx, review, onChanged);
      });
    },
  });
  return modal;
}

function openReviewEdit(ctx, review, onChanged) {
  const candidate = review.candidate_data || {};
  openModal({
    title: "Edit review information",
    size: "lg",
    body: `<form class="lf-form" id="review-edit-form">${formError()}
      <p class="lf-muted">Editing corrects extracted information. It does not create an account until you accept the finding.</p>
      ${textField({ name: "name", label: "Business name", value: candidate.name || "", required: true })}
      ${textField({ name: "website", label: "Website", value: candidate.website || "" })}
      <div class="lf-row">${textField({ name: "category", label: "Industry", value: candidate.category || "" })}${textField({ name: "location", label: "Location", value: candidate.location || "" })}</div>
      ${textareaField({ name: "description", label: "Description", value: candidate.description || "", rows: 3 })}
      ${textField({ name: "source_url", label: "Evidence source URL", value: candidate.source_url || "" })}
      ${textareaField({ name: "contacts", label: "Contacts — name, role, email (one per line)", value: (candidate.contacts || []).map((contact) => [contact.name, contact.role, contact.email].filter(Boolean).join(", ")).join("\n"), rows: 3 })}
      <div class="lf-form-actions"><button class="lf-btn lf-btn--primary" type="submit">Save corrected information</button><button class="lf-btn lf-btn--ghost" type="button" data-close-modal>Cancel</button></div>
    </form>`,
    onMount(overlay, close) {
      overlay.querySelectorAll("[data-close-modal]").forEach((button) => button.addEventListener("click", close));
      const form = overlay.querySelector("#review-edit-form");
      form.addEventListener("submit", async (event) => {
        event.preventDefault();
        const values = new FormData(form);
        const contacts = String(values.get("contacts") || "").split("\n").map((line) => {
          const [name, role, email] = line.split(",").map((part) => part.trim());
          return { name, role, email };
        }).filter((contact) => contact.email || contact.name);
        try {
          const payload = await ctx.api(`/api/review/${encodeURIComponent(review.id)}`, {
            method: "PUT",
            body: {
              name: values.get("name"), website: values.get("website"),
              category: values.get("category"), location: values.get("location"),
              description: values.get("description"), source_url: values.get("source_url"),
              contacts,
            },
          });
          close();
          await onChanged?.();
          openReviewDetail(ctx, payload.review, onChanged);
        } catch (error) {
          showFormError(form, error.message);
        }
      });
    },
  });
}

export async function renderReview(root, ctx) {
  const params = queryParams();
  const status = params.get("status") || "pending";
  const query = new URLSearchParams({ status });
  if (params.get("job")) query.set("job_id", params.get("job"));
  if (params.get("campaign_id")) query.set("campaign_id", params.get("campaign_id"));
  if (params.get("q")) query.set("q", params.get("q"));
  root.innerHTML = loadingBlock("Loading review queue", 2);
  let payload;
  try {
    payload = await ctx.api(`/api/review?${query.toString()}`);
  } catch (error) {
    root.innerHTML = errorBlock("Review queue could not load", error.message);
    root.querySelector("[data-retry]")?.addEventListener("click", () => renderReview(root, ctx), { once: true });
    return;
  }
  const reviews = payload.reviews || [];
  const pending = reviews.filter((review) => review.status === "pending").length;
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Intelligence",
      title: "Review & Processing",
      subtitle: "New research is validated here before it becomes a qualified sales opportunity. Rejected and duplicate findings remain visible with their reasons.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/intelligence">AI Intelligence</a>
        <a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover">New Research</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Review & Processing" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-review-toolbar">
      <div class="lf-tabs">${STATUSES.map(([value, label]) => `<a class="lf-tab${status === value ? " is-active" : ""}" href="/review?status=${value}${params.get("job") ? `&job=${encodeURIComponent(params.get("job"))}` : ""}">${label}</a>`).join("")}</div>
      <form class="lf-toolbar lf-toolbar--inline" id="review-filter">
        <div class="lf-filter-search">${icon("search", 15)}<input class="lf-input" type="search" name="q" value="${escapeText(params.get("q") || "")}" placeholder="Search findings…"></div>
        <button class="lf-btn lf-btn--sm" type="submit">Search</button>
      </form>
    </div>
    <div class="lf-table-card">
      ${reviews.length ? `<div class="lf-table-scroll"><table class="lf-data-table">
        <thead><tr><th>Finding</th><th>Industry / location</th><th>Score</th><th>Confidence</th><th>Status</th><th>Match evidence</th><th></th></tr></thead>
        <tbody>${reviews.map(reviewRow).join("")}</tbody>
      </table></div>` : emptyState({
        title: status === "pending" ? "Nothing waiting for review" : "No findings in this state",
        body: status === "pending"
          ? "Run a discovery campaign. Extracted businesses will appear here with evidence, matched skills, and scores before promotion."
          : "Choose another review status or start a new research job.",
        action: `<a class="lf-btn lf-btn--primary" href="/discover">Discover Businesses</a>`,
        iconName: "check",
      })}
    </div>
    <div class="lf-inline-note"><strong>${formatNumber(pending)} pending finding(s) on this page.</strong> Accepted findings create or enrich an account, preserve the research history, and record an activity. Rejected findings are retained with a reason.</div>`;

  root.querySelectorAll("[data-review-detail]").forEach((button) => {
    button.addEventListener("click", () => {
      const review = reviews.find((item) => item.id === button.dataset.reviewDetail);
      if (review) openReviewDetail(ctx, review, () => renderReview(root, ctx));
    });
  });
  root.querySelector("#review-filter")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const value = new FormData(event.currentTarget).get("q");
    const next = new URLSearchParams(params);
    if (value) next.set("q", value); else next.delete("q");
    ctx.navigate(`/review?${next.toString()}`);
  });
  const requested = params.get("review");
  if (requested) {
    const review = reviews.find((item) => item.id === requested);
    if (review) openReviewDetail(ctx, review, () => renderReview(root, ctx));
  }
}
