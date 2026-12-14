/* Help & Support. */
import { icon } from "../../lib/dom.js";
import { card, pageHead, workspaceLine } from "./shared.js";

export async function renderHelp(root, ctx) {
  root.innerHTML = `
    ${pageHead({
      eyebrow: "Management",
      title: "Help & Support",
      subtitle: "A short guide to the LeadForge workflow, workspace boundaries, and keyboard shortcuts.",
      actions: `<a class="lf-btn lf-btn--ghost lf-btn--sm" href="/settings">Settings</a><a class="lf-btn lf-btn--primary lf-btn--sm" href="/discover">Discover Businesses</a>`,
      crumbs: [{ label: "Workspace", href: "/workspaces" }, { label: ctx.workspace?.name || "Workspace" }, { label: "Help & Support" }],
    })}
    ${workspaceLine(ctx)}
    <div class="lf-overview-grid">
      ${card({
        title: `${icon("spark", 16)} Find. Engage. Convert.`,
        description: "The operating loop.",
        body: `<ol class="lf-number-list">
          <li><strong>Find</strong> — Define a workspace, ICP, and offerings. Run discovery from Discover Businesses. Research flows into Review & Processing.</li>
          <li><strong>Qualify</strong> — Read the extracted evidence, match percentages for skills, products, and knowledge documents, scores, and reasons. Each document appears once with its exact matching excerpts. Accept only what the evidence supports.</li>
          <li><strong>Engage</strong> — Accepted findings become accounts. Add contacts, review signals, generate draft pitches, and move the sales stage.</li>
          <li><strong>Convert</strong> — Track meetings and won businesses in the pipeline and overview analytics.</li>
        </ol>`,
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("box", 16)} Workspace boundaries`,
        description: "What stays separate.",
        body: `<ul class="lf-check-list">
          <li>Accounts, contacts, campaigns, products, skills, knowledge, ICPs, reports, and intelligence context.</li>
          <li>The workspace switcher changes the active data set and the AI context together.</li>
          <li>Pitches only use products and services from the active workspace.</li>
          <li>Knowledge retrieval never reads another workspace's documents.</li>
          <li>Archived workspaces preserve data but cannot be selected until restored.</li>
        </ul>`,
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("search", 16)} Search & shortcuts`,
        description: "Move quickly.",
        body: `<div class="lf-shortcut-list">
          <div><kbd>Ctrl</kbd> + <kbd>K</kbd><span>Focus global search from anywhere.</span></div>
          <div><kbd>↑</kbd> / <kbd>↓</kbd><span>Move through grouped search results.</span></div>
          <div><kbd>Enter</kbd><span>Open the highlighted result.</span></div>
          <div><kbd>Esc</kbd><span>Close search, menus, and dialogs.</span></div>
        </div>
        <p class="lf-hint">Global search covers accounts, businesses, contacts, campaigns, products, skills, and knowledge documents in the active workspace.</p>`,
        className: "lf-span-6",
      })}
      ${card({
        title: `${icon("shield", 16)} Local-first and privacy`,
        description: "What LeadForge does not do.",
        body: `<ul class="lf-check-list">
          <li>The server binds to loopback only.</li>
          <li>Uploaded files are stored privately under the application data directory.</li>
          <li>API secrets are saved to the local environment file and never returned by the API.</li>
          <li>No email, SMS, WhatsApp, or LinkedIn message is sent automatically.</li>
          <li>The AI must not invent professional experience or qualifications when knowledge evidence is missing.</li>
        </ul>`,
        className: "lf-span-6",
      })}
    </div>
    <div class="lf-inline-note"><strong>Need a working example?</strong> Create a workspace, upload a CV or capability statement, add two skills and one service, create an ICP, then run discovery. If no provider key is configured, LeadForge will say so rather than fabricate businesses.</div>`;
}
