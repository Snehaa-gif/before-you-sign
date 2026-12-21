"use strict";
// Text from documents and the AI is always added as text, never as HTML.
const $ = (id) => document.getElementById(id);
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
let docs = [], current = null, xray = false, lit = {}, busy = false, uploads = true;

function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

async function call(url, options = {}) {
  let response;
  try { response = await fetch(url, options); }
  catch { throw new Error("The app isn't running. Start it again in the terminal."); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "That didn't work. Try again.");
  return data;
}

let timer;
function say(message) {
  $("toast").textContent = message;
  clearTimeout(timer);
  timer = setTimeout(() => { $("toast").textContent = ""; }, 6000);
}

// Turn [AMOUNT_1] into a black bar
function withBars(text) {
  return text.split(/(\[[A-Z]+_\d+\])/).map((part) =>
    /^\[[A-Z]+_\d+\]$/.test(part) ? el("span", "bar", part.slice(1, -1).replace("_", " ").toLowerCase()) : part);
}

// Put a highlighter mark over each quote
function withMarks(text, quotes) {
  const spots = [];
  for (const quote of quotes) {
    const words = quote.trim().split(/\s+/).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const found = new RegExp(words.join("\\s+"), "i").exec(text);
    if (found) spots.push([found.index, found.index + found[0].length]);
  }
  spots.sort((a, b) => a[0] - b[0]);
  const parts = [];
  let at = 0;
  for (const [from, to] of spots) {
    if (from < at) continue;
    parts.push(text.slice(at, from), el("mark", "", text.slice(from, to)));
    at = to;
  }
  return [...parts, text.slice(at)];
}

// On the public link, "Add another" opens the sample you haven't seen yet
const unseen = () => ["asha", "rohan"].find((name) => !docs.some((d) => d.name.startsWith(name)));

function setUp(data) {
  docs = data.documents;
  uploads = data.uploads;
  if (uploads) return;
  $("choose").hidden = $("or").hidden = true;
  $("headline").textContent = "Pick a contract";
  $("warning").textContent = "Both are made up. Uploads are off here to protect people's real documents. Questions go to Google's Gemini, so don't type private details.";
}

function draw() {
  const doc = docs.find((d) => d.id === current) || docs.at(-1);
  current = doc ? doc.id : null;
  $("empty").hidden = !!doc;
  $("paper").hidden = $("tools").hidden = $("ask").hidden = !doc;
  $("desk").classList.toggle("bare", !doc);
  $("more").hidden = !uploads && !unseen();
  $("xray").setAttribute("aria-pressed", xray);
  $("tabs").replaceChildren(...docs.map((d) => {
    const tab = el("button", "", d.name.replace(/\.pdf$/i, "").replaceAll("_", " "));
    tab.setAttribute("aria-current", d.id === current);
    tab.onclick = () => { current = d.id; draw(); };
    return tab;
  }));
  if (!doc) return;
  $("paper").classList.toggle("focus", doc.clauses.some((c) => lit[c.id]));
  $("paper").replaceChildren(...doc.clauses.map((c) => {
    const quotes = lit[c.id];
    const show = (plain, masked) => xray ? withBars(masked) : withMarks(plain, quotes || []);
    const box = el("section", quotes ? "clause lit" : "clause");
    if (c.title) box.append(el("h2", "", ...show(c.title, c.masked_title)));
    box.append(el("p", "", ...show(c.body, c.masked_body)));
    return box;
  }));
}

function showAnswer(question, result) {
  lit = {};
  for (const q of result.quotes) (lit[q.clause] ||= []).push(q.text);
  if (result.quotes.length) { current = result.quotes[0].doc; xray = false; }
  draw();
  document.querySelector(".lit")?.scrollIntoView({ block: "center", behavior: calm ? "auto" : "smooth" });

  const asked = el("p", "q", question);
  const notes = [];
  if (result.status === "answered") notes.push(el("div", "note", asked, el("p", "a", result.answer)));
  else if (result.status === "not_found")
    notes.push(el("div", "note none", asked, el("div", "stamp", "Not in here"), el("p", "", "Your document doesn't mention this. Ask HR in writing before you sign.")));
  else notes.push(el("div", "note none", asked, el("p", "a", "I couldn't back up my answer with the document, so I'm not showing it. Try asking another way.")));
  if (result.law) {
    const link = el("a", "", result.law.title);
    link.href = result.law.url; link.target = "_blank"; link.rel = "noopener noreferrer";
    notes.push(el("div", "note slip", el("p", "", el("b", "", "What the law says")), el("p", "", result.law.note), link,
      el("small", "", `Based on ${result.law.kind === "summary" ? "a summary of the law" : "the wording of the Act"}. Laws change and have exceptions, so this isn't legal advice.`)));
  }
  $("notes").replaceChildren(...notes);
}

async function add(url, options) {
  if (busy) return;
  busy = true;
  say("Reading every clause");
  try {
    setUp(await call(url, { method: "POST", ...options }));
    current = docs.at(-1).id;
    lit = {};
    $("notes").replaceChildren();
    draw();
    $("toast").textContent = "";
    $("question").focus();
  } catch (error) { say(error.message); }
  busy = false;
}
const upload = (file) => file && uploads && add(`/api/documents?name=${encodeURIComponent(file.name)}`, { body: file });

$("ask").onsubmit = async (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (busy || question.length < 3) return;
  busy = true;
  $("ask").classList.add("busy");
  try {
    showAnswer(question, await call("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) }));
    $("question").select();
  } catch (error) { say(error.message); }
  $("ask").classList.remove("busy");
  busy = false;
};

$("shred").onclick = async () => {
  if (busy) return;
  busy = true;
  try {
    await call("/api/desk", { method: "DELETE" });
    const box = $("paper").getBoundingClientRect();
    docs = []; lit = {}; xray = false;
    $("question").value = "";
    $("notes").replaceChildren();
    draw();
    if (!calm) for (let i = 0; i < 24; i++) {
      const strip = el("div", "strip");
      strip.style.cssText = `left:${box.left + i * box.width / 24}px;top:${box.top}px;width:${box.width / 24 - 1}px;height:${box.height}px;--d:${Math.random() * .3}s;--r:${Math.random() * 16 - 8}deg`;
      strip.onanimationend = () => strip.remove();
      document.body.append(strip);
    }
    say("Gone. Your text and its vectors were wiped.");
  } catch (error) { say(error.message); }
  busy = false;
};

$("xray").onclick = () => { xray = !xray; draw(); };
$("choose").onclick = () => $("file").click();
$("more").onclick = () => uploads ? $("file").click() : add(`/api/samples/${unseen()}`);
$("file").onchange = (event) => { upload(event.target.files[0]); event.target.value = ""; };
document.querySelectorAll("[data-sample]").forEach((b) => { b.onclick = () => add(`/api/samples/${b.dataset.sample}`); });
addEventListener("dragover", (event) => { event.preventDefault(); $("empty").classList.add("over"); });
addEventListener("dragleave", () => $("empty").classList.remove("over"));
addEventListener("drop", (event) => { event.preventDefault(); $("empty").classList.remove("over"); upload(event.dataTransfer.files[0]); });

call("/api/desk").then((data) => { setUp(data); draw(); }).catch((error) => { draw(); say(error.message); });
