// Everything from the server is placed with textContent: village names come from what people said.
import { createTable } from "./table.js?v=1";

const $ = (selector) => document.querySelector(selector);
const login = $("#login");
const panel = $("#panel");
const crops = { Potato: "आलू", Wheat: "गेहूँ", Tomato: "टमाटर", "Paddy (Common)": "धान", Onion: "प्याज़" };
const languages = { awadhi: "अवधी", bhojpuri: "भोजपुरी", hindi: "हिंदी" };
const channels = { app: "Android app", web: "Web", phone: "Phone" };

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { "Content-Type": "application/json" } });
  if (response.status === 401 && !path.endsWith("/login")) {
    showLogin();
    throw new Error("Please log in");
  }
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? "Request failed");
  return response.status === 204 ? null : response.json();
}

function showLogin() {
  panel.hidden = true;
  login.hidden = false;
}

const targets = (selector) => document.querySelectorAll(selector);

function bars(name, pairs, names = {}) {
  const most = Math.max(1, ...pairs.map(([, count]) => count));
  for (const target of targets(`[data-bars="${name}"]`)) {
    target.replaceChildren(...pairs.map(([key, count]) => {
      const row = make("div", undefined, "bar");
      const bar = make("i");
      bar.style.width = `${(100 * count) / most}%`;
      row.append(make("span", names[key] ?? key), bar, make("span", count));
      return row;
    }));
    if (!pairs.length) target.append(make("p", "Nothing yet", "empty"));
  }
}

function list(name, pairs) {
  for (const target of targets(`[data-list="${name}"]`)) {
    target.replaceChildren(...pairs.map(([label, value]) => {
      const item = make("li");
      item.append(make("span", label), make("strong", value));
      return item;
    }));
    if (!pairs.length) target.append(make("li", "Nothing yet", "empty"));
  }
}

function chart(name, days) {
  const most = Math.max(1, ...days.map((day) => day[name]));
  for (const target of targets(`[data-chart="${name}"]`)) {
    target.replaceChildren(...days.map((day) => {
      const column = make("div");
      const bar = make("i");
      bar.style.height = `${(95 * day[name]) / most}px`;
      column.append(make("span", day[name]), bar, make("span", day.day));
      return column;
    }));
  }
}

function cardsInto(target, cards) {
  target.replaceChildren(...cards.map(([title, value, detail]) => {
    const card = make("div", undefined, "card");
    card.append(make("span", title), make("b", value), make("em", detail));
    return card;
  }));
}

const ago = (seconds) => {
  const minutes = Math.round((Date.now() / 1000 - seconds) / 60);
  if (minutes < 60) return `${minutes} min ago`;
  return minutes < 1440 ? `${Math.round(minutes / 60)} hr ago` : `${Math.round(minutes / 1440)} days ago`;
};

const badge = (value, kind) => make("span", value, `badge ${kind}`);
const duration = (seconds) => `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
const cropNames = (list) => list.map((crop) => crops[crop] ?? crop).join(", ") || "—";
const typeColumn = {
  label: "Type", value: (item) => channels[item.channel] ?? item.channel, key: (item) => item.channel,
  cell: (item) => badge(channels[item.channel] ?? item.channel, item.channel),
};
const typeFilter = { label: "All types", options: Object.entries(channels), test: (item, value) => item.channel === value };

// What happened, in plain words: one main result, then anything worth a second look.
function outcome(call) {
  if (call.failed) return ["Call dropped", "bad"];
  if (!call.ended && Date.now() / 1000 - call.updated < 120) return ["On call now", "app"];
  if (call.ended_because === "reached the time limit") return ["Time limit reached", "warn"];
  return call.crops.length ? ["Answered", "app"] : ["No crop asked", "plain"];
}

function flags(call) {
  return [
    call.distress && ["Distress", "bad"], call.warnings && ["Wrong figure caught", "bad"],
    call.price_failures && ["Prices unavailable", "warn"],
    call.not_found.length && [`Place not found: ${call.not_found.join(", ")}`, "warn"],
    call.voice_after > 4 && [`Slow start ${Math.round(call.voice_after)}s`, "warn"],
  ].filter(Boolean);
}

function stacked(top, bottom) {
  const box = make("span", undefined, "stacked");
  box.append(make("strong", top), make("small", bottom));
  return box;
}

const clock = (c) => new Date(c.started * 1000).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
const date = (c) => new Date(c.started * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const kind = (c) => channels[c.channel] ?? c.channel;
const playable = (c) => Boolean(c.recorded) && Date.now() / 1000 - c.started <= 7 * 86400;
const rating = (c) => ({ up: " 👍", down: " 👎" }[c.feedback] ?? "");

const callsTable = createTable($("#calls-table"), {
  noun: "calls", empty: "No calls yet",
  filters: [typeFilter, {
    label: "All calls",
    options: [["recorded", "With transcript"], ["problem", "With problems"], ["talked", "Asked about a crop"], ["rated", "Rated"]],
    test: (call, value) => ({
      recorded: () => playable(call), rated: () => Boolean(call.feedback), talked: () => call.crops.length > 0,
      problem: () => call.failed || flags(call).length > 0,
    })[value](),
  }],
  columns: [
    { label: "When", key: (c) => c.started, value: (c) => `${date(c)} ${clock(c)}`, cell: (c) => stacked(clock(c), date(c)) },
    { label: "Farmer", key: (c) => c.label, value: (c) => `${c.label} ${kind(c)}`,
      cell: (c) => stacked(c.label, `${kind(c)} · ${duration(c.seconds)}`) },
    { label: "Asked about", key: (c) => c.crops.length, value: (c) => `${cropNames(c.crops)} ${c.village ?? ""}`,
      cell: (c) => (c.crops.length || c.village
        ? stacked(c.crops.length ? cropNames(c.crops) : "—", c.village ? `📍 ${c.village}` : "place not told")
        : make("span", "—", "faint")) },
    { label: "Result", key: (c) => flags(c).length + (c.failed ? 10 : 0),
      value: (c) => [outcome(c), ...flags(c)].map(([text]) => text).join(" ") + rating(c),
      cell: (c) => {
        const box = make("span", undefined, "notes");
        box.append(...[outcome(c), ...flags(c)].map(([text, style]) => badge(text, style)), rating(c));
        return box;
      } },
    { label: "Transcript", key: (c) => Number(playable(c)), value: (c) => (playable(c) ? "transcript" : ""),
      cell: (c) => {
        if (!playable(c)) return make("span", "No words saved", "faint");
        const button = make("button", "Read", "listen");
        button.type = "button";
        button.addEventListener("click", () => void openRecording(c));
        return button;
      } },
  ],
});

async function openRecording(call) {
  const dialog = $("#recording");
  const lines = dialog.querySelector("ol");
  const status = dialog.querySelector("p");
  lines.replaceChildren();
  dialog.querySelector("h2").textContent = `${call.label} · ${duration(call.seconds)}`;
  status.textContent = "Loading…";
  dialog.showModal();
  try {
    const found = await api(`/api/admin/calls/${call.id}`);
    lines.replaceChildren(...found.lines.map((line) => {
      const item = make("li", undefined, line.who);
      item.append(make("b", `${line.who === "kaka" ? "काका" : "Farmer"} · ${duration(line.at)}`), make("span", line.text));
      return item;
    }));
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  }
}

$("#recording button").addEventListener("click", () => $("#recording").close());

function userActions(user) {
  const block = make("button", user.blocked ? "Unblock" : "Block");
  block.addEventListener("click", async () => {
    await api(`/api/admin/users/${user.id}/block`, { method: "POST", body: JSON.stringify({ blocked: !user.blocked }) });
    await load();
  });
  const remove = make("button", "Delete", "danger");
  remove.addEventListener("click", async () => {
    if (!window.confirm(`Delete ${user.name || user.label} and all their call records?`)) return;
    await api(`/api/admin/users/${user.id}`, { method: "DELETE" });
    await load();
  });
  const box = make("span", undefined, "notes");
  box.append(block, remove);
  return box;
}

const usersTable = createTable($("#users-table"), {
  noun: "users", empty: "No users yet", sort: 6,
  filters: [typeFilter, {
    label: "Everyone", options: [["named", "Name known"], ["blocked", "Blocked"]],
    test: (user, value) => (value === "named" ? Boolean(user.name) : Boolean(user.blocked)),
  }],
  columns: [
    { label: "User", value: (u) => (u.name ? `${u.name} (${u.label})` : u.label), key: (u) => u.name ?? u.label },
    typeColumn,
    { label: "Place", value: (u) => u.village ?? "—", key: (u) => u.village ?? "" },
    { label: "Usual crop", value: (u) => crops[u.crop] ?? "—", key: (u) => u.crop ?? "" },
    { label: "Calls", value: (u) => u.calls, key: (u) => u.calls },
    { label: "Minutes", value: (u) => Math.round(u.seconds / 60), key: (u) => u.seconds },
    { label: "Last seen", value: (u) => ago(u.last_seen), key: (u) => u.last_seen },
    { label: "Actions", cell: userActions },
  ],
});

async function load() {
  const data = await api("/api/admin/overview");
  login.hidden = true;
  panel.hidden = false;
  $("#warning").hidden = !data.temporary;
  const today = data.today;
  cardsInto($("#cards"), [
    ["On call now", data.on_call_now, "in the last 2 minutes"],
    ["Calls today", today.calls, `${today.yesterday} yesterday`],
    ["Users today", today.users, `${today.new_users} new`],
    ["Talk minutes", today.minutes, today.calls ? `${(today.minutes / today.calls).toFixed(1)} min average` : "today"],
    ["Extra money pointed out (7 days)", `₹${data.benefit.pointed_out.toLocaleString("en-IN")}`,
      data.benefit.compared ? "best mandi vs nearest, before transport unless given" : "needs a farmer's place and quantity"],
    ["Shown a better mandi", `${data.benefit.better} of ${data.benefit.compared}`,
      data.benefit.better ? `₹${data.benefit.average.toLocaleString("en-IN")} extra on average` : "calls with place and quantity"],
    ["Helpful (7 days)", data.helpful.percent === null ? "—" : `${data.helpful.percent}%`, `${data.helpful.ratings} ratings`],
  ]);
  const weekCost = data.days.reduce((sum, day) => sum + day.cost, 0);
  const weekMinutes = data.days.reduce((sum, day) => sum + day.minutes, 0);
  cardsInto($("#cost-cards"), [["Today", `₹${today.cost}`, "estimate"], ["Last 7 days", `₹${weekCost}`, `${weekMinutes} minutes`],
    ["This month", `₹${today.month_cost}`, "estimate"]]);
  for (const name of ["calls", "cost", "minutes"]) chart(name, data.days);
  bars("crops", data.crops, crops);
  bars("villages", data.villages);
  bars("languages", data.languages, languages);
  bars("channels", data.channels, channels);
  list("attention", [["Wrong-amount warnings", data.attention.wrong_amounts], ["Calls that failed", data.attention.failed],
    ["Distress responses", data.attention.distress], ["Price service failures", data.attention.price_failures]]);
  list("ratings", [["👍 Helpful", data.ratings.up], ["👎 Not helpful", data.ratings.down]]);
  list("not_found", data.not_found.map(([place, count]) => [place, `${count}×`]));
  usersTable.update(data.users);
  callsTable.update(data.calls);
  const form = $("#limits");
  for (const [key, value] of Object.entries(data.limits)) {
    const input = form.elements[key];
    if (input.type === "checkbox") input.checked = value;
    else input.value = value;
  }
}

$("#show-password").addEventListener("click", (event) => {
  const input = $("#password");
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  event.target.textContent = show ? "Hide" : "Show";
  event.target.setAttribute("aria-pressed", String(show));
  input.focus();
});

login.addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#login-error").textContent = "";
  try {
    await api("/api/admin/login", { method: "POST", body: JSON.stringify({ password: $("#password").value }) });
    $("#password").value = "";
    await load();
  } catch (error) {
    $("#login-error").textContent = error.message;
  }
});

$("#limits").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const changes = Object.fromEntries([...form.elements].filter((input) => input.name)
    .map((input) => [input.name, input.type === "checkbox" ? input.checked : Number(input.value)]));
  await api("/api/admin/limits", { method: "POST", body: JSON.stringify(changes) });
  $("#saved").textContent = "Saved";
  setTimeout(() => { $("#saved").textContent = ""; }, 2000);
});

// The sidebar switches pages using the address, so Back and reload keep the same page.
function showView() {
  const links = [...targets("#nav a")];
  const current = links.find((link) => link.hash === window.location.hash) ?? links[0];
  for (const link of links) {
    if (link === current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  for (const view of targets("[data-view]")) view.hidden = `#${view.dataset.view}` !== current.hash;
  $("#title").textContent = current.textContent;
  current.scrollIntoView({ block: "nearest", inline: "nearest" });
}
window.addEventListener("hashchange", showView);
showView();

$("#refresh").addEventListener("click", () => void load());
$("#logout").addEventListener("click", async () => {
  await api("/api/admin/logout", { method: "POST" });
  showLogin();
});

load().catch(showLogin);
