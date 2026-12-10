"use strict";
const $ = id => document.getElementById(id);
const el = (tag, text) => {
  const node = document.createElement(tag);
  node.textContent = text;
  return node;
};
let result, target, example = false, busy = false;
function screen(id) {
  for (const name of ["inputs", "scope", "result"]) $(name).hidden = name !== id;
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
$("rounds").onchange = () => {
  $("cost").textContent = "Up to " + (1 + 2 * Number($("rounds").value)) + " billable API calls. Extra High reasoning may take several minutes per call.";
};
$("rounds").onchange();
$("back").onclick = $("again").onclick = () => { message(""); screen("inputs"); };
$("run").onclick = () => task(async () => {
  show(await request("/run", {resume:$("resume").value, job:$("job").value, selected:selected(),
    rounds:Number($("rounds").value), calibration:$("cal").checked}), false);
}, "Evaluating, rewriting and checking evidence. Keep this tab open.");
$("demo").onclick = () => task(async () => show(await request("/demo"), true));
function show(data, demo) {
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
