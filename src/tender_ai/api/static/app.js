"use strict";

const SAMPLE_PROFILE = {
  name: "Example staffing agency",
  annual_turnover_eur_ex_vat: {
    2021: 150000,
    2022: 180000,
    2023: 210000,
    2024: 240000,
    2025: 260000,
  },
  services: {
    "Temporary staffing": [
      "personale temporaneo",
      "somministrazione lavoro",
      "somministrazione di lavoro",
      "temporary staff",
    ],
    "Cleaning staff": ["addetti alle pulizie", "cleaning staff"],
  },
  cpv_prefixes: ["796", "909"],
  regions: ["Calabria", "Basilicata"],
};

const KNOWN_STATUSES = new Set(["pass", "fail", "review", "unknown", "not_applicable"]);
const KNOWN_DECISIONS = new Set([
  "shortlist",
  "review",
  "reject",
  "outside_region",
  "ineligible",
  "expired",
]);
const KNOWN_MODES = new Set(["extractive", "extractive_fallback", "llm", "refusal"]);
const INDEXABLE_TYPES = new Set([
  "pdf",
  "doc",
  "docx",
  "rtf",
  "odt",
  "xls",
  "xlsx",
  "ods",
  "xml",
  "txt",
  "csv",
  "p7m",
  "png",
  "jpg",
  "jpeg",
  "tif",
  "tiff",
  "bmp",
  "webp",
]);

const state = {
  offset: 0,
  limit: 10,
  total: 0,
  query: "",
  openOnly: true,
  withDocuments: false,
  sort: "deadline",
  selectedTenderId: null,
};

let apiKey = "";
try {
  apiKey = localStorage.getItem("tenderAi.apiKey") || "";
} catch (_error) {
  apiKey = "";
}

const $ = (id) => document.getElementById(id);

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "text") {
      node.textContent = String(value);
    } else if (key === "className") {
      node.className = value;
    } else if (key === "dataset") {
      Object.assign(node.dataset, value);
    } else if (typeof value === "function") {
      node.addEventListener(key.replace(/^on/, ""), value);
    } else if (value === true) {
      node.setAttribute(key, "");
    } else {
      node.setAttribute(key, String(value));
    }
  }
  for (const child of children.flat()) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function clear(node) {
  node.replaceChildren();
}

function emptyState(title, text) {
  return el("div", { className: "empty-state" }, el("h2", { text: title }), el("p", { text }));
}

function formatCount(value) {
  const number = Number(value || 0);
  return Number.isFinite(number) ? number.toLocaleString() : "0";
}

function formatScore(value) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(3) : "—";
}

function formatMoney(value, currency) {
  if (typeof value !== "number" || value <= 0) return "Not stated";
  return new Intl.NumberFormat("en-IE", {
    style: "currency",
    currency: /^[A-Z]{3}$/.test(currency || "") ? currency : "EUR",
    maximumFractionDigits: 0,
  }).format(value);
}

function formatDeadline(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})(?: (\d{2}:\d{2}))?/.exec(value || "");
  if (!match) return value || "Not recorded";
  const day = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])));
  const text = day.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  return match[4] ? `${text}, ${match[4]}` : text;
}

function romeNow() {
  // Deadlines are in Italian time. The Swedish format is YYYY-MM-DD HH:MM.
  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Rome",
    dateStyle: "short",
    timeStyle: "short",
  }).format(new Date());
}

function daysLeft(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value || "");
  if (!match) return null;
  const now = romeNow();
  if (value.slice(0, 16) < now.slice(0, value.length)) return -1;
  const [year, month, dayOfMonth] = now.slice(0, 10).split("-").map(Number);
  const today = Date.UTC(year, month - 1, dayOfMonth);
  return Math.round((Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])) - today) / 86400000);
}

function deadlineChip(value) {
  const days = daysLeft(value);
  if (days === null) return null;
  if (days < 0) return el("span", { className: "chip decision-expired", text: "Closed" });
  const text = days === 0 ? "Closes today" : days === 1 ? "1 day left" : `${days} days left`;
  return el("span", { className: `chip ${days <= 7 ? "warn" : "status-pass"}`, text });
}

function friendlyStatus(value) {
  return String(value || "").replaceAll("_", " ");
}

function formatEvidence(item) {
  if (item === null || item === undefined) return "";
  if (typeof item !== "object") return String(item);
  const parts = [];
  if (item.label) {
    parts.push(String(item.label));
  } else if (item.source) {
    parts.push(item.page ? `${item.source}, p. ${item.page}` : String(item.source));
  }
  if (item.excerpt) parts.push(String(item.excerpt));
  if (!parts.length) return JSON.stringify(item);
  return parts.join(" — ");
}

async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (apiKey) headers.set("X-API-Key", apiKey);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch (_error) {
    throw new Error("Could not reach the local API. Check that the server is running.");
  }
  let body = null;
  if ((response.headers.get("content-type") || "").includes("application/json")) {
    body = await response.json().catch(() => null);
  }
  if (!response.ok) {
    let detail = body && body.detail;
    if (Array.isArray(detail)) {
      detail = detail.map((item) => item.msg || JSON.stringify(item)).join("; ");
    }
    if (!detail) detail = `Request failed (${response.status})`;
    if (response.status === 401) {
      detail = `${detail} Enter the configured API key above if needed.`;
    }
    throw new Error(detail);
  }
  return body;
}

async function loadHealth() {
  const pill = $("health-status");
  const tenders = $("health-tenders");
  const indexed = $("health-indexed");
  const ai = $("health-ai");
  pill.textContent = "Checking service…";
  pill.dataset.state = "loading";
  try {
    const data = await apiFetch("/health");
    pill.textContent = "API online";
    pill.dataset.state = "ok";
    tenders.textContent = `${formatCount(data.tenders)} notices`;
    indexed.textContent = `${formatCount(data.indexed_tenders)} indexed`;
    ai.textContent = data.ai_available ? "Local AI ready" : "Local AI unavailable";
    ai.dataset.state = data.ai_available ? "ok" : "warn";
  } catch (error) {
    pill.textContent = "API unavailable";
    pill.dataset.state = "error";
    tenders.textContent = error.message;
    indexed.textContent = "";
    ai.textContent = "";
  }
}

function renderTenderCard(item) {
  const selected = item.tender_id === state.selectedTenderId;
  const card = el("button", {
    type: "button",
    className: `tender-card${selected ? " selected" : ""}`,
    "data-tender-id": item.tender_id,
    "aria-pressed": selected ? "true" : "false",
    onclick: () => selectTender(item.tender_id),
  });

  const top = el("div", { className: "card-top" }, el("span", { className: "mono", text: item.tender_id }));
  const deadline = item.deadline_at || item.deadline;
  top.append(
    deadlineChip(deadline) || "",
    item.deadline_changes > 0 ? el("span", { className: "chip mode-llm", text: "Deadline moved" }) : "",
    el("span", {
      className: "chip subtle",
      text: item.document_count > 0 ? `${item.document_count} documents` : "Notice only",
    }),
  );
  card.append(top);
  card.append(el("h3", { className: "card-title", text: item.title || "Untitled notice" }));
  if (item.buyer) card.append(el("p", { className: "card-buyer", text: item.buyer }));

  const meta = el("div", { className: "card-meta" });
  meta.append(
    el("strong", { className: "card-value", text: formatMoney(item.estimated_value, item.currency) }),
    el("span", { text: `Deadline ${formatDeadline(deadline)}` }),
  );
  if (item.cpv_codes && item.cpv_codes.length) {
    const extra = item.cpv_codes.length > 2 ? ` +${item.cpv_codes.length - 2}` : "";
    meta.append(el("span", { className: "mono", text: `CPV ${item.cpv_codes.slice(0, 2).join(", ")}${extra}` }));
  }
  card.append(meta);
  return card;
}

function renderTenders(data) {
  const list = $("tender-list");
  const items = data.items || [];
  clear(list);
  if (!items.length) {
    list.append(emptyState("No notices found", "Try a different search term or clear a filter."));
  } else {
    for (const item of items) list.append(renderTenderCard(item));
  }

  const total = Number(data.total || 0);
  const start = total ? state.offset + 1 : 0;
  const end = state.offset + items.length;
  $("tender-summary").textContent = total
    ? `Showing ${formatCount(start)}–${formatCount(end)} of ${formatCount(total)} notices`
    : "No notices matched.";

  const pages = Math.max(1, Math.ceil(total / state.limit));
  const current = Math.floor(state.offset / state.limit) + 1;
  $("page-label").textContent = `Page ${current} of ${pages}`;
  $("prev-page").disabled = state.offset <= 0;
  $("next-page").disabled = state.offset + state.limit >= total;
}

async function loadTenders() {
  const list = $("tender-list");
  const summary = $("tender-summary");
  summary.textContent = "Loading notices…";
  clear(list);
  const params = new URLSearchParams({
    limit: String(state.limit),
    offset: String(state.offset),
  });
  if (state.query) params.set("q", state.query);
  params.set("sort", state.sort);
  if (state.openOnly) params.set("open_only", "true");
  if (state.withDocuments) params.set("with_documents", "true");
  try {
    const data = await apiFetch(`/tenders?${params.toString()}`);
    state.total = Number(data.total || 0);
    if (state.offset > 0 && state.offset >= state.total) {
      state.offset = Math.max(0, Math.floor(Math.max(0, state.total - 1) / state.limit) * state.limit);
      return loadTenders();
    }
    renderTenders(data);
  } catch (error) {
    summary.textContent = "Could not load notices.";
    list.replaceChildren(emptyState("Notices unavailable", error.message));
    $("page-label").textContent = "";
    $("prev-page").disabled = true;
    $("next-page").disabled = true;
  }
}

function updateSelectedCard() {
  for (const card of document.querySelectorAll(".tender-card")) {
    const selected = card.dataset.tenderId === state.selectedTenderId;
    card.setAttribute("aria-pressed", selected ? "true" : "false");
    card.classList.toggle("selected", selected);
  }
}

async function selectTender(tenderId) {
  state.selectedTenderId = tenderId;
  updateSelectedCard();
  const panel = $("detail-panel");
  panel.replaceChildren(
    el("div", { className: "detail-card" }, el("p", { className: "muted", text: "Loading notice…" })),
  );
  try {
    const detail = await apiFetch(`/tenders/${encodeURIComponent(tenderId)}`);
    if (state.selectedTenderId !== tenderId) return;
    renderDetail(detail);
  } catch (error) {
    if (state.selectedTenderId !== tenderId) return;
    panel.replaceChildren(
      emptyState("Could not load notice", error.message),
    );
  }
}

function fact(label, value) {
  return el("div", { className: "fact" }, el("dt", { text: label }), el("dd", { text: value }));
}

function renderAnswer(result) {
  const fragment = document.createDocumentFragment();
  const head = el("div", { className: "answer-head" });
  const mode = KNOWN_MODES.has(result.mode) ? result.mode : "extractive";
  head.append(el("span", { className: `chip mode-${mode}`, text: result.mode || "answer" }));
  if (result.low_confidence) head.append(el("span", { className: "chip warn", text: "low confidence" }));
  if (typeof result.top_score === "number") {
    head.append(el("span", { className: "muted small", text: `top score ${formatScore(result.top_score)}` }));
  }
  fragment.append(head);
  fragment.append(el("p", { className: "answer-text", text: result.answer || "" }));

  const citations = result.citations || [];
  if (citations.length) {
    const section = el("section", { className: "answer-citations" }, el("h3", { text: "Citations" }));
    const list = el("ul", { className: "citation-list" });
    for (const citation of citations) {
      const item = el("li", { className: "citation" });
      item.append(
        el(
          "div",
          { className: "citation-head" },
          el("strong", { text: citation.label || `${citation.source}, p. ${citation.page}` }),
          el("span", { className: "muted small", text: `score ${formatScore(citation.score)}` }),
        ),
      );
      if (citation.excerpt) item.append(el("blockquote", { text: citation.excerpt }));
      list.append(item);
    }
    section.append(list);
    fragment.append(section);
  }

  const passages = result.passages || [];
  if (passages.length) {
    const details = el("details", { className: "passages" });
    details.append(el("summary", { text: `Retrieved passages (${passages.length})` }));
    const list = el("ol", { className: "passage-list" });
    for (const hit of passages) {
      const item = el("li", { className: "passage" });
      item.append(
        el(
          "div",
          { className: "passage-head" },
          el("strong", { text: hit.label || "" }),
          el("span", { className: "muted small", text: `score ${formatScore(hit.score)}` }),
        ),
      );
      item.append(el("p", { className: "passage-text", text: hit.text || "" }));
      list.append(item);
    }
    details.append(list);
    fragment.append(details);
  }
  return fragment;
}

function renderAskSection(detail) {
  const section = el("section", { className: "ask-form" });
  const hasDocuments = (detail.documents || []).length > 0;
  const canIndex = (detail.documents || []).some((doc) =>
    INDEXABLE_TYPES.has(String(doc.type || "").toLowerCase()),
  );
  if (!hasDocuments) {
    section.append(el("p", { className: "hint", text: "No buyer files are saved for this notice, so document questions are unavailable." }));
    return section;
  }
  if (!canIndex) {
    section.append(
      el("p", {
        className: "hint",
        text: "No saved documents in a readable format (PDF, Office, text, XML or image) are available for document questions.",
      }),
    );
    return section;
  }

  const label = el("label", { className: "field-label", for: "question-input", text: detail.document_count > 0 ? "Ask about the saved documents" : "Ask about the public notice",
  });
  const input = el("input", {
    id: "question-input",
    type: "text",
    maxlength: "1000",
    placeholder: "e.g. What is the bid submission deadline?",
    autocomplete: "off",
    required: true,
  });
  const button = el("button", { type: "submit", className: "button primary", text: "Ask" });
  const error = el("p", { className: "error", role: "alert", hidden: true });
  const answer = el("div", { className: "answer-panel", hidden: true });
  const form = el(
    "form",
    {},
    label,
    el("div", { className: "ask-row" }, input, button),
    el("p", {
      className: "hint",
      text: "Answers quote cited pages or refuse when evidence is weak. Questions need the optional local AI model. Not legal advice.",
    }),
    error,
    answer,
  );
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question) return;
    error.hidden = true;
    answer.hidden = true;
    clear(answer);
    button.disabled = true;
    button.textContent = "Searching…";
    try {
      const result = await apiFetch(
        `/tenders/${encodeURIComponent(detail.tender_id)}/questions`,
        { method: "POST", body: JSON.stringify({ question }) },
      );
      if (!answer.isConnected) return;
      answer.replaceChildren(renderAnswer(result));
      answer.hidden = false;
    } catch (requestError) {
      if (error.isConnected) {
        error.textContent = requestError.message;
        error.hidden = false;
      }
    } finally {
      if (button.isConnected) {
        button.disabled = false;
        button.textContent = "Ask";
      }
    }
  });
  section.append(form);
  return section;
}

function englishDuration(value) {
  const units = { giorni: "days", settimane: "weeks", mesi: "months", anni: "years" };
  return String(value).replace(/giorni|settimane|mesi|anni/, (unit) => units[unit]);
}

function renderBuyerPage(detail) {
  const box = el("div", { className: "buyer-box" });
  const page = (detail.buyer_pages || []).find((link) => /^https?:\/\//i.test(link));
  box.append(
    el("p", {
      text:
        detail.document_count > 0
          ? "Saved files may be incomplete. Check the buyer's page for later notices."
          : "Only the public notice is available here. Get the full bidding documents from the buyer.",
    }),
  );
  if (page) {
    box.append(
      el("a", { className: "button primary", href: page, target: "_blank", rel: "noopener noreferrer", text: "Open buyer page ↗" }),
    );
  }
  return box;
}

function renderClauses(title, clauses, empty) {
  const section = el("section", { className: "detail-section" }, el("h3", { text: title }));
  if (!clauses.length) {
    section.append(el("p", { className: "hint", text: empty }));
    return section;
  }
  const row = (clause) =>
    el(
      "details",
      { className: "clause" },
      el(
        "summary",
        {},
        el("strong", { text: clause.title }),
        el("span", { text: clause.detail }),
        el("span", { className: "muted small", text: `page ${clause.page}` }),
      ),
      el("blockquote", { text: clause.excerpt }),
      el("p", { className: "hint", text: `${clause.source}, page ${clause.page}` }),
    );
  for (const clause of clauses.slice(0, 8)) section.append(row(clause));
  if (clauses.length > 8) {
    section.append(
      el("details", { className: "more" }, el("summary", { text: `Show ${clauses.length - 8} more` }), clauses.slice(8).map(row)),
    );
  }
  return section;
}

function renderHistory(steps) {
  if (steps.length < 2) return null;
  const list = el("ol", { className: "timeline" });
  steps.forEach((step, index) => {
    const current = index === steps.length - 1;
    list.append(
      el(
        "li",
        { className: current ? "current" : "" },
        el("strong", { text: formatDeadline(step.deadline) }),
        current ? el("span", { className: "chip status-pass", text: "Current" }) : "",
        el("span", { className: "muted small", text: `Published ${formatDeadline(step.published)} · notice ${step.notice}` }),
      ),
    );
  });
  const moves = steps.length - 1;
  return el(
    "section",
    { className: "detail-section" },
    el("h3", { text: `Deadline moved ${moves === 1 ? "once" : `${moves} times`}` }),
    list,
    el("p", { className: "hint", text: "From the official TED notices. Confirm the latest date with the buyer." }),
  );
}

function renderDetail(detail) {
  const panel = $("detail-panel");
  const article = el("article", { className: "detail-card" });
  article.append(el("p", { className: "eyebrow mono", text: detail.tender_id }));
  article.append(el("h2", { className: "detail-title", text: detail.title || "Untitled notice" }));
  if (detail.buyer) article.append(el("p", { className: "detail-buyer", text: detail.buyer }));

  const facts = el("dl", { className: "facts" });
  facts.append(
    fact("Deadline (Italian time)", formatDeadline(detail.deadline_at || detail.deadline)),
    fact("Estimated value", formatMoney(detail.estimated_value, detail.currency)),
    fact("Duration", (detail.durations || []).map(englishDuration).join(", ") || "Not stated"),
    fact("Publication", detail.publication_date ? String(detail.publication_date).slice(0, 10) : "Not recorded"),
    fact("Buyer documents", formatCount(detail.document_count)),
    fact("Searchable pages", formatCount(detail.indexed_pages)),
  );
  const chip = deadlineChip(detail.deadline_at || detail.deadline);
  if (chip) article.append(el("div", { className: "tag-row" }, chip));
  article.append(facts);
  article.append(renderBuyerPage(detail));
  const history = renderHistory(detail.history || []);
  if (history) article.append(history);
  if (detail.document_count > 0) {
    article.append(
      renderClauses(
        "Who can bid",
        detail.eligibility || [],
        "No clear rule found. This does not mean there is none, so check the documents.",
      ),
      renderClauses(
        "Penalties",
        detail.penalties || [],
        "No clear penalty found. This does not mean there is none, so check the contract terms.",
      ),
      el("p", { className: "hint", text: "Found automatically and may miss rules. Open a line to read the original text." }),
    );
  }
  if (detail.description) {
    article.append(
      el("section", { className: "detail-section" }, el("h3", { text: "Description" }), el("p", { className: "detail-text", text: detail.description })),
    );
  }
  for (const [title, items] of [["Requirements in the notice", detail.requirements], ["Bid guarantee", detail.guarantee]]) {
    if (!items || !items.length) continue;
    const list = el("ul", { className: "deadline-list" });
    for (const item of items) list.append(el("li", { text: item }));
    article.append(el("section", { className: "detail-section" }, el("h3", { text: title }), list));
  }

  if (detail.cpv_codes && detail.cpv_codes.length) {
    const tags = el("div", { className: "tag-row" });
    for (const code of detail.cpv_codes) tags.append(el("span", { className: "chip subtle mono", text: code }));
    article.append(tags);
  }
  if (detail.place_of_performance && detail.place_of_performance.length) {
    const tags = el("div", { className: "tag-row" });
    for (const place of detail.place_of_performance) {
      tags.append(el("span", { className: "chip subtle", text: place }));
    }
    article.append(tags);
  }

  if (detail.deadlines && detail.deadlines.length > 1) {
    const section = el("section", { className: "detail-section" }, el("h3", { text: "Deadlines by lot" }));
    const list = el("ul", { className: "deadline-list" });
    for (const deadline of detail.deadlines) list.append(el("li", { text: formatDeadline(deadline) }));
    section.append(list);
    article.append(section);
  }

  const documentsSection = el("section", { className: "detail-section" }, el("h3", { text: "Saved documents" }));
  const documents = detail.documents || [];
  if (!documents.length) {
    documentsSection.append(el("p", { className: "hint", text: "No buyer files are saved for this notice." }));
  } else {
    const table = el("table", { className: "doc-table" });
    const headRow = el("tr", {});
    for (const heading of ["File", "Type", "Pages", "Chunks"]) {
      headRow.append(el("th", { scope: "col", text: heading }));
    }
    table.append(el("thead", {}, headRow));
    const body = el("tbody", {});
    for (const doc of documents) {
      body.append(
        el(
          "tr",
          {},
          el("td", { className: "doc-name", text: doc.name }),
          el("td", { text: doc.type }),
          el("td", { className: "num", text: formatCount(doc.pages) }),
          el("td", { className: "num", text: formatCount(doc.chunks) }),
        ),
      );
    }
    table.append(body);
    documentsSection.append(table);
  }
  article.append(documentsSection);
  article.append(renderAskSection(detail));
  panel.replaceChildren(article);
  updateSelectedCard();
}

function renderMatchCard(result) {
  const card = el("article", { className: "match-card card" });
  const decision = KNOWN_DECISIONS.has(result.decision) ? result.decision : "reject";
  const heading = el("div", { className: "match-heading" });
  const tags = el("div", { className: "match-tags" });
  tags.append(
    el("span", { className: `chip decision-${decision}`, text: friendlyStatus(result.decision) }),
    el("span", { className: "mono small", text: result.tender_id }),
  );
  heading.append(tags);
  heading.append(el("h3", { text: result.title || "Untitled notice" }));
  if (result.buyer) heading.append(el("p", { className: "muted small", text: result.buyer }));

  const side = el("div", { className: "score-side" });
  side.append(
    el("span", { className: "score-label", text: "score / 100" }),
    el("span", { className: "muted small", text: result.deadline ? `Deadline ${formatDeadline(result.deadline)}` : "Deadline n/a" }),
  );
  const head = el(
    "div",
    { className: "match-head" },
    el("span", { className: "score-badge", text: String(result.score) }),
    heading,
    side,
  );
  card.append(head);

  const reasons = result.reasons || [];
  if (reasons.length) {
    const details = el("details", { className: "reasons", open: result.decision === "shortlist" || result.decision === "review" });
    details.append(el("summary", { text: `Why this decision (${reasons.length})` }));
    const list = el("ul", {});
    for (const reason of reasons) list.append(el("li", { text: reason }));
    details.append(list);
    card.append(details);
  }

  const grid = el("div", { className: "signal-grid" });
  for (const signal of result.signals || []) {
    const status = KNOWN_STATUSES.has(signal.status) ? signal.status : "neutral";
    const box = el("div", { className: "signal" });
    box.append(
      el(
        "div",
        { className: "signal-head" },
        el("span", { className: "signal-name", text: signal.name }),
        el("span", { className: "signal-weight", text: `weight ${signal.weight}` }),
        el("span", { className: `chip status-${status}`, text: friendlyStatus(signal.status) }),
      ),
    );
    box.append(el("p", { className: "signal-detail", text: signal.detail || "" }));
    const evidence = signal.evidence || [];
    if (evidence.length) {
      const list = el("ul", { className: "evidence-list" });
      for (const item of evidence) list.append(el("li", { text: formatEvidence(item) }));
      box.append(list);
    }
    grid.append(box);
  }
  card.append(grid);
  return card;
}

function renderMatch(data) {
  const container = $("match-results");
  clear(container);
  const summary = el("section", { className: "match-summary card" });
  summary.append(
    el(
      "div",
      { className: "match-summary-head" },
      el("h2", { text: data.profile || "Match results" }),
      el("span", { className: "muted small", text: `${formatCount(data.evaluated)} evaluated · ${formatCount(data.shown)} shown` }),
    ),
  );
  const chips = el("div", { className: "summary-chips" });
  const entries = Object.entries(data.summary || {}).sort((first, second) => second[1] - first[1]);
  if (!entries.length) chips.append(el("span", { className: "muted small", text: "No decisions recorded." }));
  for (const [decision, count] of entries) {
    const safe = KNOWN_DECISIONS.has(decision) ? decision : "reject";
    chips.append(el("span", { className: `chip decision-${safe}`, text: `${friendlyStatus(decision)} ${formatCount(count)}` }));
  }
  summary.append(chips);
  summary.append(el("p", { className: "hint", text: "Scores are advisory. Open the cited pages and review eligibility before bidding." }));
  container.append(summary);

  const results = data.results || [];
  if (!results.length) {
    container.append(
      emptyState("No notices to show", "No notices matched the current filter. Enable “Include rejected and expired notices” to see all decisions."),
    );
    return;
  }
  const list = el("div", { className: "card-list" });
  for (const result of results) list.append(renderMatchCard(result));
  container.append(list);
}

async function handleMatch(event) {
  event.preventDefault();
  const errorNode = $("match-error");
  errorNode.hidden = true;
  errorNode.textContent = "";

  let profile;
  try {
    profile = JSON.parse($("profile-json").value);
    if (!profile || typeof profile !== "object" || Array.isArray(profile)) {
      throw new Error("The profile must be a JSON object.");
    }
  } catch (error) {
    errorNode.textContent = `Invalid profile JSON: ${error.message}`;
    errorNode.hidden = false;
    return;
  }

  const today = $("match-today").value || null;
  const includeAll = $("match-all").checked;
  const button = event.submitter || $("match-form").querySelector('button[type="submit"]');
  const results = $("match-results");
  button.disabled = true;
  button.textContent = "Screening…";
  results.replaceChildren(el("div", { className: "empty-state" }, el("p", { text: "Screening saved notices…" })));
  try {
    const data = await apiFetch("/match", {
      method: "POST",
      body: JSON.stringify({ profile, today, include_all: includeAll, limit: includeAll ? 0 : 20 }),
    });
    renderMatch(data);
  } catch (error) {
    results.replaceChildren(emptyState("Matching failed", error.message));
  } finally {
    button.disabled = false;
    button.textContent = "Rank notices";
  }
}

function setupTabs() {
  const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
  function activate(selected) {
    for (const tab of tabs) {
      const active = tab === selected;
      tab.setAttribute("aria-selected", String(active));
      tab.classList.toggle("active", active);
      const panel = document.getElementById(tab.getAttribute("aria-controls"));
      if (panel) panel.hidden = !active;
    }
  }
  for (const tab of tabs) {
    tab.addEventListener("click", () => activate(tab));
    tab.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      event.preventDefault();
      const index = tabs.indexOf(tab);
      const next = tabs[(index + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      activate(next);
      next.focus();
    });
  }
}

function initialize() {
  const apiKeyInput = $("api-key");
  apiKeyInput.value = apiKey;
  apiKeyInput.addEventListener("change", () => {
    apiKey = apiKeyInput.value.trim();
    try {
      if (apiKey) localStorage.setItem("tenderAi.apiKey", apiKey);
      else localStorage.removeItem("tenderAi.apiKey");
    } catch (_error) {
      // Storage can be disabled in privacy mode; the key still works for this page.
    }
    loadHealth();
    loadTenders();
    if (state.selectedTenderId) selectTender(state.selectedTenderId);
  });

  $("profile-json").value = JSON.stringify(SAMPLE_PROFILE, null, 2);
  $("search-form").addEventListener("submit", (event) => {
    event.preventDefault();
    state.query = $("search-query").value.trim();
    state.offset = 0;
    loadTenders();
  });
  for (const id of ["open-only", "with-documents", "sort-order"]) {
    $(id).addEventListener("change", () => {
      state.query = $("search-query").value.trim();
      state.openOnly = $("open-only").checked;
      state.withDocuments = $("with-documents").checked;
      state.sort = $("sort-order").value;
      state.offset = 0;
      loadTenders();
    });
  }
  $("prev-page").addEventListener("click", () => {
    if (state.offset < state.limit) return;
    state.offset -= state.limit;
    loadTenders();
  });
  $("next-page").addEventListener("click", () => {
    if (state.offset + state.limit >= state.total) return;
    state.offset += state.limit;
    loadTenders();
  });
  $("match-form").addEventListener("submit", handleMatch);

  setupTabs();
  loadHealth();
  loadTenders();
}

document.addEventListener("DOMContentLoaded", initialize);
