"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text) => {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
};
let result, target, example = false, busy = false;
function screen(id) {
  for (const name of ["inputs", "scope", "running", "result"]) $(name).hidden = name !== id;
  window.scrollTo(0, 0);
}
function message(text) {
  $("notice").textContent = text;
  $("notice").hidden = !text;
}
async function request(path, body, binary = false) {
  const raw = body instanceof File;
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST", headers: {"X-Astra": "1", "Content-Type": raw ? "application/octet-stream" : "application/json"},
    body: raw ? body : JSON.stringify(body)
  });
  if (!response.ok) throw new Error((await response.json()).error || "Request failed.");
  return binary ? response.blob() : response.json();
}
async function task(action, progress = "") {
  if (busy) return;
  busy = true;
  document.querySelector("main").inert = true;
  message(progress);
  try { await action(); message(""); }
  catch (error) { message(error.message); }
  finally { busy = false; document.querySelector("main").inert = false; }
}
request("/settings").then(s => {
  $("key").textContent = s.configured ? "API key configured. Import and line review are local." :
    "Local preview is ready. For live rewrites, set OPENAI_API_KEY in .env and restart.";
}).catch(e => message(e.message));
document.querySelectorAll("[data-file]").forEach(b => b.onclick = () => {
  target = b.dataset.file;
  $("upload").value = "";
  $("upload").click();
});
$("upload").onchange = () => task(async () => {
  const file = $("upload").files[0];
  if (!file) return;
  const ext = file.name.split(".").pop().toLowerCase();
  if (!["pdf","docx","txt","md"].includes(ext)) throw new Error("Use DOCX, PDF, TXT or Markdown.");
  $(target).value = (await request("/import/" + ext, file)).text;
});
const selected = () => Array.from(document.querySelectorAll("#lines input:checked"), n => Number(n.value));
function count() {
  const ids = selected();
  $("counts").textContent = ids.length + " editable lines selected. All other lines stay fixed.";
  $("run").disabled = !ids.length || !$("confirm").checked;
}
$("inspect").onclick = () => task(async () => {
  if (!$("job").value.trim()) throw new Error("Enter a job description.");
  const rows = await request("/inspect", {resume: $("resume").value});
  $("lines").replaceChildren();
  for (const row of rows) {
    if (!row.text.trim()) continue;
    const line = el("div", "");
    line.className = "line";
    line.append(el("span", row.id + 1));
    if (row.allowed) {
      const check = document.createElement("input");
      check.type = "checkbox";
      check.value = row.id;
      check.checked = row.selected;
      check.setAttribute("aria-label", "Edit " + row.allowed + " line " + (row.id + 1));
      const label = el("label", row.allowed);
      label.prepend(check);
      line.append(label);
    } else line.append(el("small", "Locked"));
    line.append(el("span", row.text));
    $("lines").append(line);
  }
  $("cal").checked = false;
  $("cal").onchange();
  screen("scope");
});
$("lines").onchange = () => { $("confirm").checked = false; count(); };
$("confirm").onchange = count;
$("cal").onchange = () => { $("warning").hidden = !$("cal").checked; $("confirm").checked = false; count(); };
const effortLabel = () => $("effort").selectedOptions[0].text.split(" · ")[0];
function settings() {
  const single = $("mode").value === "single";
  $("roundSettings").hidden = single;
  $("model").textContent = "GPT-6.2 Astra · " + effortLabel();
  $("cost").textContent = (single ?
    "One billable request. Astra scores its own rewrite. Choose separate rounds for a second evaluation." :
    "Up to " + (1 + 2 * Number($("rounds").value)) + " billable requests, including separate evidence reviews.") +
    ($("effort").value === "xhigh" ? " Extra High can take several minutes. Select Low for speed." : "");
}
for (const id of ["mode","rounds","effort"]) $(id).onchange = settings;
settings();
$("back").onclick = $("again").onclick = () => { message(""); screen("inputs"); };

function clock(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2,"0");
}
async function readEvents(body, signal, handle) {
  const response = await fetch("/run/live", {method:"POST", signal,
    headers:{"X-Astra":"1","Content-Type":"application/json"}, body:JSON.stringify(body)});
  if (!response.ok) throw new Error((await response.json()).error || "Unable to start.");
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const {value,done} = await reader.read();
      buffer += decoder.decode(value, {stream:!done});
      const lines = buffer.split("\n");
      buffer = lines.pop();
      if (done && buffer) lines.push(buffer);
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "error") throw new Error(event.message);
        if (event.type === "result") return event.result;
        handle(event);
      }
      if (done) throw new Error("Connection closed before the result arrived. Your inputs are still here.");
    }
  } finally { await reader.cancel().catch(() => {}); }
}
$("run").onclick = async () => {
  if (busy) return;
  busy = true;
  message("");
  const single = $("mode").value === "single";
  const body = {resume:$("resume").value, job:$("job").value, selected:selected(), single,
    effort:$("effort").value, rounds:Number($("rounds").value), calibration:$("cal").checked};
  const key = "astra.duration." + body.effort + "." + (single ? "single" : body.rounds);
  const controller = new AbortController();
  const start = performance.now();
  let last = start, calls = 0, tokens = 0, reported = 0, callStart = start, connected = false;
  $("phase").textContent = "Preparing your resume";
  $("call").textContent = "Connecting to the local app";
  $("activity").textContent = "Waiting for the local app.";
  $("timeline").replaceChildren();
  $("reference").textContent = "Completion time varies. The timer shows elapsed time.";
  try {
    const prior = Number(localStorage.getItem(key));
    if (prior > 0) $("reference").textContent = "Your last completed run with these settings took " + clock(prior) + ". This run may differ.";
  } catch { /* Browser storage is optional. */ }
  const elapsed = () => (performance.now() - start) / 1000;
  function tick() {
    const age = Math.floor((performance.now() - last) / 1000);
    $("elapsed").textContent = clock(elapsed()) + " elapsed";
    const current = calls ? "This call · " + clock((performance.now() - callStart) / 1000) + "   /   " : "";
    $("signal").textContent = current + (age > 12 ?
      "No local update for " + age + "s. Check the server connection." :
      connected ? "Local app connected · last update " + age + "s ago" : "Opening progress stream");
  }
  function log(text) { $("timeline").append(el("li", clock(elapsed()) + "   ·   " + text)); }
  function handle(e) {
    last = performance.now();
    connected = true;
    if (e.type === "call") {
      calls = e.number;
      callStart = last;
      $("phase").textContent = e.title;
      $("call").textContent = single ? "Single API call" : "API call " + calls + " of up to " + e.maximum;
      $("activity").textContent = "Sending request to OpenAI…";
      log(e.title);
    } else if (e.type === "connected") {
      $("activity").textContent = "OpenAI connected. Waiting for the first response event.";
    } else if (e.type === "accepted") {
      $("activity").textContent = "OpenAI accepted the request. Waiting for generated text. " +
        (body.effort === "xhigh" ? "Extra High reasoning can take several minutes." : "");
      log("OpenAI accepted call " + calls);
    } else if (e.type === "section") {
      $("phase").textContent = e.title;
      log(e.title);
    } else if (e.type === "receiving") {
      $("activity").textContent = "Receiving output from OpenAI · " + e.characters.toLocaleString() + " characters received";
    } else if (e.type === "checking") {
      if (Number.isFinite(e.tokens)) { tokens += e.tokens; reported++; }
      $("activity").textContent = "Checking the response and protected lines locally…";
      log("Response received in " + clock((last-callStart)/1000) +
          (Number.isFinite(e.tokens) ? " · " + e.tokens.toLocaleString() + " tokens" : ""));
    }
    tick();
  }
  tick();
  screen("running");
  $("cancel").onclick = () => controller.abort();
  const timer = setInterval(tick, 500);
  try {
    const data = await readEvents(body, controller.signal, handle);
    if (controller.signal.aborted) throw new Error("Stopped");
    const seconds = elapsed();
    const summary = (single ? "One pass with self-assessment" : "Separate review mode") + " · " +
      effortLabel() + " · " + clock(seconds) + " elapsed · " + calls + " API request" + (calls === 1 ? "" : "s") +
      (reported ? " · " + tokens.toLocaleString() + " reported tokens" : "");
    if (reported === calls) {
      try { localStorage.setItem(key, String(seconds)); } catch { /* Optional timing only. */ }
    }
    show(data, false, summary);
  } catch (error) {
    screen("scope");
    message(controller.signal.aborted ? "Run stopped. Your inputs are unchanged. Submitted work may still be billed." :
      error.message + " (after " + clock(elapsed()) + ")");
  } finally {
    clearInterval(timer);
    $("cancel").onclick = null;
    busy = false;
  }
};
$("demo").onclick = () => task(async () => show(await request("/demo"), true));
function show(data, demo, timing = "") {
  $("timing").textContent = timing;
  result = data;
  example = demo;
  $("kind").textContent = demo ? "OFFLINE EXAMPLE / ILLUSTRATIVE SCORES" :
    data.calibration ? "FICTIONAL TEST / DO NOT SUBMIT" : "03 / " + data.status.toUpperCase();
  $("stop").textContent = data.stop;
  $("scores").replaceChildren();
  for (const [label, value] of [["Original → projected", data.before + " → " + data.after],
    ...Object.entries(data.scores)]) {
    const box = el("div", label);
    box.className = "score";
    box.append(el("b", value));
    $("scores").append(box);
  }
  $("preview").textContent = data.resume;
  $("reason").textContent = data.final.explanation;
  $("report").textContent = data.report;
  $("gaps").replaceChildren();
  for (const gap of data.final.deductions) {
    $("gaps").append(el("p", gap.dimension + " −" + gap.points + " · " + gap.gap + " " + gap.fix));
  }
  if (!data.final.deductions.length) $("gaps").textContent = "No residual gaps in this evaluation.";
  $("changes").replaceChildren();
  $("changeCount").textContent = data.edits.length + " changed blocks";
  for (const edit of data.edits) {
    $("changes").append(el("h3", "Line " + edit.line + " · " + edit.kind),
      el("del", edit.before.join("\n")), el("ins", edit.after.join("\n")));
  }
  screen("result");
}
document.querySelectorAll("[data-download]").forEach(b => b.onclick = () => task(async () => {
  const format = b.dataset.download;
  const report = format === "report";
  const blob = report || format === "txt" ? new Blob([report ? result.report : result.resume], {type:"text/plain;charset=utf-8"}) :
    await request("/download", {text:result.resume, format}, true);
  const a = document.createElement("a");
  const prefix = example ? "example-" : result.calibration ? "test-only-" : result.status === "Draft" ? "draft-" : "";
  a.download = prefix + (report ? "evaluation.txt" : "resume." + format);
  a.href = URL.createObjectURL(blob);
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}));
