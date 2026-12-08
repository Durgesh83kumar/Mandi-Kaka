const voice = document.querySelector("[data-voice]");
const mic = voice.querySelector("[data-mic]");
const status = voice.querySelector("[data-voice-status]");
const welcome = document.querySelector("[data-welcome]");
const waveform = voice.querySelector("[data-waveform]");
const conversation = document.querySelector("[data-conversation]");
const avatarSource = document.querySelector(".avatar--brand").src;
const feed = document.querySelector("[data-feed]");
const insight = document.querySelector("[data-insight]");
const bars = [...waveform.children];
const shownRows = 3;
const cropImages = { "आलू": "potato", "गेहूँ": "wheat", "टमाटर": "tomato", "साधारण धान": "paddy", "प्याज़": "onion" };
const number = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const reportDate = new Intl.DateTimeFormat("hi-IN", {
  dateStyle: "medium",
  timeZone: "Asia/Kolkata",
});

const micAvailable = Boolean(navigator.mediaDevices?.getUserMedia && window.AudioWorkletNode &&
  window.AudioContext && window.WebSocket);
const listeningStatus = "सुन रहे हैं… बोलिए";
const interruptButton = voice.querySelector("[data-interrupt]");
const echoTailSeconds = 0.35;
let activeCall;

// A random id kept on this device, so usage can be counted without any login.
function deviceId() {
  try {
    let id = localStorage.getItem("kaka-device");
    if (!id) {
      id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join("");
      localStorage.setItem("kaka-device", id);
    }
    return id;
  } catch {
    return "";
  }
}

function askFeedback(callId) {
  const box = document.createElement("div");
  box.className = "feedback";
  box.append("काका की बात काम आई?");
  for (const [value, label] of [["up", "👍"], ["down", "👎"]]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = label;
    button.addEventListener("click", () => {
      box.textContent = "धन्यवाद!";
      void fetch("/api/feedback", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ call: callId, device: deviceId(), value }),
      }).catch(() => {});
    });
    box.append(button);
  }
  conversation.append(box);
  scrollToLatest();
}
let droppedSession;  // Reused so Kaka still knows the crop and village.

function addMessage(text, farmer) {
  if (!text) return;
  const bubble = document.createElement("div");
  bubble.className = farmer ? "message message--farmer" : "message message--kaka";
  if (!farmer) {
    const avatar = document.createElement("img");
    avatar.className = "avatar avatar--message";
    avatar.alt = "काका";
    avatar.width = 28;
    avatar.height = 28;
    avatar.src = avatarSource;
    bubble.append(avatar);
  }
  const line = document.createElement("p");
  line.textContent = text;
  bubble.append(line);
  if (!farmer && conversation.lastElementChild === insight) conversation.insertBefore(bubble, insight);
  else conversation.append(bubble);
  return line;
}

function scrollToLatest() {
  feed.scrollTo({ top: feed.scrollHeight, behavior: "smooth" });
}

function setState(state) {
  voice.dataset.state = state;
}

// Move the bars with whoever is talking.
function animateVoice(call) {
  if (activeCall !== call) return;
  let level = call.micLevel || 0;
  if (call.playing.size && call.analyser) {
    call.analyser.getByteTimeDomainData(call.wave);
    level = Math.sqrt(call.wave.reduce((sum, value) => sum + (value - 128) ** 2, 0) / call.wave.length) / 128;
  }
  call.level = (call.level || 0) * 0.7 + Math.min(1, level * 6) * 0.3;
  voice.style.setProperty("--level", call.level.toFixed(3));
  const time = performance.now() / 140;
  bars.forEach((bar, index) => {
    const shape = 0.55 + 0.45 * Math.sin(time + index * 0.9);
    bar.style.transform = `scaleY(${(0.16 + call.level * shape).toFixed(3)})`;
  });
  requestAnimationFrame(() => animateVoice(call));
}

function make(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

const money = (value) => `₹${number.format(Math.round(value))}`;
const shortDate = (date) => new Intl.DateTimeFormat("hi-IN", { day: "numeric", month: "short", timeZone: "Asia/Kolkata" })
  .format(new Date(`${date}T00:00:00+05:30`));

// The big price runs up to its value, so the eye catches it.
function countUp(node, value) {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const began = performance.now();
  const step = (now) => {
    const done = Math.min(1, Math.max(0, now - began - 250) / 700);
    node.textContent = money(value * (1 - (1 - done) ** 3));
    if (done < 1) requestAnimationFrame(step);
  };
  node.textContent = money(0);
  requestAnimationFrame(step);
}

function rowDetails(row) {
  const details = [];
  if (row.distance_km >= 1) details.push(`लगभग ${number.format(row.distance_km)} किमी`);
  details.push(shortDate(row.date));
  if (row.old_report) details.push("पुराना भाव");
  return details.join(" · ");
}

function totalText(row, quantity) {
  if (row.net !== undefined) return `किराया काटकर ${money(row.net)}`;
  if (row.sale_value !== undefined) return `${number.format(quantity)} क्विंटल = ${money(row.sale_value)}`;
  return "";
}

// Every mandi side by side: name on the left, price on the right.
function comparisonTable(rows, highest, quantity) {
  const table = make("table", "mandi-table");
  const head = table.createTHead().insertRow();
  head.append(make("th", "", "मंडी"), make("th", "", "भाव / क्विंटल"));
  const body = table.createTBody();
  for (const row of [...rows].sort((a, b) => Boolean(a.old_report) - Boolean(b.old_report) || b.price - a.price)) {
    const line = body.insertRow();
    line.className = [row.old_report && "old", row === highest && "best"].filter(Boolean).join(" ");
    const name = make("th", "", row.mandi);
    name.scope = "row";
    if (row === highest) name.append(make("em", "", "सबसे ऊँचा"));
    name.append(make("small", "", rowDetails(row)));
    const value = make("td", "", money(row.price));
    const total = totalText(row, quantity);
    if (total) value.append(make("small", "", total));
    line.append(name, value);
    line.style.setProperty("--order", Math.min(body.rows.length, 5));
    line.hidden = body.rows.length > shownRows;
  }
  return table;
}

function showComparison(result) {
  insight.hidden = !result?.rows?.length;
  if (insight.hidden) {
    insight.remove();
    return;
  }

  // Rows arrive nearest first (or Lucknow first). Old reports never take the top spot.
  const rows = [...result.rows].sort((a, b) => Boolean(a.old_report) - Boolean(b.old_report));
  const [main, ...others] = rows;
  const highest = rows.find((row) => row.mandi === result.highest_price_mandi);

  const card = make("section", "crop-card");
  card.setAttribute("aria-label", `${result.crop} के भाव`);

  const banner = make("div", "crop-card__banner");
  const picture = cropImages[result.crop];
  if (picture) {
    const image = make("img");
    image.src = `/static/crops/${picture}.webp`;
    image.alt = "";
    image.addEventListener("load", () => scrollToLatest(), { once: true });
    banner.append(image);
  }
  banner.append(make("h2", "", result.crop));

  const hero = make("div", "crop-card__hero");
  const place = make("p", "crop-card__mandi", `${main.mandi} मंडी`);
  place.append(make("small", "", rowDetails(main)));
  const price = make("p", "crop-card__price");
  const amount = make("span", "", money(main.price));
  countUp(amount, main.price);
  price.append(amount);
  price.append(make("small", "", " / क्विंटल"));
  hero.append(place, price);
  if (main.trend) hero.append(make("span", "trend", `इस हफ्ते ${main.trend}`));
  const total = totalText(main, result.quantity_quintals);
  if (total) hero.append(make("p", "crop-card__total", total));
  const table = comparisonTable(rows, highest, result.quantity_quintals);
  card.append(banner, hero, table);
  const hidden = [...table.tBodies[0].rows].filter((line) => line.hidden);
  if (hidden.length) {
    const more = make("button", "more-button", `${hidden.length} और मंडी देखें`);
    more.type = "button";
    more.addEventListener("click", () => {
      for (const line of hidden) line.hidden = false;
      more.remove();
    });
    card.append(more);
  }

  insight.replaceChildren(card, make("p", "crop-card__source", "थोक भाव · स्रोत Agmarknet"));
  if (result.price_warning) card.after(make("p", "mismatch", `⚠ ${result.price_warning}`));
  // One card per conversation, moved to wherever the talk has reached.
  conversation.append(insight);
  if (activeCall) activeCall.line = undefined;
  scrollToLatest();
}

function stopTracks(stream) {
  for (const track of stream.getTracks()) track.stop();
}

function speechPacket(frame) {
  const packet = new DataView(new ArrayBuffer(frame.length * 2));
  for (let index = 0; index < frame.length; index += 1) {
    const value = Math.max(-1, Math.min(1, frame[index]));
    packet.setInt16(index * 2, value < 0 ? value * 32768 : value * 32767, true);
  }
  return packet.buffer;
}

// Tells the server why a call did not work on this device.
function reportProblem(problem, call) {
  void fetch("/api/problem", {
    method: "POST", headers: { "Content-Type": "application/json" }, keepalive: true,
    body: JSON.stringify({ problem, call: call?.callId ?? "", seconds: call ? (Date.now() - call.began) / 1000 : 0 }),
  }).catch(() => {});
}

function stopWaiting(call) {
  for (const timer of call.waiting ?? []) clearTimeout(timer);
  call.waiting = undefined;
}

function playChunk(call, data) {
  stopWaiting(call);
  const samples = new Int16Array(data);
  if (!samples.length) return;
  const context = call.context;
  const buffer = context.createBuffer(1, samples.length, 24000);
  const channel = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.connect(call.analyser);
  call.playing.add(source);
  source.onended = () => {
    source.disconnect();
    call.playing.delete(source);
    if (activeCall === call && !call.playing.size) {
      setState("listening");
      status.textContent = listeningStatus;
    }
  };
  const start = Math.max(context.currentTime + 0.02, call.nextStart);
  source.start(start);
  call.nextStart = start + buffer.duration;
  setState("speaking");
  status.textContent = "काका बोल रहे हैं…";
}

function appendText(call, speaker, text) {
  if (activeCall !== call) return;
  if (call.speaker !== speaker || !call.line) {
    call.line = addMessage(text.trimStart(), speaker === "farmer");
    call.speaker = speaker;
  } else {
    call.line.textContent += text;
  }
  scrollToLatest();
}

// The farmer talked over Kaka: drop the audio and words that have not played yet.
function interrupt(call) {
  for (const source of call.playing) source.stop();
  call.nextStart = 0;
  for (const timer of call.timers) clearTimeout(timer);
  call.timers.clear();
  for (const words of call.pending.values()) appendText(call, "kaka", words);
  call.pending.clear();
  call.line = undefined;
}

function receive(call, data) {
  if (activeCall !== call) return;
  if (data instanceof ArrayBuffer) {
    call.generating = true;
    call.heard = true;
    if (!call.muted) playChunk(call, data);
    return;
  }
  const message = JSON.parse(data);
  if (message.type === "turn_complete" || message.type === "interrupted") {
    call.generating = false;
    call.muted = false;
  }
  if (message.type === "text" && message.speaker !== "farmer" && call.muted) return;
  if (message.type === "text" && message.speaker === "farmer") {
    appendText(call, "farmer", message.text);
  } else if (message.type === "text") {
    // Show Kaka's words when their audio plays, not when they arrive.
    const timer = setTimeout(() => {
      call.timers.delete(timer);
      call.pending.delete(timer);
      appendText(call, "kaka", message.text);
    }, Math.max(0, call.nextStart - call.context.currentTime - 0.3) * 1000);
    call.timers.add(timer);
    call.pending.set(timer, message.text);
  } else if (message.type === "turn_complete") {
    const timer = setTimeout(() => {
      call.timers.delete(timer);
      if (call.speaker === "kaka") call.line = undefined;
    }, Math.max(0, call.nextStart - call.context.currentTime) * 1000);
    call.timers.add(timer);
  } else if (message.type === "interrupted") {
    interrupt(call);
  } else if (message.type === "mismatch") {
    const timer = setTimeout(() => {
      call.timers.delete(timer);
      const note = document.createElement("p");
      note.className = "mismatch";
      note.textContent = "⚠ काका की बोली रकम आँकड़ों से मेल नहीं खाई। कार्ड पर लिखा भाव ही मानें।";
      conversation.append(note);
      call.line = undefined;
      scrollToLatest();
    }, Math.max(0, call.nextStart - call.context.currentTime) * 1000);
    call.timers.add(timer);
  } else if (message.type === "call") {
    call.callId = message.id;
  } else if (message.type === "comparison") {
    showComparison(message.result);
  } else if (message.type === "error") {
    endConversation(call, message.message, !message.expired);
  }
}

function connect(call, session) {
  const endpoint = new URL("/api/call", window.location.href);
  endpoint.protocol = endpoint.protocol === "https:" ? "wss:" : "ws:";
  const socket = call.socket = new WebSocket(endpoint);
  socket.binaryType = "arraybuffer";
  socket.onopen = () => {
    socket.send(JSON.stringify({ session, sample_rate: call.context.sampleRate, device: deviceId() }));
    call.processor.port.postMessage(true);
    // Not "listening" yet: Kaka is only ready when his voice arrives.
    status.textContent = "काका आ रहे हैं… ज़रा रुकिए";
    call.waiting = [
      setTimeout(() => { status.textContent = "थोड़ा समय लग रहा है… नेटवर्क धीमा हो सकता है।"; }, 7000),
      setTimeout(() => {
        reportProblem("no_voice_in_time", call);
        endConversation(call, "काका से आवाज़ नहीं आई। नेटवर्क देखकर माइक फिर दबाएँ।", true);
      }, 20000),
    ];
  };
  socket.onmessage = ({ data }) => receive(call, data);
  socket.onclose = () => {
    if (activeCall !== call || call.socket !== socket) return;
    reportProblem("socket_closed", call);
    // The server remembers the crop and village, so the talk carries on where it stopped.
    if (call.heard && call.retries < 2) {
      call.retries += 1;
      call.heard = false;
      stopWaiting(call);
      interrupt(call);
      setState("connecting");
      status.textContent = "लाइन कट गई, फिर जोड़ रहे हैं…";
      setTimeout(() => { if (activeCall === call) connect(call, session); }, 1000);
      return;
    }
    endConversation(call, "कनेक्शन टूट गया। माइक दबाकर फिर शुरू करें।", true);
  };
}

async function openMicrophone(call) {
  const context = call.context = new AudioContext();
  const device = navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  }).then((stream) => {
    if (activeCall !== call) {
      stopTracks(stream);
      return null;
    }
    call.stream = stream;
    for (const track of stream.getTracks()) {
      track.addEventListener("ended", () => endConversation(call, "माइक बंद हो गया। फिर से शुरू करें।"), { once: true });
    }
    return stream;
  });
  const [, stream] = await Promise.all([
    context.resume(), device, context.audioWorklet.addModule(new URL("./mic-processor.js", import.meta.url)),
  ]);
  if (activeCall !== call) return;

  call.analyser = context.createAnalyser();
  call.analyser.fftSize = 512;
  call.wave = new Uint8Array(call.analyser.fftSize);
  call.analyser.connect(context.destination);
  animateVoice(call);

  const processor = call.processor = new AudioWorkletNode(context, "kaka-microphone", { channelCount: 1 });
  processor.port.onmessage = ({ data }) => {
    call.micLevel = Math.sqrt(data.reduce((sum, sample) => sum + sample * sample, 0) / data.length);
    if (activeCall !== call || call.socket?.readyState !== WebSocket.OPEN) return;
    // The speaker's sound reaches the mic, so Kaka would hear and interrupt himself.
    const kakaAudible = context.currentTime < call.nextStart + echoTailSeconds;
    if (kakaAudible) call.micLevel = 0;
    call.socket.send(speechPacket(kakaAudible ? new Float32Array(data.length) : data));
  };
  context.createMediaStreamSource(stream).connect(processor);
  // The worklet sends samples to the app and leaves its speaker output silent.
  processor.connect(context.destination);
}

async function startSession() {
  const ask = () => fetch("/api/start", { method: "POST", signal: AbortSignal.timeout(15000) });
  const response = await ask().catch(ask);
  if (!response.ok) throw new Error("काका से संपर्क नहीं हुआ। फिर कोशिश करें।");
  return (await response.json()).session;
}

async function beginConversation() {
  if (!micAvailable) {
    reportProblem("unsupported");
    status.textContent = "माइक उपलब्ध नहीं है। किसी दूसरे ब्राउज़र में खोलें।";
    return;
  }

  const call = activeCall = { retries: 0, playing: new Set(), timers: new Set(), pending: new Map(), nextStart: 0, began: Date.now() };
  welcome.hidden = true;
  conversation.replaceChildren();
  conversation.hidden = false;
  showComparison(null);
  waveform.hidden = false;
  voice.dataset.conversationActive = "";
  setState("connecting");
  mic.setAttribute("aria-label", "बातचीत बंद करें");
  status.textContent = "काका से जुड़ रहे हैं…";

  call.session = droppedSession ? Promise.resolve(droppedSession) : startSession();
  droppedSession = undefined;
  try {
    const [session] = await Promise.all([call.session, openMicrophone(call)]);
    if (activeCall === call) connect(call, session);
  } catch (error) {
    reportProblem(error.name === "NotAllowedError" ? "mic_denied"
      : error.name?.startsWith("Not") ? "mic_failed" : "start_failed", call);
    const message = error.name === "NotAllowedError"
      ? "बात करने के लिए ब्राउज़र में माइक की अनुमति दें।"
      : "बात शुरू नहीं हुई। माइक और कनेक्शन जाँचकर फिर कोशिश करें।";
    endConversation(call, message);
  }
}

function endConversation(call, message = "बातचीत खत्म हुई। फिर शुरू करने के लिए माइक दबाएँ।", dropped = false) {
  if (activeCall !== call) return;
  activeCall = undefined;
  stopWaiting(call);
  interrupt(call);
  call.socket?.close();
  if (call.processor) call.processor.port.close();
  if (call.stream) stopTracks(call.stream);
  if (call.context) call.context.close().catch(() => {});

  delete voice.dataset.conversationActive;
  setState("idle");
  voice.style.removeProperty("--level");
  waveform.hidden = true;
  mic.setAttribute("aria-label", "काका से बात शुरू करें");
  status.textContent = message;
  if (call.callId && conversation.querySelector(".message--farmer")) askFeedback(call.callId);

  call.session.then((token) => {
    if (dropped) {
      droppedSession = token;
      return undefined;
    }
    return fetch("/api/end", { method: "POST", headers: { "X-Kaka-Session": token }, keepalive: true });
  }).catch(() => {});
}

interruptButton.addEventListener("click", () => {
  const call = activeCall;
  if (!call) return;
  call.muted = Boolean(call.generating);  // Ignore the rest of this reply.
  interrupt(call);
  setState("listening");
  status.textContent = listeningStatus;
});

mic.addEventListener("click", () => {
  if (activeCall) endConversation(activeCall);
  else void beginConversation();
});
window.addEventListener("pagehide", () => {
  if (activeCall) endConversation(activeCall);
});
