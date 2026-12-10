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
let lastSubmission = null, profile = null, detectTimer;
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
$("resume").oninput = () => {
  profile=null;
  $("confirm").checked=false;
  clearTimeout(detectTimer);
  const source=$("resume").value;
  $("detected").textContent=source.trim()?"Reading candidate details locally…":"Upload or paste a source resume.";
  if (!source.trim())return;
  detectTimer=setTimeout(async()=>{
    try{
      const data=await request("/candidate",{resume:source});
      if($("resume").value===source)$("detected").textContent=(data.name||"Name not detected")+" · "+
        data.roles.length+" roles · "+data.count+" responsibility lines. Review these details before generating.";
    }catch(e){if($("resume").value===source)$("detected").textContent=e.message;}
  },300);
};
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
  $("resume").oninput();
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
function count() {
  const dirty=$("corrections").value!==$("resume").value;
  const problem=dirty?"Select Update details to review your corrections.":
    !profile?.name?"Add the candidate’s name on its own line at the top of the source.":
    !profile.count?"No responsibilities detected. Check the Experience heading and add bullets under each role.":"";
  $("approvalHint").textContent=problem;
  $("confirm").disabled=Boolean(problem);
  $("run").disabled=Boolean(problem)||!$("confirm").checked;
}
function fact(list, label, value) {
  const text=Array.isArray(value)?value.join("\n"):value;
  list.append(el("dt",label),el("dd",text||"Not detected",text?"":"missing"));
}
function present(data) {
  $("resume").value=data.source;
  profile=data;
  $("confirm").checked=false;
  $("corrections").value=$("resume").value;
  const facts=$("facts"), contact=el("dl","","facts");
  fact(contact,"Name",data.name);
  if(data.header.length)fact(contact,"Other header details",data.header);
  fact(contact,"Email",data.email);
  fact(contact,"Phone",data.phone);
  fact(contact,"LinkedIn",data.linkedin);
  facts.replaceChildren(contact,el("h2","Education and dates"),
    el("p",data.education.join("\n")||"Not detected","education"),
    el("h2","Work experience"));
  for(const [i,role] of data.roles.entries()){
    const card=el("section","","roleCard"), fields=el("dl","","facts");
    card.append(el("small","ROLE "+(i+1),"eyebrow"));
    fact(fields,"Client or employer",role.client);
    fact(fields,"Title",role.title);
    fact(fields,"Dates",role.dates);
    card.append(fields);
    if(role.details.length){
      card.append(el("small","Original details kept in the resume"),el("p",role.details.join("\n"),"originalDetails"));
    }
    if(role.responsibilities.length){
      const d=el("details");
      d.append(el("summary","Responsibilities to tailor · "+role.responsibilities.length+" source lines"),
        el("p",role.responsibilities.join("\n"),"originalDetails"));
      card.append(d);
    }else card.append(el("p","No responsibilities detected for this role. Check the source before continuing.","warn"));
    facts.append(card);
  }
  facts.append(el("p","Missing or misread details? Correct the source above. The original text in the template is what will be kept.","muted"));
  renderResume($("sourcePreview"),data.template);
  $("counts").textContent=data.roles.length+" roles found · "+data.count+" responsibility lines eligible for rewriting.";
  $("correct").open=!data.name||!data.count;
  count();settings();
}
$("corrections").oninput=()=>{$("confirm").checked=false;count();};
$("refresh").onclick=()=>task(async()=>{
  const source=$("corrections").value;
  const data=await request("/candidate",{resume:source});
  $("resume").value=source;
  $("resume").oninput();
  present(data);
});
$("inspect").onclick=()=>task(async()=>{
  const items=postings();
  for (const [i,p] of items.entries()) {
    if (!clean(p.title) || !p.job || p.job.length>45000 || p.title.length>200 || p.client.length>200) {
      cards()[i].open=true;
      cards()[i].scrollIntoView();
      throw new Error("Check job "+(i+1)+". Enter a title and a description of up to 45,000 characters. Title and client can each be up to 200 characters.");
    }
  }
  present(await request("/candidate",{resume:$("resume").value}));
  screen("scope");
});
$("confirm").onchange=count;
let rates={};
const usd=n=>"$"+n.toFixed(n>0&&n<.01?5:n<1?4:2);
function priceExample(n,single,calls) {
  const input=Number($("inputCount").value),output=Number($("outputCount").value);
  const model=$("modelChoice").value,remote=$("processing").value==="batch";
  $("comparison").replaceChildren();
  if(!rates[model]||!$("inputCount").checkValidity()||!$("outputCount").checkValidity()){
    $("illustration").textContent="Cost example unavailable";
    $("assumptions").textContent="";
    return;
  }
  const per=m=>(input*rates[m][0]+output*rates[m][2])/1000000;
  const total=per(model)*calls*(remote ? 0.5 : 1);
  $("illustration").textContent=usd(total)+" example for "+n+(n===1?" posting":" postings");
  $("assumptions").textContent="Assumes "+input.toLocaleString()+" input and "+output.toLocaleString()+
    " output tokens per request"+(single?".":", using all "+calls+" calls.")+
    " Actual charges vary. This is not a spending limit.";
  for(const m of Object.keys(rates)){
    const tr=el("tr");
    tr.append(el("td",m.split("-").at(-1)),el("td",usd(per(m)*calls)),el("td",usd(per(m)*n*.5)));
    $("comparison").append(tr);
  }
}
for(const id of ["inputCount","outputCount"]) $(id).oninput=()=>settings();
function settings() {
  const remote=processingMode($("processing"),$("mode"));
  $("batchNotice").hidden=!remote;
  const single=$("mode").value==="single", items=postings(), n=items.length;
  $("roundSettings").hidden=single;
  $("model").textContent=$("modelChoice").selectedOptions[0].text+" · "+$("effort").selectedOptions[0].text.split(" · ")[0];
  const calls=n*(single?1:1+2*Number($("rounds").value));
  $("cost").textContent="Up to "+calls+" billable API "+(calls===1?"request":"requests")+" for this batch. "+
    (single?"The model scores its own rewrite. ":"Each rewrite receives a separate review. ")+
    ($("effort").value==="xhigh"?"Choose Low for speed.":"");
  priceExample(n,single,calls);
  $("batchSummary").textContent=n+" target "+(n===1?"job":"jobs")+". Example filename · "+
    [profile?.name,items[0]?.title,items[0]?.client].filter(Boolean).map(clean).join(" - ")+".docx";
  $("run").textContent="Queue "+n+(n===1?" resume":" resumes")+" · up to "+calls+(calls===1?" call":" calls");
}
for(const id of ["mode","rounds","effort","modelChoice","processing"]) $(id).onchange=()=>{
  count();settings();
};
$("back").onclick=()=>{message("");screen("inputs");};
$("run").onclick=()=>task(async()=>{
  count();
  if($("run").disabled)throw new Error("Review and confirm the current candidate details first.");
  const body={resume:$("resume").value,postings:postings(),confirmed:true,revision:profile.revision,
    model:$("modelChoice").value,processing:$("processing").value,
    single:$("mode").value==="single",effort:$("effort").value,rounds:Number($("rounds").value)};
  const signature=JSON.stringify(body);
  if (!lastSubmission || lastSubmission.signature!==signature) {
    lastSubmission={signature,id:crypto.randomUUID().replaceAll("-","")};
  }
  const data=await request("/queue/confirmed",{...body,request_id:lastSubmission.id});
  lastSubmission=null;
  $("confirm").checked=false;
  $("postings").replaceChildren();addCard();
  openBoard(data.batch);
},"Saving this batch locally. Wait for the dashboard before closing the tab.");

let dayChoice="", batchChoice="", epoch=0, cycle=0, initial=true, online=false, dirtyLimit=false, polling=false;
function openBoard(batch="") {
  initial=false;
  batchChoice=batch;dayChoice="";
  $("search").value="";$("stateFilter").value="";
  message("");screen("board");
  if (board && (!batch || board.jobs.some(j=>j.batch===batch))) renderBoard();
  else $("sync").textContent=batch?"Batch saved. Loading progress…":"Connecting…";
  poll();
}
$("dashboard").onclick=()=>openBoard();
$("new").onclick=$("addBatch").onclick=()=>{initial=false;message("");screen("inputs");};
function issue(j) {return Boolean(j.warning)||["failed","interrupted"].includes(j.state);}
function attention(j) {return issue(j)||j.target_met===false;}
function dayJobs() {return (board?.jobs||[]).filter(j=>!dayChoice||j.day===dayChoice);}
function batchJobs() {return dayJobs().filter(j=>!batchChoice||j.batch===batchChoice);}
function visibleJobs() {
  const q=$("search").value.trim().toLowerCase(), filter=$("stateFilter").value;
  return batchJobs().filter(j=>(!filter||(filter==="issues"?attention(j):filter==="met"?j.target_met===true:filter==="below"?j.target_met===false:j.state===filter)) &&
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
  if (verb==="cancel-batch"&&!confirm("Cancel this entire OpenAI batch, including its other postings? Completed work may still be charged."))return;
  if (verb==="retry"&&!confirm("Retry this job? A new API request may incur charges.")) return;
  await request("/queue/jobs/"+j.id+"/"+verb,{});
  await poll();
}
async function reuse(j){
  const data=await request("/queue/jobs/"+j.id);
  if (($("resume").value||postings().some(p=>p.job||p.title||p.client)) &&
      !confirm("Replace the current input form with this saved source resume?")) return;
  $("resume").value=data.common.resume;
  $("resume").oninput();
  $("postings").replaceChildren();addCard();
  $("modelChoice").value=data.common.model||"gpt-6.2-astra";
  $("processing").value=data.common.processing||"standard";
  $("mode").disabled=false;
  $("mode").value=data.common.single?"single":"review";
  $("rounds").value=data.common.rounds;$("effort").value=data.common.effort;
  settings();screen("inputs");
}
async function review(j){
  const data=await request("/queue/jobs/"+j.id);
  if (!data.result) throw new Error("This result is unavailable.");
  show(data.result,j);
}
let versionJob=null, pendingRerun=null;
function describe(j) {
  return j.stem+" · "+j.folder+" · "+j.model+(j.score==null?"":" · Score "+j.score);
}
function dialogError(id,error) {
  $(id).hidden=!error;
  $(id).textContent=error?.message||"";
}
async function submitDialog(dialog,errorId,action) {
  if(busy)return;
  busy=true;
  dialog.inert=true;
  dialogError(errorId,null);
  try{
    await action();
    dialog.close();
  }catch(e){dialogError(errorId,e);}
  finally{dialog.inert=false;busy=false;}
}
for(const dialog of [$("deleteDialog"),$("rerunDialog")]){
  dialog.oncancel=e=>{if(busy)e.preventDefault();};
}
function askDelete(j) {
  versionJob=j;
  $("deleteName").textContent=describe(j);
  dialogError("deleteError",null);
  $("deleteDialog").showModal();
}
$("cancelDelete").onclick=()=>$("deleteDialog").close();
$("confirmDelete").onclick=()=>submitDialog($("deleteDialog"),"deleteError",async()=>{
  const key=versionJob.id;
  await request("/queue/jobs/"+key+"/delete",{confirmed:true});
  expanded.delete(key);
  if(saved?.id===key){
    saved=result=null;
    $("preview").replaceChildren();
    $("resultTitle").textContent=$("timing").textContent=$("stop").textContent="";
  }
  screen("board");
  board.jobs=board.jobs.filter(j=>j.id!==key);
  renderBoard();
  await poll();
  message("Resume deleted from the dashboard and local exports.");
});

for(const [dest,source] of [["rerunModel","modelChoice"],["rerunEffort","effort"],
  ["rerunProcessing","processing"],["rerunMode","mode"],["rerunRounds","rounds"]]){
  $(dest).replaceChildren(...Array.from($(source).options,o=>o.cloneNode(true)));
  $(dest).onchange=updateRerun;
}
function processingMode(processing,mode) {
  const remote=processing.value==="batch";
  if(remote&&!mode.disabled){mode.dataset.standard=mode.value;mode.value="single";}
  if(!remote&&mode.disabled)mode.value=mode.dataset.standard||"review";
  mode.disabled=remote;
  return remote;
}
function rerunOptions(){
  return {model:$("rerunModel").value,effort:$("rerunEffort").value,processing:$("rerunProcessing").value,
    single:$("rerunMode").value==="single",rounds:Number($("rerunRounds").value)};
}
function updateRerun(){
  const batch=processingMode($("rerunProcessing"),$("rerunMode"));
  const options=rerunOptions(), calls=options.single?1:1+2*options.rounds;
  $("rerunRoundLabel").hidden=options.single;
  $("rerunBatchNotice").hidden=!batch;
  $("rerunCost").textContent=options.single?"One paid request with a self-assessed score.":
    "Up to "+calls+" paid requests. Stops early if all three scores reach 99 or no supported fixes remain.";
  const rate=rates[options.model], input=Number($("inputCount").value)||4000,output=Number($("outputCount").value)||3000;
  $("rerunEstimate").textContent=rate?"Example cost "+usd((input*rate[0]+output*rate[2])*calls*(batch ? 0.5 : 1)/1e6)+
    " for all "+calls+" requests at "+input.toLocaleString()+" input and "+output.toLocaleString()+
    " output tokens each. Actual usage varies.":"Actual charges depend on token usage.";
}
function askRerun(j){
  versionJob=j;
  $("rerunName").textContent=describe(j);
  $("rerunModel").value="gpt-6.2-astra";
  $("rerunEffort").value="xhigh";
  $("rerunProcessing").value="standard";
  $("rerunMode").disabled=false;
  $("rerunMode").value="review";
  $("rerunRounds").value="3";
  dialogError("rerunError",null);
  updateRerun();
  $("rerunDialog").showModal();
}
$("cancelRerun").onclick=()=>$("rerunDialog").close();
$("startRerun").onclick=()=>submitDialog($("rerunDialog"),"rerunError",async()=>{
  const options=rerunOptions(),key=versionJob.id,signature=JSON.stringify([key,options]);
  if(pendingRerun?.signature!==signature)pendingRerun={signature,id:crypto.randomUUID().replaceAll("-","")};
  const data=await request("/queue/jobs/"+key+"/rerun",{...options,request_id:pendingRerun.id});
  pendingRerun=null;
  openBoard(data.batch);
});
$("rerunResult").onclick=()=>askRerun(saved);
$("deleteResult").onclick=()=>askDelete(saved);
function jobCard(j) {
  const card=el("article","","jobRow");
  const main=el("div","","jobMain");
  const identity=el("div");
  identity.append(el("strong",j.title),el("small",j.client||"No client specified","clientName"));
  const status=el("div","","jobState");
  const state={queued:"Queued",running:"Running",done:j.warning?"Check result":"Completed",
    interrupted:"Interrupted",failed:"Failed",cancelled:"Cancelled"}[j.state];
  status.append(el("span",state,"pill "+(issue(j)?"issue":j.state)),el("span",j.phase,"phase"));
  if(j.state==="running"){
    const p=el("progress");p.setAttribute("aria-label",j.phase);status.append(p);
    status.append(el("small",[j.calls?"Call "+j.calls+" of up to "+j.maximum:"",j.detail,
      j.characters?j.characters.toLocaleString()+" characters":""].filter(Boolean).join(" · ")));
  }
  if(j.target_met!=null)status.append(el("small",j.target_met?"All three scores reached 99+":"Below the 99+ target",j.target_met?"goalMet":"goalMiss"));
  if(j.scores)status.append(el("small",Object.entries(j.scores).map(([name,value])=>name+" "+value).join(" · ")));
  if(j.previous_id)identity.append(el("small","Rerun · previous version scored "+j.previous_score));
  if(j.warning) status.append(el("small",j.warning,"warningText"));
  const timing=el("div","","jobTime");
  const t=el("strong",duration(j));t.dataset.timer=j.id;
  timing.append(t,el("small",j.score==null?(j.state==="queued"?"Waiting":"Elapsed"):
    "Score "+j.before+" → "+j.score));
  timing.append(el("small",j.usd==null?"Cost pending or unavailable":"Est. "+usd(j.usd)));
  identity.append(el("small",j.day+" · "+j.model+" · "+(j.processing==="batch"?"OpenAI Batch":"Standard")));
  if(j.remote_id) identity.append(el("small",j.remote_id));
  const actions=el("div","","tools actionsRow");
  if(j.state==="done"){
    const link=el("a","Open resume","openResume");
    link.href="/assets/view.html#"+j.id;link.target="_blank";link.rel="noopener";
    actions.append(link,button("Review",()=>task(()=>review(j))));
    actions.append(button("Rerun",()=>askRerun(j)),button("Delete",()=>askDelete(j),"danger"));
    if(j.formats.includes("docx")) actions.append(button("Word",()=>task(()=>getFile(j,"docx"))));
  }else if(j.state==="queued"||j.state==="running"){
    if(j.phase!=="Saving files"&&!j.cancelling) {
      const remote=Boolean(j.group);
      actions.append(button(remote?"Cancel whole batch":"Cancel",()=>task(()=>action(j,remote?"cancel-batch":"cancel"))));
    }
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
    const attempts=j.calls+(j.prior_calls||0);
    detail.append(el("p",j.stem),el("small",j.folder+" · "+attempts+" requests across attempts · "+j.tokens.toLocaleString()+" reported tokens"));
    if(j.usd!=null)detail.append(el("p","Estimated "+usd(j.usd)+" across "+j.priced_calls+" priced calls. "+
      j.input_tokens.toLocaleString()+" input tokens ("+j.cached_tokens.toLocaleString()+" cached reads, "+
      j.cache_write_tokens.toLocaleString()+" cache writes), "+j.output_tokens.toLocaleString()+" output including reasoning."));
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
  const days=[...new Set(board.jobs.map(j=>j.day))].sort().reverse();
  if(dayChoice&&!days.includes(dayChoice))dayChoice="";
  if($("dayFilter").dataset.options!==JSON.stringify(days)){
    $("dayFilter").replaceChildren(new Option("All dates",""),...days.map(day=>new Option(day,day)));
    $("dayFilter").dataset.options=JSON.stringify(days);
  }
  $("dayFilter").value=dayChoice;
  const batches=new Map(dayJobs().map(j=>[j.batch,j.folder]));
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
  const priced=group.filter(j=>j.usd!=null);
  $("costTotal").textContent=priced.length ? "Estimated cost · "+usd(priced.reduce((s,j)=>s+j.usd,0))+
    " across "+priced.length+" jobs with usage data" : "Estimated cost · awaiting priced usage";
  $("folderWarning").hidden=!board.unmoved?.length;
  $("folderWarning").textContent="Some previous folders remain in their original locations. Check for name conflicts or permissions. "+(board.unmoved||[]).join(", ");
  $("capacity").textContent=(60-active)+" of 60 queue slots available";
  $("sync").textContent=online?"● Connected · updates every 2 seconds":"Reconnecting to local server…";
  $("directory").textContent=board.directory;
  if(!dirtyLimit&&document.activeElement!==$("parallel")) $("parallel").value=board.parallel;
  $("workerNote").textContent="Up to "+board.parallel+" Standard jobs run at once. OpenAI schedules discounted batches separately. Pausing holds new starts. Submitted work can still be billed.";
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
$("dayFilter").onchange=()=>{dayChoice=$("dayFilter").value;batchChoice="";renderBoard();};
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
  rates=s.rates||{};settings();
  $("key").textContent=s.configured?"API key configured. Import and candidate confirmation are local.":
    "For live generation, set OPENAI_API_KEY in .env and restart. You can still view saved results.";
}).catch(e=>message(e.message));
poll();

$("demo").onclick=()=>task(async()=>show(await request("/demo"),null));
$("again").onclick=()=>{
  if(example)return screen("inputs");
  message("");screen("board");renderBoard();poll();
};
function show(data,j){
  result=data;saved=j;example=!j;
  $("rerunResult").hidden=$("deleteResult").hidden=!j;
  $("resultTitle").textContent=j?j.title+(j.client?" · "+j.client:""):"Resume review";
  $("timing").textContent=j?usage(j)+" · "+j.stem:"";
  $("again").textContent=j?"Back to dashboard":"Back to inputs";
  const passed=["Machine","Recruiter","Engineering"].every(k=>data.scores[k]>=99);
  $("kind").textContent=example?"OFFLINE EXAMPLE / ILLUSTRATIVE SCORES":
    data.calibration?"FICTIONAL TEST / DO NOT SUBMIT":passed?data.status.toUpperCase():"DRAFT";
  $("goal").className=passed?"goalMet":"goalMiss";
  $("goal").textContent=passed?"Target met on all three scores.":"Below target. Each score needs to reach 99 or higher.";
  if(j?.previous_id)$("goal").textContent+=" Previous version scored "+j.previous_score+". Different runs can grade differently.";
  $("stop").textContent=[data.stop,j?.warning].filter(Boolean).join(" ");
  $("scores").replaceChildren();
  for(const [label,value] of [["Source → result",data.before+" → "+data.after],...Object.entries(data.scores)]){
    const box=el("div",label,"score");box.append(el("b",value));$("scores").append(box);
  }
  renderResume($("preview"),data.template);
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
