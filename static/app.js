"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = { leads: [], config: {}, scenarios: [], view: "inbox", tab: "all", search: "", source: "all", sort: "newest", lead: null, detailTab: "facts", editing: false };
const paths = {
  inbox: '<path d="M4 4h16v16H4zM4 13h5l2 3h2l2-3h5"/>',
  columns: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16m6-16v16"/>',
  chart: '<path d="M4 3v17h17M8 15v-4m5 4V6m5 9V9"/>',
  book: '<path d="M12 5c-3-2-6-2-9-1v15c3-1 6-1 9 1 3-2 6-2 9-1V4c-3-1-6-1-9 1zm0 0v15"/>',
  lock: '<rect x="6" y="10" width="12" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>',
  download: '<path d="M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5"/>',
  arrow: '<path d="M5 12h14m-5-5 5 5-5 5"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 6 9 7 9-7"/>',
  globe: '<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
  edit: '<path d="m14 5 5 5M4 20l5-1L21 7l-5-5L4 14z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v6l4 2"/>',
  people: '<circle cx="9" cy="7" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3m1-17a3 3 0 0 1 0 6m2 4c2 1 3 2 3 5v2"/>',
  spark: '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  refresh: '<path d="M20 10a8 8 0 0 0-14-5L3 8m0-5v5h5m-4 6a8 8 0 0 0 14 5l3-3m0 5v-5h-5"/>',
  copy: '<rect x="8" y="8" width="13" height="13" rx="2"/><path d="M16 8V3H3v13h5"/>',
};
const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name] || paths.spark}</svg>`;
const esc = (text) => String(text ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fact = (lead, key) => lead.facts[key]?.value || "";
const name = lead => fact(lead, "name") || fact(lead, "company") || "Unnamed enquiry";
const initials = lead => (name(lead).match(/\b\w/g) || ["?"]).slice(0, 2).join("").toUpperCase();
const date = value => new Date(value).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
const money = value => new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 }).format(value);
const priorityBadge = p => `<span class="badge priority-${esc(p)}"><span class="dot"></span>${esc(p)} priority</span>`;
const statusBadge = s => `<span class="badge status-${esc(s)}">${esc(s)}</span>`;
const sourceIcon = source => source === "Email" ? "mail" : source === "Website" ? "globe" : "edit";

async function api(path, options = {}) {
  const response = await fetch(`/api${path}`, { ...options, headers: { "Content-Type": "application/json", ...options.headers } });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = Array.isArray(data.detail) ? data.detail.map(x => x.msg).join("; ") : data.detail;
    throw new Error(message || `Request failed (${response.status}). Please try again.`);
  }
  return data;
}
let toastTimer;
function toast(message, error = false) {
  const el = $("#toast");
  el.textContent = message;
  el.className = `toast${error ? " error" : ""}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, error ? 8500 : 4500);
}
function decorateIcons(root = document) {
  $$("[data-icon]", root).forEach(el => { el.innerHTML = icon(el.dataset.icon); });
}
function heading(title, description, actions = true) {
  return `<div class="page-heading"><div><span class="eyebrow">A LITTLE ORDER. A LOT OF POSSIBILITY.</span><h1>${title}</h1><p>${description}</p></div>${actions ? `<div class="heading-actions"><a class="button" href="/api/export">${icon("download")}Export CSV</a><button class="button primary" data-action="capture">${icon("plus")}New enquiry</button></div>` : ""}</div>`;
}
function metrics() {
  const active = state.leads.filter(l => l.status !== "Archived");
  const values = [
    ["Total enquiries", state.leads.length, "Every conversation, in one place", "inbox"],
    ["High priority", active.filter(l => l.qualification.priority === "High").length, "Active enquiries with strong fit", "spark"],
    ["Needs a closer look", active.filter(l => l.qualification.needs_review).length, "Missing details or fallback used", "search"],
    ["Qualified", state.leads.filter(l => l.status === "Qualified").length, "Moved forward by a human", "check"],
  ];
  return `<div class="metrics">${values.map(([label, number, note, symbol]) => `<div class="metric"><div class="metric-top"><span>${label}</span>${icon(symbol)}</div><div class="metric-value">${number.toString().padStart(2, "0")}</div><div class="metric-note"><span class="mini-dot"></span>${note}</div></div>`).join("")}</div>`;
}
function render() {
  const titles = { inbox: "Enquiry inbox", pipeline: "Pipeline", insights: "Insights", playbook: "How Relay thinks" };
  $("#breadcrumb-view").textContent = titles[state.view];
  $("#nav-count").textContent = state.leads.filter(l => l.status === "New").length;
  $$("[data-view]").forEach(b => { b.classList.toggle("active", b.dataset.view === state.view); b.setAttribute("aria-current", b.dataset.view === state.view ? "page" : "false"); });
  if (state.view === "inbox") renderInbox();
  if (state.view === "pipeline") renderPipeline();
  if (state.view === "insights") renderInsights();
  if (state.view === "playbook") renderPlaybook();
}
function renderInbox() {
  $("#main").innerHTML = `${heading("Good conversations start here.", "Turn a messy enquiry into a thoughtful next step. You’re in control.")}
    <section class="hero-banner" aria-label="Workspace introduction"><div class="hero-copy"><div class="hero-symbol">✳</div><div><h2>A clear inbox. A little more headspace.</h2><p>Details organised. Priorities explained. Replies ready for your review.<br>Let’s make room for the conversations that matter.</p></div></div><div class="hero-art" aria-hidden="true"><span class="hero-spark">✳</span><div class="orbit"></div><div class="orbit two"></div><div class="orbit three"></div><span class="orbit-dot">↗</span><span class="hero-spark last">✧</span></div></section>
    ${metrics()}<section><div class="section-heading"><div><h3>Your enquiries</h3><p>A small next step can become something good.</p></div><span class="page-date">${esc(new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" }))}</span></div>
    <div class="table-card"><div class="tabs-row"><div class="tabs" role="tablist" aria-label="Enquiry filters"><button role="tab" class="tab" data-tab="all">All enquiries <span class="tab-count">${state.leads.length}</span></button><button role="tab" class="tab" data-tab="high">High priority <span class="tab-count">${state.leads.filter(l => l.qualification.priority === "High").length}</span></button><button role="tab" class="tab" data-tab="review">Needs review <span class="tab-count">${state.leads.filter(l => l.qualification.needs_review).length}</span></button></div></div>
    <div class="filter-toolbar"><label class="search-wrap" for="search">${icon("search")}<input id="search" type="search" placeholder="Search name, company, service…" value="${esc(state.search)}"><span class="keyboard-hint">/</span></label><div class="filter-tools"><select id="source-filter" aria-label="Filter by source"><option value="all">All sources</option>${["Website", "Email", "Manual"].map(s => `<option${state.source === s ? " selected" : ""}>${s}</option>`).join("")}</select><select id="sort" aria-label="Sort enquiries"><option value="newest">Newest first</option><option value="score">Highest score</option><option value="name">Name A–Z</option></select></div></div><div id="table-results"></div></div></section>`;
  $("#sort").value = state.sort;
  syncTabs();
  renderRows();
  $("#search").addEventListener("input", e => { state.search = e.target.value; renderRows(); });
  $("#source-filter").addEventListener("change", e => { state.source = e.target.value; renderRows(); });
  $("#sort").addEventListener("change", e => { state.sort = e.target.value; renderRows(); });
}
function syncTabs() {
  $$("[data-tab]").forEach(b => { b.classList.toggle("active", b.dataset.tab === state.tab); b.setAttribute("aria-selected", String(b.dataset.tab === state.tab)); });
}
function renderRows() {
  let leads = state.leads.filter(l => (state.tab !== "high" || l.qualification.priority === "High") && (state.tab !== "review" || l.qualification.needs_review) && (state.source === "all" || l.source === state.source));
  const query = state.search.trim().toLowerCase();
  if (query) leads = leads.filter(l => `${l.raw} ${Object.values(l.facts).map(f => f?.value || "").join(" ")} ${l.status}`.toLowerCase().includes(query));
  if (state.sort === "score") leads.sort((a, b) => b.qualification.score - a.qualification.score);
  if (state.sort === "name") leads.sort((a, b) => name(a).localeCompare(name(b)));
  if (!leads.length) {
    $("#table-results").innerHTML = `<div class="empty-state"><div class="empty-symbol">${state.leads.length ? icon("search") : "✳"}</div><h2>${state.leads.length ? "A little quiet in this corner." : "A fresh start for your inbox."}</h2><p>${state.leads.length ? "Try another search or change your filters." : "Add your first enquiry, or explore eight fictional examples.<br>No API key needed. Nothing gets sent."}</p>${state.leads.length ? '<button class="button" data-action="clear-filters">Clear filters</button>' : '<button class="button primary" data-action="demo">Explore demo workspace ↗</button>'}</div>`;
    return;
  }
  $("#table-results").innerHTML = `<table aria-label="Enquiries"><thead><tr><th>CONTACT / COMPANY</th><th class="service-col">LOOKING FOR</th><th class="priority-col">PRIORITY</th><th class="score-col">FIT SCORE</th><th>STATUS</th><th class="source-col">SOURCE</th><th aria-label="Open enquiry"></th></tr></thead><tbody>${leads.map((l, i) => `<tr data-lead="${l.id}" tabindex="0" aria-label="Open enquiry from ${esc(name(l))}"><td><div class="person"><span class="avatar tone-${i % 5}">${esc(initials(l))}</span><div><strong>${esc(name(l))}</strong><small>${esc(fact(l, "company") || fact(l, "email") || "Details to discover")}</small></div></div></td><td class="service-col">${esc(fact(l, "service") || "To clarify")}</td><td class="priority-col">${priorityBadge(l.qualification.priority)}</td><td class="score-col"><span class="score-inline">${l.qualification.score}<progress max="100" value="${l.qualification.score}" aria-label="Fit score ${l.qualification.score} out of 100"></progress></span></td><td>${statusBadge(l.status)}</td><td class="source-col"><span class="source-label">${icon(sourceIcon(l.source))}${esc(l.source)}</span></td><td class="arrow-cell">↗</td></tr>`).join("")}</tbody></table><div class="table-footer"><span>Showing ${leads.length} of ${state.leads.length} enquiries</span><span>${icon("lock")}Your workspace. Your next move.</span></div>`;
}
function renderPipeline() {
  $("#main").innerHTML = `${heading("Small steps. Real progress.", "Move conversations forward at your own pace. Open a card to update its stage.")}${metrics()}<div class="board">${["New", "Reviewing", "Qualified", "Archived"].map(status => {
    const leads = state.leads.filter(l => l.status === status);
    return `<section class="board-column"><div class="board-heading">${statusBadge(status)}<span class="tab-count">${leads.length}</span></div>${leads.map(l => `<button class="board-card" data-lead="${l.id}">${priorityBadge(l.qualification.priority)}<h3>${esc(name(l))}</h3><p>${esc(fact(l, "company") || "Company to discover")}<br>${esc(fact(l, "service") || "Service to clarify")}</p><div class="board-card-bottom"><span>${l.qualification.score}/100 fit</span><span>Open enquiry ↗</span></div></button>`).join("") || '<p class="board-empty">Room for what’s next.</p>'}</section>`;
  }).join("")}</div>`;
}
function renderInsights() {
  const count = state.leads.length;
  const active = state.leads.filter(l => l.status !== "Archived");
  const chart = (label, n, max) => `<div class="chart-row"><div class="chart-label"><span>${esc(label)}</span><strong>${n}</strong></div><progress value="${n}" max="${Math.max(max, 1)}" aria-label="${esc(label)}: ${n}"></progress></div>`;
  const budget = active.reduce((sum, l) => sum + (l.qualification.budget_inr || 0), 0);
  $("#main").innerHTML = `${heading("See the bigger picture.", "An honest snapshot of this workspace. Every number comes from your enquiries.")}${metrics()}<div class="insight-grid"><section class="panel"><div class="panel-heading"><h3>Where conversations begin</h3>${icon("globe")}</div>${["Website", "Email", "Manual"].map(s => chart(s, state.leads.filter(l => l.source === s).length, count)).join("")}<p class="insight-callout">${count} enquiries captured across all sources. Source labels are entered manually; integrations are outside this build.</p></section><section class="panel"><div class="panel-heading"><h3>What needs a second look</h3>${icon("search")}</div>${["service", "INR budget", "timeline", "contact details"].map(s => chart(`Missing ${s}`, active.filter(l => l.qualification.missing.includes(s)).length, active.length)).join("")}</section><section class="panel"><span class="eyebrow">INDICATED BUDGET · ACTIVE ENQUIRIES</span><h2>${money(budget)}</h2><p class="insight-callout">Sum of recognised INR budgets, using the lower end of ranges. This is stated interest, not booked revenue or a forecast. SEO budgets may be recurring; billing periods are not normalised.</p></section><section class="panel"><div class="panel-heading"><h3>Processing transparency</h3>${icon("spark")}</div>${["Rules", "AI + rules", "Fallback", "Human reviewed"].map(s => chart(s, state.leads.filter(l => l.engine === s).length, count)).join("")}<p class="insight-callout">${state.leads.filter(l => l.approved_at).length} replies approved by a human. No emails or messages have been sent by Relay.</p></section></div>`;
}
function renderPlaybook() {
  $("#main").innerHTML = `${heading("Useful intelligence. Visible reasoning.", "A practical system you can understand, question, and correct.", false)}<p class="playbook-intro">Relay helps a small digital agency organise incoming enquiries. Extraction finds the details. Fixed business rules explain the priority. A person decides what happens next.</p><div class="playbook-grid"><section class="panel"><div class="step-number">01</div><h3>Keep the original.</h3><p>The original message is preserved in SQLite. Extracted facts include exact evidence from that message. Missing details stay missing; they become follow-up questions.</p></section><section class="panel"><div class="step-number">02</div><h3>Show the working.</h3><p>Supported service: 30 points. Budget fit: up to 30. Contact details: 20. Timeline: 20. High priority needs 80+ points and budget fit; medium starts at 50. This is a heuristic, not a conversion prediction.</p></section><section class="panel"><div class="step-number">03</div><h3>Leave the decision to you.</h3><p>Review evidence, correct facts, edit the reply, and approve it. No sending tools are connected. On AI failure, Relay keeps your enquiry, uses local rules, and offers a retry.</p></section></div><section class="panel"><div class="panel-heading"><h3>The agency playbook</h3><span class="badge status-New">agency-v1</span></div><p class="muted">Illustrative INR minimums for this fictional agency, chosen for the demo. A matching budget earns 30 points; a lower one earns 10. They are not market price recommendations.</p><table class="rules-table"><thead><tr><th>Service</th><th>Indicative minimum</th></tr></thead><tbody>${Object.entries(state.config.minimums || {}).map(([s, amount]) => `<tr><td>${esc(s)}</td><td>${money(amount)}</td></tr>`).join("")}</tbody></table></section><section class="panel"><h3>Designed for a small, reliable scope.</h3><p class="muted">This is a local, single-user build. Local rules support common English enquiries, Indian phone numbers, explicit INR budgets, and relative timelines. Multi-service requests, negation, ambiguous amounts, and exact calendar dates need human review. AI mode sends the enquiry to OpenAI only when selected and configured. ${state.config.ai_available ? "AI is configured on this server." : "No AI key is configured; all demo scenarios work locally."} There are no inbox integrations, background jobs, or hidden enrichment calls.</p><a class="button small" href="/docs" target="_blank" rel="noopener">Explore the API ↗</a></section>`;
}
async function refresh() { state.leads = await api("/leads"); render(); }
async function loadDemo(button) {
  if (button) button.disabled = true;
  try {
    const result = await api("/demo", { method: "POST" });
    await refresh();
    toast(result.created ? `${result.created} fictional enquiries added. Open one to see the reasoning.` : "The demo enquiries are already here. No duplicates added.");
  } catch (error) { toast(error.message, true); }
  finally { if (button) button.disabled = false; }
}
function openCapture() {
  $("#capture-error").hidden = true;
  $("#capture-dialog").showModal();
}
async function openLead(id) {
  state.editing = false;
  state.detailTab = "facts";
  state.lead = null;
  $("#lead-content").innerHTML = '<div class="detail-loading">Finding the details…</div>';
  $("#lead-dialog").showModal();
  try { state.lead = await api(`/leads/${id}`); renderLead(); }
  catch (error) { $("#lead-content").innerHTML = `<div class="detail-loading">${esc(error.message)}<br><br><button class="button" data-action="close-lead">Close</button></div>`; }
}
function renderLead() {
  const l = state.lead;
  if (!l) return;
  const q = l.qualification;
  $("#lead-content").innerHTML = `<div class="lead-header"><div class="lead-title"><span class="avatar">${esc(initials(l))}</span><div><h2>${esc(name(l))}</h2><p>${esc(fact(l, "company") || "Company to discover")} · ${esc(l.source)} · ${esc(date(l.created_at))}</p></div></div><div class="lead-header-actions">${priorityBadge(q.priority)}<button class="icon-button" data-action="close-lead" aria-label="Close enquiry">×</button></div></div><div class="detail-layout"><div class="detail-main">${l.processing_error ? `<div class="outage-box"><strong>Kept safe. Ready for a second look.</strong>${esc(l.processing_error)}</div>` : ""}<div class="detail-tabs" role="tablist" aria-label="Enquiry details">${[["facts", "The details"], ["reply", "Reply draft"], ["activity", "Activity"]].map(([key, label]) => `<button class="tab ${state.detailTab === key ? "active" : ""}" role="tab" aria-selected="${state.detailTab === key}" data-detail-tab="${key}">${label}</button>`).join("")}</div><div id="detail-body">${detailBody(l)}</div><p id="detail-error" class="detail-error" role="alert" hidden></p></div><aside class="detail-aside"><div class="score-header"><h3>Enquiry fit</h3><span class="badge status-New">Rules, not guesswork</span></div><div class="score-number">${q.score}<small> / 100</small></div><p class="score-summary">${q.priority} priority · ${esc(q.rule_version)}</p><progress class="score-progress" value="${q.score}" max="100" aria-label="Score ${q.score} out of 100"></progress>${q.reasons.map(r => `<div class="score-rule"><div><span>${esc(r.label)}</span><span>+${r.points}</span></div><p>${esc(r.detail)}</p></div>`).join("")}<div class="review-box ${q.needs_review ? "" : "good-box"}"><strong>${q.needs_review ? "A little more context would help." : "The essentials are here."}</strong>${q.missing.length ? `<ul class="missing-list">${q.missing.map(s => `<li>Confirm ${esc(s)}</li>`).join("")}</ul>` : `<p>${l.processing_error ? "Fallback extraction needs a human check." : "Review the source and reply before moving forward."}</p>`}</div><div class="aside-section"><label class="status-label" for="lead-status">Conversation stage</label><select id="lead-status">${["New", "Reviewing", "Qualified", "Archived"].map(s => `<option${s === l.status ? " selected" : ""}>${s}</option>`).join("")}</select></div><div class="aside-section"><h3>Extraction</h3><div class="engine-name">${icon("spark")} ${esc(l.engine)}</div><p>Reprocessing replaces the facts and draft. Save a copy of any edits first. Approval will be reset.</p><div class="retry-row"><select id="retry-mode" aria-label="Retry extraction mode"><option value="offline">Local rules</option><option value="ai"${state.config.ai_available ? "" : " disabled"}>AI + rules${state.config.ai_available ? "" : " · no key"}</option></select><button class="button small" data-action="retry"${["Qualified", "Archived"].includes(l.status) ? " disabled" : ""}>${icon("refresh")}Retry</button></div>${["Qualified", "Archived"].includes(l.status) ? '<p>Move to Reviewing to reprocess.</p>' : ""}</div></aside></div>`;
  $("#lead-status").addEventListener("change", async e => { await mutate({ status: e.target.value }); });
}
function detailBody(l) {
  if (state.detailTab === "activity") return `<div class="panel">${l.events.map(event => `<div class="activity-event"><span class="event-icon">${icon(event.kind === "approved" ? "check" : event.kind === "draft_edited" ? "edit" : "clock")}</span><div><strong>${esc(event.kind.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()))}</strong><p>${esc(event.detail)}</p><small>${esc(date(event.created_at))}</small></div></div>`).join("")}</div>`;
  if (state.detailTab === "reply") return `<div class="panel"><div class="panel-heading"><h3>A thoughtful starting point</h3><span class="badge status-New">Human review required</span></div><p class="muted">Edit the wording before approving. Relay never sends this message.</p><label for="reply-text" class="status-label">Reply text</label><textarea id="reply-text" class="reply-area" maxlength="12000">${esc(l.draft)}</textarea><div class="reply-actions"><button class="button small" data-action="copy-reply">${icon("copy")}Copy current text</button><button class="button small" data-action="save-reply">Save draft</button><button class="button small primary" data-action="approve-reply">${icon("check")}Save & approve</button></div>${l.approved_at ? `<div class="approval-note">Approved ${esc(date(l.approved_at))}. Editing and saving resets approval. Nothing has been sent.</div>` : ""}</div>`;
  const fields = [["name", "Name"], ["company", "Company"], ["email", "Email"], ["phone", "Phone"], ["service", "Service"], ["budget", "Stated budget"], ["timeline", "Timeline"]];
  return `<section class="panel"><div class="panel-heading"><h3>The original conversation</h3><span class="source-label">${icon(sourceIcon(l.source))}${esc(l.source)}</span></div><p class="raw-message">${esc(l.raw)}</p></section><section class="panel"><div class="panel-heading"><h3>${state.editing ? "Correct the details" : "What we picked up"}</h3><button class="button small" data-action="edit-facts">${state.editing ? "Cancel" : `${icon("edit")}Correct facts`}</button></div>${state.editing ? `<p class="muted">Enter a value and an exact supporting quote from the original message. Leave both blank to mark unknown. Service must be Ecommerce, Automation, Website, AI assistant, or SEO. Saving recalculates priority and replaces the reply draft.</p><form id="fact-form" class="fact-editor">${fields.map(([key, label]) => `<div class="fact-edit-row"><label>${label}<input name="${key}-value" value="${esc(fact(l, key))}" maxlength="500"></label><label>Evidence quotation<input name="${key}-evidence" value="${esc(l.facts[key]?.evidence || "")}" maxlength="1000"></label></div>`).join("")}<button type="submit" class="button primary">Save corrected facts</button></form>` : `<div class="fact-grid">${fields.map(([key, label]) => `<div class="fact-item"><div class="fact-label">${label}</div><div class="fact-value ${l.facts[key] ? "" : "missing"}">${esc(fact(l, key) || "Not provided")}</div>${l.facts[key] ? `<div class="evidence">${esc(l.facts[key].evidence)}</div>` : ""}</div>`).join("")}</div><p class="muted">Quotes point back to the message. Check context, especially for negations or multiple services.</p>`}</section>`;
}
async function mutate(body, endpoint = "", method = "PATCH") {
  const l = state.lead;
  const controls = $$("button, select", $("#lead-content"));
  controls.forEach(b => { b.disabled = true; });
  try {
    state.lead = await api(`/leads/${l.id}${endpoint}`, { method, body: JSON.stringify({ version: l.version, ...body }) });
    state.leads = await api("/leads");
    render();
    renderLead();
    return true;
  } catch (error) {
    const el = $("#detail-error");
    el.textContent = error.message;
    el.hidden = false;
    return false;
  } finally { controls.forEach(b => { b.disabled = false; }); }
}

document.addEventListener("click", async e => {
  const nav = e.target.closest("[data-view]");
  if (nav) { state.view = nav.dataset.view; render(); return; }
  const tab = e.target.closest("[data-tab]");
  if (tab) { state.tab = tab.dataset.tab; syncTabs(); renderRows(); return; }
  const detailTab = e.target.closest("[data-detail-tab]");
  if (detailTab) {
    // Keep unsaved reply text in memory while navigating within this enquiry.
    if ($("#reply-text")) state.lead.draft = $("#reply-text").value;
    state.detailTab = detailTab.dataset.detailTab; state.editing = false; renderLead(); return;
  }
  const lead = e.target.closest("[data-lead]");
  if (lead) { await openLead(lead.dataset.lead); return; }
  const action = e.target.closest("[data-action]");
  if (!action) return;
  if (action.dataset.action === "capture") openCapture();
  if (action.dataset.action === "demo") await loadDemo(action);
  if (action.dataset.action === "clear-filters") { state.search = ""; state.tab = "all"; state.source = "all"; renderInbox(); }
  if (action.dataset.action === "close-lead") $("#lead-dialog").close();
  if (action.dataset.action === "edit-facts") { state.editing = !state.editing; renderLead(); }
  if (action.dataset.action === "retry") {
    const mode = $("#retry-mode").value;
    if (await mutate({ mode }, "/retry", "POST")) toast("Enquiry reprocessed. Review the refreshed facts and reply.");
  }
  if (["save-reply", "approve-reply"].includes(action.dataset.action)) {
    const approve = action.dataset.action === "approve-reply";
    const draft = $("#reply-text").value;
    if (await mutate({ draft, approve })) toast(approve ? "Reply approved. Nothing has been sent." : "Reply draft saved.");
  }
  if (action.dataset.action === "copy-reply") {
    try { await navigator.clipboard.writeText($("#reply-text").value); toast("Reply copied. Review before sharing."); }
    catch { toast("Clipboard unavailable. Select the reply text and copy it manually.", true); }
  }
});
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("tr[data-lead]")) { e.preventDefault(); openLead(e.target.dataset.lead); }
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName) && !$("dialog[open]")) { e.preventDefault(); $("#search")?.focus(); }
});
document.addEventListener("submit", async e => {
  if (e.target.id !== "fact-form") return;
  e.preventDefault();
  const form = new FormData(e.target);
  const facts = {};
  for (const key of ["name", "company", "email", "phone", "service", "budget", "timeline"]) {
    const value = form.get(`${key}-value`).trim();
    const evidence = form.get(`${key}-evidence`).trim();
    facts[key] = value || evidence ? { value, evidence } : null;
  }
  if (await mutate({ facts })) { state.editing = false; renderLead(); toast("Facts corrected. Priority and reply recalculated."); }
});
$("#close-capture").addEventListener("click", () => $("#capture-dialog").close());
$("#load-demo").addEventListener("click", e => loadDemo(e.currentTarget));
$("#scenario").addEventListener("change", e => {
  const item = state.scenarios.find(s => s.key === e.target.value);
  if (!item) return;
  $("#enquiry-text").value = item.text;
  $("#source").value = item.source;
  $("#simulate").checked = !!item.simulate_failure;
  $("#char-count").textContent = `${item.text.length.toLocaleString()} / 12,000`;
});
$("#enquiry-text").addEventListener("input", e => { $("#char-count").textContent = `${e.target.value.length.toLocaleString()} / 12,000`; });
$("#capture-form").addEventListener("submit", async e => {
  e.preventDefault();
  const button = $("#capture-submit");
  button.disabled = true; button.textContent = "Finding the details…";
  $("#capture-error").hidden = true;
  try {
    const result = await api("/leads", { method: "POST", body: JSON.stringify({ text: $("#enquiry-text").value, source: $("#source").value, mode: $("#mode").value, simulate_failure: $("#simulate").checked }) });
    $("#capture-dialog").close();
    e.target.reset(); $("#char-count").textContent = "0 / 12,000";
    await refresh();
    toast(result.duplicate ? "This enquiry is already here. Opening the existing record." : "Enquiry organised. Let’s review the details.");
    await openLead(result.lead.id);
  } catch (error) { $("#capture-error").textContent = error.message; $("#capture-error").hidden = false; }
  finally { button.disabled = false; button.innerHTML = 'Organise enquiry <span>↗</span>'; }
});

async function init() {
  decorateIcons();
  try {
    const [leads, config, scenarios] = await Promise.all([api("/leads"), api("/config"), api("/scenarios")]);
    Object.assign(state, { leads, config, scenarios });
    $("#scenario").innerHTML += scenarios.map(s => `<option value="${esc(s.key)}">${esc(s.label)}</option>`).join("");
    if (!config.ai_available) { $("#ai-option").disabled = true; $("#ai-option").textContent = "AI + rules · configure server key first"; }
    render();
  } catch (error) {
    $("#main").innerHTML = `<div class="load-error"><h2>We couldn’t reach the workspace.</h2><p>${esc(error.message)}</p><p>Check that the local server is running, then reload this page.</p><a href="/" class="button">Try again ↗</a></div>`;
  }
}
init();
