// The Highlights page as a small presentation. Outcome figures come from static/outcome.json,
// which evals/outcome.py writes, so a new backtest updates the slides.
const view = document.querySelector('[data-view="highlights"]');
const slides = [...view.querySelectorAll(".slide")];
const counter = view.querySelector("[data-counter]");
const dots = view.querySelector("[data-dots]");
const stage = view.querySelector(".deck");
let index = 0;

const money = (value) => `${value < 0 ? "−" : ""}₹${new Intl.NumberFormat("en-IN").format(Math.abs(value))}`;
const english = { Potato: "Potato", Tomato: "Tomato", Wheat: "Wheat", Onion: "Onion" };

function make(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function show(next) {
  index = Math.max(0, Math.min(slides.length - 1, next));
  slides.forEach((slide, position) => { slide.hidden = position !== index; });
  [...dots.children].forEach((dot, position) => dot.setAttribute("aria-current", String(position === index)));
  counter.textContent = `${index + 1} / ${slides.length}`;
  if (slides[index].querySelector("[data-calls]")) showCalls();
  fit();
}

// Shrink a tall slide until it fits, so presenting never needs scrolling (phones scroll as usual).
function fit() {
  const slide = slides[index];
  slide.style.zoom = "";
  if (view.hidden || window.innerWidth <= 760 || !stage.clientHeight) return;
  const style = getComputedStyle(stage);
  const room = stage.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
  let zoom = Math.min(1, room / slide.offsetHeight);
  // Text wraps differently once zoomed, so check again until it really fits.
  for (let attempt = 0; zoom < 1 && attempt < 4; attempt += 1) {
    slide.style.zoom = zoom;
    const height = slide.getBoundingClientRect().height;
    if (height <= room) break;
    zoom *= room / height;
  }
}
window.addEventListener("resize", fit);
window.addEventListener("hashchange", () => requestAnimationFrame(fit));
document.addEventListener("fullscreenchange", () => requestAnimationFrame(fit));
view.querySelector(".diagram")?.addEventListener("load", fit);

slides.forEach((_, position) => {
  const dot = make("button");
  dot.type = "button";
  dot.setAttribute("aria-label", `Slide ${position + 1}`);
  dot.addEventListener("click", () => show(position));
  dots.append(dot);
});
view.querySelector("[data-prev]").addEventListener("click", () => show(index - 1));
view.querySelector("[data-next]").addEventListener("click", () => show(index + 1));
view.querySelector("[data-full]").addEventListener("click", () => {
  if (document.fullscreenElement) void document.exitFullscreen();
  else void stage.requestFullscreen?.();
});
document.addEventListener("keydown", (event) => {
  if (view.hidden || event.target.closest("input")) return;
  if (["ArrowRight", "PageDown", " "].includes(event.key)) show(index + 1);
  else if (["ArrowLeft", "PageUp"].includes(event.key)) show(index - 1);
  else return;
  event.preventDefault();
});

// One row per crop, in words anyone can read.
function splitBars(target, data, baseline) {
  const rate = String(data.middle);
  const table = make("table", undefined, "score");
  const head = table.createTHead().insertRow();
  const usual = baseline === "lucknow" ? "Lucknow was already best" : "Nearest was already best";
  head.append(...["Crop", "Better mandi found", usual, "Price changed before sale", "Average per trip"].map((text) => make("th", text)));
  const body = table.createTBody();
  for (const [crop, result] of Object.entries(data.results)) {
    const found = result[baseline][rate];
    const trips = found.better + found.same + found.worse;
    const sign = found.average > 0 ? "+" : "";
    const row = body.insertRow();
    // No better mandi in any trip, yet some changed: the usual mandi had not reported, so it could not be compared.
    const unreported = found.better === 0 && found.worse > 0;
    row.append(make("td", `${english[crop]} · ${data.names[crop]}`), make("td", `${found.better} of ${trips} trips`, "gain"),
      make("td", `${found.same}`), make("td", `${found.worse}`, "muted"),
      unreported ? make("td", "Not comparable*", "muted")
        : make("td", `${sign}${money(found.average)}`, found.average ? "gain" : ""));
  }
  target.replaceChildren(table);
}

function render(data) {
  const rate = String(data.middle);
  const range = (crop) => {
    const values = data.rates.map((r) => data.results[crop].nearest[String(r)].average);
    return `${money(Math.min(...values))} – ${money(Math.max(...values))}`;
  };
  view.querySelector("[data-headline]").textContent = money(data.results.Potato.nearest[rate].average);
  view.querySelector("[data-headline-range]").textContent =
    `more per ${data.quintals}-quintal potato trip (${range("Potato")} across transport rates)`;
  view.querySelector("[data-period]").textContent = `${data.from} to ${data.to}`;
  for (const node of view.querySelectorAll("[data-quintals]")) node.textContent = data.quintals;
  splitBars(view.querySelector('[data-split="nearest"]'), data, "nearest");
  splitBars(view.querySelector('[data-split="lucknow"]'), data, "lucknow");

  const trip = data.example;
  const cards = view.querySelector("[data-example]");
  view.querySelector("[data-example-title]").textContent =
    `${trip.origin}, ${trip.date}: ${data.quintals} quintals of potato`;
  cards.replaceChildren(...[["Usual choice", "usual", ""], ["Following the data", "advised", "win"]].map(([title, key, style]) => {
    const card = make("div", undefined, `trip ${style}`);
    card.append(make("span", title), make("h3", `${trip[key]} mandi`),
      make("p", `${money(trip[`${key}_price`])} a quintal · ${trip[`${key}_km`]} km`),
      make("b", money(trip[`${key}_net`])), make("em", "in hand after transport"));
    return card;
  }));
  view.querySelector("[data-example-gain]").textContent = `${money(trip.gain)} more from the same potatoes`;
  fit();
}

fetch("/static/outcome.json", { cache: "no-store" })
  .then((response) => { if (!response.ok) throw new Error(); return response.json(); })
  .then(render)
  .catch(() => { view.querySelector("[data-headline-range]").textContent = "Run python evals/outcome.py to fill in the figures."; });
fetch("/static/eval.json", { cache: "no-store" })
  .then((response) => { if (!response.ok) throw new Error(); return response.json(); })
  .then((data) => {
    const put = (key, value) => { view.querySelector(`[data-eval="${key}"]`).textContent = value; };
    for (const key of ["amounts", "Facts", "Safety", "Language"]) put(key, data[key].join("/"));
    put("latency", `${data.median_first_sound_seconds} s`);
    put("runs", `${data.conversations} conversations on ${data.date}`);
    for (const row of view.querySelectorAll("[data-score]")) {
      const [passed, total] = data[row.dataset.score];
      const met = (100 * passed) / total >= Number(row.dataset.target);
      row.querySelector("b").textContent = `${passed} of ${total}`;
      const status = row.querySelector(".status");
      status.textContent = met ? "Passed" : "Almost";
      status.className = `status ${met ? "ok" : "warn"}`;
    }
    fit();
  })
  .catch(() => {});
// Calls made so far, from the same records as the Calls page.
function showCalls() {
  fetch("/api/admin/overview")
    .then((response) => { if (!response.ok) throw new Error(); return response.json(); })
    .then((data) => {
      const minutes = Math.round(data.calls.reduce((sum, call) => sum + call.seconds, 0) / 60);
      const phone = data.calls.filter((call) => call.channel === "phone").length;
      view.querySelector("[data-calls]").textContent =
        `${data.calls.length} calls so far (${phone} by phone), ${minutes} minutes of talk, mostly our own testing`;
      fit();
    })
    .catch(() => {});
}
show(0);
