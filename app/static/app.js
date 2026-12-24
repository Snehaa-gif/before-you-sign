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
  $("choose").hidden = true;
  $("warning").textContent = "Names, companies and amounts are hidden before anything goes to Google's Gemini. Don't type private details in your questions.";
  $("made-up").textContent = "Both people are made up. Uploads are off in this demo, to protect real documents.";
}

function draw() {
  const doc = docs.find((d) => d.id === current) || docs.at(-1);
  current = doc ? doc.id : null;
  $("empty").hidden = !!doc;
  $("desk").hidden = $("tools").hidden = !doc;
  $("more").hidden = !uploads && !unseen();
  $("xray").setAttribute("aria-pressed", xray);
  $("plain").setAttribute("aria-pressed", !xray);
  $("view-note").textContent = xray ? "Black labels replace private details."
    : Object.keys(lit).length ? "Highlights show where the answer came from." : "";
  $("tabs").replaceChildren(...docs.map((d) => {
    const tab = el("button", "", d.name.replace(/\.pdf$/i, "").replaceAll("_", " "));
    tab.setAttribute("aria-current", d.id === current);
    tab.onclick = () => { current = d.id; draw(); };
    return tab;
  }));
  if (!doc) return;
  $("paper").replaceChildren(...doc.clauses.map((c) => {
    const quotes = lit[c.id];
    const show = (plain, masked) => xray ? withBars(masked) : withMarks(plain, quotes || []);
    const box = el("section", quotes ? "clause lit" : "clause");
    box.dataset.clause = c.id;
    if (c.title) box.append(el("h2", "", ...show(c.title, c.masked_title)));
    box.append(el("p", "", ...show(c.body, c.masked_body)));
    return box;
  }));
}

const IDEAS = ["Can I leave before a year?", "What is my notice period?", "Can I join a competitor later?", "Do I own my side projects?"];
function drawIdeas(asked = "") {
  $("ideas").replaceChildren(el("h3", "", "Good things to ask"), ...IDEAS.filter((q) => q !== asked).map((q) => {
    const idea = el("button", "", q);
    idea.onclick = () => { if (busy) return; $("question").value = q; $("ask").requestSubmit(); };
    return idea;
  }));
}

function goTo(quote) {
  if (current !== quote.doc) { current = quote.doc; draw(); }
  const box = [...$("paper").children].find((b) => b.dataset.clause === String(quote.clause));
  if (box) $("paper").scrollTo({ top: box.offsetTop - 24, behavior: calm ? "auto" : "smooth" });
}

// Answers can take a while, so say what is happening instead of just waiting
let ticking;
function showWaiting() {
  const count = docs.length === 1 ? docs[0].clauses.filter((c) => /^\d/.test(c.title || "")).length : 0;
  const detail = el("p", "", "This can take up to a minute. You can keep reading the letter.");
  const clock = el("span", "clock", "0s");
  clock.setAttribute("aria-hidden", "true");  // or a screen reader would read out every second
  const head = el("div", "working", el("span", "spin"), el("p", "a", count ? `Checking all ${count} clauses` : "Checking every clause"), clock);
  $("notes").replaceChildren(el("div", "note", head, el("div", "track"), detail));
  $("paper").classList.add("reading");
  document.querySelector("#ask button").textContent = "Asking…";
  const start = Date.now();
  ticking = setInterval(() => {
    const seconds = Math.floor((Date.now() - start) / 1000);
    clock.textContent = `${seconds}s`;
    if (seconds === 20) detail.textContent = "Still working. The AI is slower than usual right now.";
  }, 1000);
}

function stopWaiting() {
  clearInterval(ticking);
  $("paper").classList.remove("reading");
  document.querySelector("#ask button").textContent = "Ask";
}

// The AI puts its direct answer in the first sentence, so that one goes big
function split(answer) {
  const found = /^(.+?(?<!\b(?:Pvt|Ltd|Rs|No|Mr|Ms|Dr))[.!?])\s+(?=[A-Z])(.+)$/s.exec(answer);
  return found ? [found[1], found[2]] : [answer, ""];
}

function showAnswer(question, result) {
  lit = {};
  for (const q of result.quotes) (lit[q.clause] ||= []).push(q.text);
  if (result.quotes.length) { current = result.quotes[0].doc; xray = false; }
  draw();

  const note = el("div", "note", el("p", "q", question));
  if (result.status === "answered") {
    const [first, rest] = split(result.answer);
    note.append(el("p", "a", first));
    if (rest) note.append(el("p", "more", rest));
    const seen = new Set();
    const cites = result.quotes.filter((q) => !seen.has(q.clause) && seen.add(q.clause)).map((q) => {
      const clause = docs.find((d) => d.id === q.doc)?.clauses.find((c) => c.id === q.clause);
      const cite = el("button", "", clause?.title || "See it in the letter");
      cite.onclick = () => goTo(q);
      return cite;
    });
    note.append(el("div", "cites", ...cites));
  } else if (result.status === "not_found")
    note.append(el("p", "a", "Your document doesn't mention this."), el("p", "more", "Ask HR in writing before you sign."));
  else note.append(el("p", "a", "I couldn't back this up."), el("p", "more", "My answer didn't match the document, so I'm not showing it. Try asking another way."));
  if (result.law) {
    const link = el("a", "", result.law.title);
    link.href = result.law.url; link.target = "_blank"; link.rel = "noopener noreferrer";
    note.append(el("div", "law", el("h3", "", "What the law says"), el("p", "", result.law.note), link,
      el("small", "", `Based on ${result.law.kind === "summary" ? "a summary of the law" : "the wording of the Act"}. Laws change and have exceptions.`)));
  }
  $("notes").replaceChildren(note);
  drawIdeas(question);
  if (result.quotes.length) goTo(result.quotes[0]);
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
    $("question").value = "";
    drawIdeas();
    draw();
    $("paper").scrollTop = 0;
    $("toast").textContent = "";
    if (matchMedia("(min-width: 861px)").matches) $("question").focus();  // on a phone this would open the keyboard
  } catch (error) { say(error.message); }
  busy = false;
}
const upload = (file) => file && uploads && add(`/api/documents?name=${encodeURIComponent(file.name)}`, { body: file });

$("ask").onsubmit = async (event) => {
  event.preventDefault();
  const question = $("question").value.trim();
  if (busy || question.length < 3) return;
  busy = true;
  document.querySelector("#ask button").disabled = true;
  showWaiting();
  try {
    showAnswer(question, await call("/api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question }) }));
  } catch (error) { $("notes").replaceChildren(); say(error.message); }
  stopWaiting();
  document.querySelector("#ask button").disabled = false;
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

$("xray").onclick = () => { xray = true; draw(); };
$("plain").onclick = () => { xray = false; draw(); };
$("choose").onclick = () => $("file").click();
$("more").onclick = () => uploads ? $("file").click() : add(`/api/samples/${unseen()}`);
$("file").onchange = (event) => { upload(event.target.files[0]); event.target.value = ""; };
document.querySelectorAll("[data-sample]").forEach((b) => { b.onclick = () => add(`/api/samples/${b.dataset.sample}`); });
addEventListener("dragover", (event) => { event.preventDefault(); $("empty").classList.add("over"); });
addEventListener("dragleave", () => $("empty").classList.remove("over"));
addEventListener("drop", (event) => { event.preventDefault(); $("empty").classList.remove("over"); upload(event.dataTransfer.files[0]); });

drawIdeas();
call("/api/desk").then((data) => { setUp(data); draw(); }).catch((error) => { draw(); say(error.message); });
