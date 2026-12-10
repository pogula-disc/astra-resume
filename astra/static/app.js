"use strict";
const $ = id => document.getElementById(id);
function el(tag, text = "", cls = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function button(text, fn, cls) {
  const b = el("button", text, cls);
  b.onclick = fn;
  return b;
}
let view = "inputs", busy = false, board = null, result, saved = null, example = false;
let lastSubmission = null, autoName = true, sourceSelection = null;
const expanded = new Set();
function screen(id) {
  view = id;
  for (const name of ["inputs","scope","board","result"]) $(name).hidden = name !== id;
  $("model").hidden = id === "board" || id === "result";
  window.scrollTo(0,0);
}
function message(text) {
  $("notice").textContent = text;
  $("notice").hidden = !text;
}
async function request(path, body, binary = false) {
  const raw = body instanceof File;
  const headers = {"X-Astra":"1"};
  const options = {headers,cache:"no-store"};
  if (body !== undefined) {
    options.method = "POST";
    headers["Content-Type"] = raw ? "application/octet-stream" : "application/json";
    options.body = raw ? body : JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "Request failed (HTTP " + response.status + ").");
  }
  return binary ? response.blob() : response.json();
}
async function task(action, progress = "") {
  if (busy) return;
  busy = true;
  document.querySelector("main").inert = true;
  document.querySelector("header").inert = true;
  message(progress);
  try { await action(); message(""); }
  catch (error) { message(error.message); }
  finally {
    busy = false;
    document.querySelector("main").inert = false;
    document.querySelector("header").inert = false;
  }
}
function download(blob, filename) {
  const a = document.createElement("a");
  a.download = filename;
  a.href = URL.createObjectURL(blob);
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
function clock(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2,"0");
}
const firstLine = text => text.split(/\r?\n/).map(x=>x.trim()).find(Boolean) || "";
function suggestName() {
  if (autoName) $("candidate").value = firstLine($("resume").value).replace(/^#+\s*|^name\s*:\s*/gi,"").split(/[|\t]/)[0].trim().slice(0,160);
}
$("candidate").oninput = () => {autoName = !$("candidate").value;};
$("resume").oninput = () => {sourceSelection = null; suggestName();};
function clean(value) {
  return value.normalize("NFC").replace(/[<>:"/\\|?*\p{C}]+/gu," ").replace(/\s+/g," ").replace(/^[ ._-]+|[ ._-]+$/g,"");
}
function suggestions(text) {
  const lines = text.split(/\r?\n/).map(s=>s.trim().replace(/^[#*\s]+/,"").replace(/\*\*/g,""));
  const fields = lines.flatMap(line=>line.split(/\s*[|]\s*|\s+(?=(?:end client|client(?: name)?|company(?: name)?|job title|role|position|location|duration)\s*:)/i));
  const field = re => fields.map(x=>x.match(re)).find(Boolean)?.[1]?.trim() || "";
  let title = field(/^(?:job title|position(?: title)?|role|title|job role)\s*[:–—-]\s*(.+)$/i);
  let client = field(/^(?:end client(?: name)?|hiring client|client(?: name)?)\s*[:–—-]\s*(.+)$/i) ||
    field(/^(?:hiring company|company(?: name)?|employer)\s*[:–—-]\s*(.+)$/i);
  const top = lines.find(x=>x && x.length <= 120 && !/^(?:job description|location|client|company|employer|duration|about|salary|remote|contract|end client)\b/i.test(x));
  title ||= top || "";
  const pair = title.match(/^(.{3,100}?)\s+(?:at|@)\s+([^@|]{2,80})$/i);
  if (pair) {title = pair[1]; client ||= pair[2];}
  if (/^(?:-|none|null|unknown|n\/?a|not specified|not provided|confidential)$/i.test(client)) client = "";
  return {title,client};
}
const cards = () => Array.from($("postings").children);
function postings() {
  return cards().map(c => Object.fromEntries(["title","client","job"].map(k=>[k,c.querySelector("."+k).value.trim()])));
}
function labelField(text, input) {
  const label = el("label", text, "field");
  label.append(input);
  return label;
}
function refreshCards() {
  const all = cards();
  $("countJobs").textContent = all.length + " / 60";
  $("addJob").disabled = all.length >= 60;
  all.forEach((c,i)=>{
    const title = c.querySelector(".title").value.trim();
    const client = c.querySelector(".client").value.trim();
    c.querySelector("summary").textContent = (i+1) + ". " + (title || "New job") + (client ? " · " + client : "");
    c.querySelector("button").disabled = all.length === 1;
  });
}
function addCard(data={}, open=true) {
  if (cards().length >= 60) throw new Error("A batch can contain up to 60 jobs.");
  const card = el("details","","posting");
  card.open = open;
  const job = el("textarea"), title = el("input"), client = el("input");
  job.className = "job"; job.maxLength = 45000; job.placeholder = "Paste the full job description";
  title.className = "title"; client.className = "client";
  title.maxLength = client.maxLength = 200;
  title.placeholder = "Senior Software Engineer";
  client.placeholder = "Leave blank if unavailable";
  job.value = data.job || "";
  title.value = data.title || ""; client.value = data.client || "";
  let autoTitle = !title.value, autoClient = !client.value;
  title.oninput = () => {autoTitle=false;refreshCards();};
  client.oninput = () => {autoClient=false;refreshCards();};
  function infer() {
    const guess = suggestions(job.value);
    if (autoTitle) title.value = guess.title;
    if (autoClient) client.value = guess.client;
    refreshCards();
  }
  job.oninput = infer;
  card.append(el("summary"),labelField("Job description",job),labelField("Target job title",title),
    labelField("Hiring client or company · optional",client),
    button("Remove job",()=>{card.remove();refreshCards();},"subtle"));
  $("postings").append(card);
  infer();
}
addCard();
$("addJob").onclick = () => {
  cards().forEach(c=>c.open=false);
  addCard();
  cards().at(-1).querySelector("textarea").focus();
};
function importJobs(rows) {
  const empty = postings().length === 1 && Object.values(postings()[0]).every(x=>!x);
  if ((empty ? 0 : cards().length) + rows.length > 60) throw new Error("Split the postings into batches of at most 60.");
  if (empty) $("postings").replaceChildren();
  cards().forEach(c=>c.open=false);
  rows.forEach((row,i)=>addCard(row,i===0));
}
async function read(file) {
  const ext = file.name.split(".").pop().toLowerCase();
  if (!["pdf","docx","txt","md"].includes(ext)) throw new Error("Use DOCX, PDF, TXT or Markdown.");
  return (await request("/import/"+ext,file)).text;
}
for (const [trigger,input] of [["uploadResume","resumeFile"],["uploadJobs","jobFiles"],["importCSV","csvFile"]]) {
  $(trigger).onclick = () => {$(input).value="";$(input).click();};
}
$("resumeFile").onchange = () => task(async()=>{
  if (!$("resumeFile").files.length) return;
  $("resume").value = await read($("resumeFile").files[0]);
  autoName=true; $("resume").oninput();
});
$("jobFiles").onchange = () => task(async()=>{
  const files = Array.from($("jobFiles").files);
  if (!files.length) return;
  if (files.length>60) throw new Error("Choose up to 60 files.");
  const rows=[];
  for (const f of files) {
    message("Reading " + (rows.length+1) + " of " + files.length);
    rows.push({job:await read(f)});
  }
  importJobs(rows);
});
$("csvFile").onchange = () => task(async()=>{
  if ($("csvFile").files.length) importJobs(await request("/queue/csv",$("csvFile").files[0]));
});
const selected = () => Array.from(document.querySelectorAll("#lines input:checked"), n=>Number(n.value));
function count() {
  const ids=selected();
  $("counts").textContent=ids.length+" editable lines selected. All other lines stay fixed.";
  $("run").disabled=!ids.length || !$("confirm").checked;
}
$("inspect").onclick=()=>task(async()=>{
  const items=postings();
  if (!clean($("candidate").value)) throw new Error("Enter the candidate name for filenames.");
  for (const [i,p] of items.entries()) {
    if (!clean(p.title) || !p.job || p.job.length>45000 || p.title.length>200 || p.client.length>200) {
      cards()[i].open=true;
      cards()[i].scrollIntoView();
      throw new Error("Check job "+(i+1)+". Enter a title and a description of up to 45,000 characters. Title and client can each be up to 200 characters.");
    }
  }
  const rows=await request("/inspect",{resume:$("resume").value});
  $("lines").replaceChildren();
  for (const row of rows) {
    if (!row.text.trim()) continue;
    const line=el("div","","line");
    line.append(el("span",row.id+1));
    if (row.allowed) {
      const check=el("input");
      check.type="checkbox";check.value=row.id;
      check.checked=sourceSelection ? sourceSelection.includes(row.id) : row.selected;
      check.setAttribute("aria-label","Edit "+row.allowed+" line "+(row.id+1));
      const label=el("label",row.allowed);label.prepend(check);line.append(label);
    } else line.append(el("small","Locked"));
    line.append(el("span",row.text));$("lines").append(line);
  }
  $("cal").checked=false;$("cal").onchange();settings();screen("scope");
});
$("lines").onchange=()=>{$("confirm").checked=false;count();};
$("confirm").onchange=count;
$("cal").onchange=()=>{$("warning").hidden=!$("cal").checked;$("confirm").checked=false;count();};
function settings() {
  const single=$("mode").value==="single", items=postings(), n=items.length;
  $("roundSettings").hidden=single;
  $("model").textContent="GPT-6.2 Astra · "+$("effort").selectedOptions[0].text.split(" · ")[0];
  const calls=n*(single?1:1+2*Number($("rounds").value));
  $("cost").textContent="Up to "+calls+" billable API "+(calls===1?"request":"requests")+" for this batch. "+
    (single?"Astra scores its own rewrite. ":"Each rewrite receives a separate review. ")+
    ($("effort").value==="xhigh"?"Choose Low for speed.":"");
  $("batchSummary").textContent=n+" target "+(n===1?"job":"jobs")+". Example filename · "+
    [$("candidate").value,items[0]?.title,items[0]?.client].filter(Boolean).map(clean).join(" - ")+".docx";
  $("run").textContent="Queue "+n+(n===1?" resume":" resumes")+" →";
}
for(const id of ["mode","rounds","effort"]) $(id).onchange=settings;
$("back").onclick=()=>{sourceSelection=selected();message("");screen("inputs");};
$("run").onclick=()=>task(async()=>{
  const body={resume:$("resume").value,candidate:$("candidate").value.trim(),postings:postings(),selected:selected(),
    single:$("mode").value==="single",effort:$("effort").value,rounds:Number($("rounds").value),calibration:$("cal").checked};
  const signature=JSON.stringify(body);
  if (!lastSubmission || lastSubmission.signature!==signature) {
    lastSubmission={signature,id:crypto.randomUUID().replaceAll("-","")};
  }
  const data=await request("/queue/batches",{...body,request_id:lastSubmission.id});
  lastSubmission=null;
  sourceSelection=body.selected;
  $("postings").replaceChildren();addCard();
  openBoard(data.batch);
},"Saving this batch locally. Wait for the dashboard before closing the tab.");

let batchChoice="", epoch=0, cycle=0, initial=true, online=false, dirtyLimit=false, polling=false;
function openBoard(batch="") {
  initial=false;
  batchChoice=batch;
  $("search").value="";$("stateFilter").value="";
  message("");screen("board");
  if (board && (!batch || board.jobs.some(j=>j.batch===batch))) renderBoard();
  else $("sync").textContent=batch?"Batch saved. Loading progress…":"Connecting…";
  poll();
}
$("dashboard").onclick=()=>openBoard();
$("new").onclick=$("addBatch").onclick=()=>{initial=false;message("");screen("inputs");};
function attention(j) {return Boolean(j.warning)||["failed","interrupted"].includes(j.state);}
function batchJobs() {return (board?.jobs||[]).filter(j=>!batchChoice||j.batch===batchChoice);}
function visibleJobs() {
  const q=$("search").value.trim().toLowerCase(), filter=$("stateFilter").value;
  return batchJobs().filter(j=>(!filter||(filter==="issues"?attention(j):j.state===filter)) &&
    [j.stem,j.title,j.client].join(" ").toLowerCase().includes(q));
}
function zipJobs() {
  const fmt=$("zipFormat").value;
  return visibleJobs().filter(j=>j.state==="done"&&j.formats.length&&(fmt==="all"||j.formats.includes(fmt)));
}
function serverTime(){return board.now+(performance.now()-epoch)/1000;}
function duration(j){
  const start=j.started||j.created;
  return clock((j.ended||serverTime())-start);
}
function usage(j){
  return duration(j)+" · "+j.calls+" API call"+(j.calls===1?"":"s")+" · "+j.tokens.toLocaleString()+" reported tokens";
}
const formatNames={docx:"Word",pdf:"PDF",txt:"Plain text",report:"Report"};
const suffix={docx:".docx",pdf:".pdf",txt:".txt",report:" - evaluation.txt"};
async function getFile(j,fmt){
  download(await request("/queue/jobs/"+j.id+"/file/"+fmt,undefined,true),j.stem+suffix[fmt]);
}
async function action(j,verb) {
  if (verb==="retry"&&!confirm("Retry this job? A new API request may incur charges.")) return;
  await request("/queue/jobs/"+j.id+"/"+verb,{});
  await poll();
}
async function reuse(j){
  const data=await request("/queue/jobs/"+j.id);
  if (($("resume").value||postings().some(p=>p.job||p.title||p.client)) &&
      !confirm("Replace the current input form with this saved source resume and its line selections?")) return;
  $("resume").value=data.common.resume;
  $("candidate").value=data.common.candidate;
  autoName=false;sourceSelection=data.common.selected;
  $("postings").replaceChildren();addCard();
  $("mode").value=data.common.single?"single":"review";
  $("rounds").value=data.common.rounds;$("effort").value=data.common.effort;
  settings();screen("inputs");
}
async function review(j){
  const data=await request("/queue/jobs/"+j.id);
  if (!data.result) throw new Error("This result is unavailable.");
  show(data.result,j);
  $("targetText").textContent=data.job;
  $("targetSettings").textContent="GPT-6.2 Astra · "+data.common.effort+" · "+
    (data.common.single?"Quick":"Separate review")+" · "+j.folder;
}
function jobCard(j) {
  const card=el("article","","jobRow");
  const main=el("div","","jobMain");
  const identity=el("div");
  identity.append(el("strong",j.title),el("small",j.client||"No client specified","clientName"));
  const status=el("div","","jobState");
  const state={queued:"Queued",running:"Running",done:j.warning?"Check result":"Completed",
    interrupted:"Interrupted",failed:"Failed",cancelled:"Cancelled"}[j.state];
  status.append(el("span",state,"pill "+(attention(j)?"issue":j.state)),el("span",j.phase,"phase"));
  if(j.state==="running"){
    const p=el("progress");p.setAttribute("aria-label",j.phase);status.append(p);
    status.append(el("small",[j.calls?"Call "+j.calls+" of up to "+j.maximum:"",j.detail,
      j.characters?j.characters.toLocaleString()+" characters":""].filter(Boolean).join(" · ")));
  }
  if(j.warning) status.append(el("small",j.warning,"warningText"));
  const timing=el("div","","jobTime");
  const t=el("strong",duration(j));t.dataset.timer=j.id;
  timing.append(t,el("small",j.score==null?(j.state==="queued"?"Waiting":"Elapsed"):
    "Score "+j.before+" → "+j.score));
  const actions=el("div","","tools actionsRow");
  if(j.state==="done"){
    actions.append(button("Review",()=>task(()=>review(j)),"primary"));
    if(j.formats.includes("docx")) actions.append(button("Word",()=>task(()=>getFile(j,"docx"))));
  }else if(j.state==="queued"||j.state==="running"){
    if(j.phase!=="Saving files") actions.append(button("Cancel",()=>task(()=>action(j,"cancel"))));
  }else actions.append(button("Retry",()=>task(()=>action(j,"retry"))));
  const toggle=button(expanded.has(j.id)?"Less":"Details",()=>{
    if(expanded.has(j.id))expanded.delete(j.id);else expanded.add(j.id);
    renderBoard();
  });
  toggle.setAttribute("aria-expanded",String(expanded.has(j.id)));
  actions.append(toggle);
  main.append(identity,status,timing,actions);card.append(main);
  if(expanded.has(j.id)){
    const detail=el("div","","jobDetail");
    detail.append(el("p",j.stem),el("small",j.folder+" · "+j.calls+" calls · "+j.tokens.toLocaleString()+" reported tokens"));
    const buttons=el("div","","tools");
    for(const fmt of j.formats) buttons.append(button(formatNames[fmt],()=>task(()=>getFile(j,fmt))));
    buttons.append(button("Reuse source resume",()=>task(()=>reuse(j))));
    detail.append(buttons);
    for(const [time,title] of j.events) detail.append(el("div",new Date(time*1000).toLocaleTimeString()+" · "+title,"muted"));
    card.append(detail);
  }
  return card;
}
function renderBoard() {
  if(!board)return;
  const batches=new Map(board.jobs.map(j=>[j.batch,j.folder]));
  if(batchChoice&&!batches.has(batchChoice)) batchChoice="";
  const choices=JSON.stringify([...batches]);
  if($("batchFilter").dataset.options!==choices){
    $("batchFilter").replaceChildren(new Option("All batches",""),...[...batches].map(([id,name])=>new Option(name,id)));
    $("batchFilter").dataset.options=choices;
  }
  $("batchFilter").value=batchChoice;
  const group=batchJobs(), visible=visibleJobs();
  const count=state=>group.filter(j=>j.state===state).length;
  const finished=group.length-count("running")-count("queued");
  const active=board.jobs.filter(j=>["queued","running"].includes(j.state)).length;
  const metrics=[["Total",group.length,""],["Queued",count("queued"),"queued"],["Running",count("running"),"running"],
    ["Completed",count("done"),"done"],["Needs attention",group.filter(attention).length,"issues"]];
  if(!$("metrics").childElementCount){
    for(const [label,,filter] of metrics){
      const b=button("",()=>{$("stateFilter").value=filter;renderBoard();},"metric");
      b.append(el("strong"),el("span",label));$("metrics").append(b);
    }
  }
  metrics.forEach(([,value,filter],i)=>{
    const b=$("metrics").children[i];b.firstChild.textContent=value;
    b.setAttribute("aria-pressed",String($("stateFilter").value===filter));
  });
  $("completion").max=group.length||1;$("completion").value=finished;
  $("totals").textContent=finished+" of "+group.length+" finished · "+count("cancelled")+" cancelled · "+
    group.reduce((s,j)=>s+j.tokens,0).toLocaleString()+" reported tokens";
  const durations=group.filter(j=>j.state==="done"&&j.started&&j.ended).map(j=>j.ended-j.started);
  $("average").textContent=durations.length ? "Average processing time per completed job in this view · "+
    clock(durations.reduce((a,b)=>a+b,0)/durations.length)+" (excludes queue time)" : "";
  $("capacity").textContent=(60-active)+" of 60 queue slots available";
  $("sync").textContent=online?"● Connected · updates every 2 seconds":"Reconnecting to local server…";
  $("directory").textContent=board.directory;
  if(!dirtyLimit&&document.activeElement!==$("parallel")) $("parallel").value=board.parallel;
  $("workerNote").textContent="Up to "+board.parallel+" jobs run at once across all batches. Lower this if you hit API limits. Pausing holds waiting jobs. Active calls can still be billed.";
  $("pause").textContent=board.pause?"Resume queue":"Pause queue";
  $("pauseReason").textContent=board.pause;$("pauseReason").hidden=!board.pause;
  const ready=zipJobs();
  $("zip").textContent="Download ZIP ("+ready.length+")";
  $("zip").disabled=!ready.length||ready.length>60;
  $("zipHint").textContent=ready.length>60?"Select a batch or narrow the search to at most 60 available jobs.":
    "ZIP includes matching completed jobs with the selected format. Check flagged results before using them.";
  const list=$("jobList");
  const existing=new Map(Array.from(list.children).map(c=>[c.dataset.id,c]));
  if(!visible.length){
    list.replaceChildren(el("p",board.jobs.length?"No jobs match these filters.":"No jobs yet. Start a new batch to see progress here."));
    return;
  }
  visible.forEach((j,i)=>{
    const signature=JSON.stringify([j,expanded.has(j.id)]);
    let card=existing.get(j.id);
    if(!card||card.signature!==signature){
      const next=jobCard(j);next.dataset.id=j.id;next.signature=signature;
      if(card)card.replaceWith(next);
      card=next;
    }
    if(list.children[i]!==card)list.insertBefore(card,list.children[i]||null);
    existing.delete(j.id);
  });
  existing.forEach(card=>card.remove());
}
async function poll(){
  const id=++cycle;
  polling=true;
  try{
    const data=await request("/queue");
    if(id!==cycle)return;
    board=data;epoch=performance.now();online=true;
    if(initial&&view==="inputs"&&!busy){
      initial=false;
      if(board.jobs.length&&!$("resume").value&&!postings().some(p=>p.job||p.title||p.client))screen("board");
    }
    if(view==="board")renderBoard();
  }catch{
    if(id!==cycle)return;
    online=false;
    $("sync").textContent="Disconnected. Check the local server. Reconnecting…";
  } finally { if(id===cycle)polling=false; }
}
$("batchFilter").onchange=()=>{batchChoice=$("batchFilter").value;renderBoard();};
$("search").oninput=$("stateFilter").onchange=$("zipFormat").onchange=renderBoard;
$("parallel").oninput=()=>{dirtyLimit=true;};
$("setParallel").onclick=()=>task(async()=>{
  const parallel=Number($("parallel").value);
  if(!Number.isInteger(parallel)||parallel<1||parallel>60)throw new Error("Choose 1 to 60 parallel jobs.");
  await request("/queue/settings",{parallel});dirtyLimit=false;await poll();
});
$("pause").onclick=()=>task(async()=>{await request("/queue/settings",{paused:!board.pause});await poll();});
$("zip").onclick=()=>task(async()=>{
  const ids=zipJobs().map(j=>j.id),format=$("zipFormat").value;
  download(await request("/queue/archive",{ids,format},true),"Astra-"+(batchChoice.slice(0,8)||"resumes")+"-"+format+".zip");
},"Preparing your ZIP…");
setInterval(()=>{if(view==="board"&&!document.hidden&&!polling)poll();},2000);
setInterval(()=>{
  if(view!=="board"||!board||!online)return;
  const index=new Map(board.jobs.map(j=>[j.id,j]));
  for(const node of document.querySelectorAll("[data-timer]")){
    const j=index.get(node.dataset.timer);if(j)node.textContent=duration(j);
  }
},1000);
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&view==="board")poll();});
request("/settings").then(s=>{
  $("key").textContent=s.configured?"API key configured. Import and line review are local.":
    "For live generation, set OPENAI_API_KEY in .env and restart. You can still view saved results.";
}).catch(e=>message(e.message));
poll();

$("demo").onclick=()=>task(async()=>show(await request("/demo"),null));
$("again").onclick=()=>{if(example)screen("inputs");else openBoard(saved.batch);};
function show(data,j){
  result=data;saved=j;example=!j;
  $("targetDetails").hidden=!j;$("targetDetails").open=false;
  $("resultTitle").textContent=j?j.title+(j.client?" · "+j.client:""):"Resume review";
  $("timing").textContent=j?usage(j)+" · "+j.stem:"";
  $("again").textContent=j?"Back to dashboard":"Back to inputs";
  $("kind").textContent=example?"OFFLINE EXAMPLE / ILLUSTRATIVE SCORES":
    data.calibration?"FICTIONAL TEST / DO NOT SUBMIT":data.status.toUpperCase();
  $("stop").textContent=[data.stop,j?.warning].filter(Boolean).join(" ");
  $("scores").replaceChildren();
  for(const [label,value] of [["Original → projected",data.before+" → "+data.after],...Object.entries(data.scores)]){
    const box=el("div",label,"score");box.append(el("b",value));$("scores").append(box);
  }
  $("preview").textContent=data.resume;$("reason").textContent=data.final.explanation;$("report").textContent=data.report;
  $("gaps").replaceChildren();
  for(const gap of data.final.deductions)$("gaps").append(el("p",gap.dimension+" −"+gap.points+" · "+gap.gap+" "+gap.fix));
  if(!data.final.deductions.length)$("gaps").textContent="No residual gaps in this evaluation.";
  $("changes").replaceChildren();$("changeCount").textContent=data.edits.length+" changed blocks";
  for(const edit of data.edits)$("changes").append(el("h3","Line "+edit.line+" · "+edit.kind),
    el("del",edit.before.join("\n")),el("ins",edit.after.join("\n")));
  screen("result");
}
document.querySelectorAll("[data-download]").forEach(b=>b.onclick=()=>task(async()=>{
  const format=b.dataset.download;
  if(saved?.formats.includes(format)){
    try { await getFile(saved,format); return; }
    catch { /* Rebuild from the saved review if the export was moved. */ }
  }
  const blob=["report","txt"].includes(format)?new Blob([format==="report"?result.report:result.resume],{type:"text/plain;charset=utf-8"}):
    await request("/download",{text:result.resume,format},true);
  download(blob,(saved?.stem||"example-resume")+suffix[format]);
}));
