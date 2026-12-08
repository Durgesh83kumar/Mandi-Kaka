// Past conversations and the mandi rates screen.
const storeKey = "kaka-history";
const maximumSaved = 40;
const panel = document.querySelector("[data-panel]");
const panelTitle = panel.querySelector("[data-panel-title]");
const panelBody = panel.querySelector("[data-panel-body]");
const chat = document.querySelector("[data-conversation]");
const voiceArea = document.querySelector("[data-voice]");
const day = new Intl.DateTimeFormat("hi-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" });
const moment = new Intl.DateTimeFormat("hi-IN", { dateStyle: "medium", timeStyle: "short" });
const rupees = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 0 });
let current;
let selectedCrop = "Potato";
let view = 0;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(className, text, action) {
  const node = element("button", className, text);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

// History is kept in this browser only.
function readHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(storeKey));
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

function writeHistory(items) {
  try {
    localStorage.setItem(storeKey, JSON.stringify(items.slice(0, maximumSaved)));
  } catch {
    // Storage is full or blocked; the live conversation is unaffected.
  }
}

function saveConversation() {
  const messages = [...chat.querySelectorAll(".message")].map((bubble) => ({
    farmer: bubble.classList.contains("message--farmer"),
    text: bubble.querySelector("p").textContent,
  }));
  // Kaka's greeting alone is not worth keeping.
  if (!current || !messages.some((message) => message.farmer)) return;
  writeHistory([{ ...current, messages }, ...readHistory().filter((item) => item.id !== current.id)]);
}

new MutationObserver(saveConversation).observe(chat, { childList: true, subtree: true, characterData: true });
new MutationObserver(() => {
  if (voiceArea.dataset.state === "connecting") current = { id: Date.now(), started: Date.now() };
}).observe(voiceArea, { attributes: true, attributeFilter: ["data-state"] });

function showHistory() {
  view += 1;
  panelTitle.textContent = "पुरानी बातें";
  const items = readHistory();
  if (!items.length) {
    panelBody.replaceChildren(element("p", "panel__empty", "अभी कोई पुरानी बातचीत नहीं है।"));
    return;
  }
  const list = element("div", "history");
  for (const item of items) {
    const entry = button("history__item", undefined, () => showConversation(item));
    entry.append(element("strong", "", item.messages.find((message) => message.farmer).text),
      element("small", "", moment.format(item.started)));
    list.append(entry);
  }
  const clear = button("panel__link", "सारी बातें मिटाएँ", () => {
    if (!window.confirm("सारी पुरानी बातें मिटा दें?")) return;
    writeHistory([]);
    showHistory();
  });
  panelBody.replaceChildren(list, clear);
}

function showConversation(item) {
  panelTitle.textContent = moment.format(item.started);
  const log = element("div", "history__log");
  for (const message of item.messages) {
    const bubble = element("div", message.farmer ? "message message--farmer" : "message message--kaka");
    bubble.append(element("p", "", message.text));
    log.append(bubble);
  }
  panelBody.replaceChildren(button("panel__link", "← सभी बातें", showHistory), log);
  panelBody.scrollTop = 0;
}

async function showRates(crop = selectedCrop) {
  selectedCrop = crop;
  const request = ++view;
  panelTitle.textContent = "मंडी भाव";
  panelBody.replaceChildren(element("p", "panel__empty", "भाव ला रहे हैं…"));
  let data;
  try {
    const response = await fetch(`/api/rates?crop=${encodeURIComponent(crop)}`, { signal: AbortSignal.timeout(30000) });
    if (!response.ok) throw new Error();
    data = await response.json();
  } catch {
    if (request === view) {
      panelBody.replaceChildren(element("p", "panel__empty", "भाव नहीं मिल पाए।"),
        button("panel__link", "फिर कोशिश करें", () => showRates(crop)));
    }
    return;
  }
  if (request !== view) return;  // Another screen was opened while loading.

  const tabs = element("div", "crops");
  for (const [key, name] of Object.entries(data.crops)) {
    const tab = button("crops__tab", name, () => showRates(key));
    tab.setAttribute("aria-pressed", key === crop);
    tabs.append(tab);
  }
  const list = element("dl", "rates");
  for (const row of data.rows) {
    const entry = element("div", row.old ? "rates__row rates__row--old" : "rates__row");
    const name = element("dt", "", row.mandi);
    name.append(element("small", "", day.format(new Date(`${row.date}T00:00:00+05:30`)) + (row.old ? " · पुराना भाव" : "")));
    const value = element("dd", "", `₹${rupees.format(row.price)}`);
    if (Math.round(row.change)) {
      value.append(element("small", row.change > 0 ? "up" : "down",
        `${row.change > 0 ? "▲" : "▼"} ₹${rupees.format(Math.abs(row.change))}`));
    }
    entry.append(name, value);
    list.append(entry);
  }
  const note = data.unchecked_days ? "कुछ दिनों के भाव अभी जाँचे नहीं जा सके।"
    : "₹ प्रति क्विंटल · ▲▼ पिछले 7 दिन का फ़र्क · स्रोत Agmarknet";
  panelBody.replaceChildren(tabs,
    data.rows.length ? list : element("p", "panel__empty", "पिछले 15 दिन में कोई भाव दर्ज नहीं है।"),
    element("p", "panel__note", note));
}

document.querySelector("[data-open-history]").addEventListener("click", () => {
  showHistory();
  panel.showModal();
});
document.querySelector("[data-open-rates]").addEventListener("click", () => {
  panel.showModal();
  void showRates();
});
panel.querySelector("[data-panel-close]").addEventListener("click", () => panel.close());

// A tap skips the opening screen.
const splash = document.querySelector("[data-splash]");
splash?.addEventListener("click", () => splash.classList.add("splash--skip"), { once: true });
