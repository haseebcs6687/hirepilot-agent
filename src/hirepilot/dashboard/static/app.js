"use strict";
// Job posts are written by strangers, so everything is shown with textContent.
const $ = (id) => document.getElementById(id);
const STATES = { pending_review: "Draft to review", rejected_fact_check: "Draft rejected", edited: "Draft edited" };
let companies = [];
let current = null;
let draft = null;
let opening = 0;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function fail(message) {
  $("error").textContent = message || "";
  $("error").hidden = !message;
}

async function api(path, method = "GET", data) {
  let response;
  try {
    response = await fetch(path, {
      method,
      headers: data ? { "Content-Type": "application/json" } : {},
      body: data ? JSON.stringify(data) : undefined,
    });
  } catch {
    throw new Error("The dashboard server is not running. Start it again with: hirepilot dashboard");
  }
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(answer.error || "Something went wrong. Look at the terminal for details.");
  return answer;
}

function showList() {
  const words = $("search").value.toLowerCase().trim();
  const shown = companies.filter((c) =>
    (!$("has-email").checked || c.email) && `${c.headline} ${c.matched.join(" ")}`.toLowerCase().includes(words));
  $("count").textContent = shown.length === companies.length ? `(${companies.length})` : `(${shown.length} of ${companies.length})`;
  $("companies").replaceChildren(...shown.map((c) => {
    const item = el("li");
    const button = el("button");
    button.type = "button";
    button.setAttribute("aria-current", String(c.id === current?.id));
    button.append(el("b", c.name), el("small", c.matched.join(", ")));
    const state = c.drafts.at(-1);
    if (state) button.append(el("small", STATES[state] || state, `state ${state}`));
    button.addEventListener("click", () => open(c.id));
    item.append(button);
    return item;
  }));
  $("none").hidden = shown.length > 0;
  $("none").textContent = companies.length ? "No company matches this search." : "No companies yet. Run: hirepilot discover";
}

const changed = () => Boolean(draft) && ($("subject").value !== draft.subject || $("body").value !== draft.body);

function buttons() {
  $("save").disabled = !changed();
}

function showDraft(value) {
  draft = value || null;
  $("editor").hidden = !draft;
  $("no-draft").hidden = Boolean(draft);
  $("copy").hidden = $("save").hidden = !draft;
  $("write").textContent = draft ? "Write another draft" : "Write a draft";
  $("write").className = draft ? "quiet" : "";
  $("done").textContent = "";
  if (!draft) return;
  const rejected = draft.status === "rejected_fact_check";
  $("verdict").className = rejected ? "bad" : "good";
  $("verdict").textContent = rejected ? "Fact check failed. Correct this before you use it:"
    : draft.status === "edited" ? "Your edit passed the rules. The model has not checked it again."
      : "Fact check passed. It can still be wrong, so read it.";
  $("problems").replaceChildren(...draft.problems.map((problem) => el("li", problem)));
  $("subject").value = draft.subject;
  $("body").value = draft.body;
  buttons();
}

async function open(id) {
  if (changed() && !confirm("Leave without saving your changes?")) return;
  const mine = ++opening;
  try {
    const company = await api(`/api/companies/${id}`);
    if (mine !== opening) return;
    current = company;
    fail();
    $("main").hidden = false;
    $("layout").className = "open";
    $("name").textContent = company.name;
    $("to").textContent = company.email ? `To ${company.email}, as written in the post` : "No address in the post. Apply through its link.";
    $("facts").replaceChildren(...company.facts.map((fact) => el("li", fact.claim)));
    $("post").textContent = company.post;
    const link = company.source_url || "";
    $("source").hidden = !link.startsWith("https://");
    $("source").href = link.startsWith("https://") ? link : "";
    showDraft(company.draft_list[0]);
    showList();
  } catch (error) {
    if (mine === opening) fail(error.message);
  }
}

async function busy(button, text, work) {
  const before = button.textContent;
  button.disabled = true;
  button.textContent = text;
  try {
    fail();
    await work();
  } catch (error) {
    fail(error.message);
    if (button.textContent === text) button.textContent = before;
  }
  button.disabled = false;
  buttons();
}

async function reload() {
  const data = await api("/api/companies");
  companies = data.companies;
  $("demo").hidden = !data.demo;
  showList();
}

$("write").addEventListener("click", () => {
  if (changed() && !confirm("Leave without saving your changes?")) return;
  const id = current.id;
  busy($("write"), "Writing and checking…", async () => {
    const written = await api(`/api/companies/${id}/drafts`, "POST", {});
    if (current.id === id) showDraft(written);
    await reload();
  });
});
$("save").addEventListener("click", () => {
  const id = draft.id;
  busy($("save"), "Checking…", async () => {
    const saved = await api(`/api/drafts/${id}`, "PUT", { subject: $("subject").value, body: $("body").value });
    $("save").textContent = "Save changes";
    if (draft?.id === id) {
      showDraft(saved);
      $("done").textContent = "Saved";
    }
    await reload();
  });
});
$("copy").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(`Subject: ${$("subject").value}\n\n${$("body").value}`);
    $("done").textContent = "Copied";
  } catch {
    fail("The browser did not allow copying. Select the text and copy it yourself.");
  }
});
$("back").addEventListener("click", () => {
  if (changed() && !confirm("Leave without saving your changes?")) return;
  showDraft(null);
  current = null;
  $("layout").className = "open-none";
  showList();
});
for (const id of ["subject", "body"]) $(id).addEventListener("input", () => { $("done").textContent = ""; buttons(); });
$("search").addEventListener("input", showList);
$("has-email").addEventListener("change", showList);
addEventListener("beforeunload", (event) => { if (changed()) event.preventDefault(); });

reload().then(() => {
  if (companies.length && matchMedia("(min-width: 761px)").matches) open(companies[0].id);
}).catch((error) => fail(error.message));
