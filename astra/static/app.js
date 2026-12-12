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
let profile = null, detectTimer, detection=0;
let person=null, people=[], editing=false, creating=false, profileOnly=false, personChoice="";
let bulkMode=false, modelLabel="Astra";
const singleEditor={tier:"standard", effort:"low", drafts:[]};
const bulkEditor={tier:"economy", effort:"low", drafts:[]};
const editor=()=>bulkMode?bulkEditor:singleEditor;
const submittedRows=() => $(bulkMode?"bulkJobs":"submittedJobs");
const expanded = new Set();
function activeNav(){
  const nav=view==="board"||view==="result"&&!example?"dashboard":bulkMode?"bulk":"new";
  for(const name of ["new","dashboard","bulk"]){
    if(name===nav)$(name).setAttribute("aria-current","page");
    else $(name).removeAttribute("aria-current");
  }
}
function screen(id) {
  view = id;
  activeNav();
  for (const name of ["inputs","scope","board","result"]) $(name).hidden = name !== id;
  $("model").hidden = id === "board" || id === "result";
  if(id==="inputs")editor().tracker.sync();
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
  try { const notice=await action(); message(typeof notice==="string"?notice:""); }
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
function stopDetection(){
  clearTimeout(detectTimer);
  detection++;
}
$("resume").oninput = () => {
  profile=null;
  $("confirm").checked=false;
  stopDetection();
  const version=detection;
  const source=$("resume").value;
  $("detected").textContent=source.trim()?"Reading candidate details locally…":"";
  if (!source.trim()){
    if(!manual.dirty())fillManual(person?.manual?person:null,"");
    return;
  }
  detectTimer=setTimeout(async()=>{
    try{
      const data=await request("/candidate",{resume:source});
      if(version!==detection)return;
      if(!manual.dirty()&&manualSource!==source)fillManual(data,source);
      showDetected(data);
    }catch(e){if(version===detection)$("detected").textContent=e.message;}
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
  $("countJobs").textContent = bulkMode&&all.length ? all.length + " / 60" : "";
  $("jobHeading").textContent=all.length?(bulkMode?"Target jobs":"Target job"):(bulkMode?"Batch progress":"Resume progress");
  $("postingHint").textContent=all.length?(bulkMode?
    "Add one posting per job. Check the suggested titles and clients before submitting.":""):
    "Select a status or score to open the details on your dashboard.";
  $("uploadJobs").hidden=!bulkMode&&!all.length;
  $("nextJob").hidden=bulkMode||all.length>0;
  if(cardsReady)settings();
  if(!bulkMode)return;
  $("addJob").disabled = all.length >= 60;
  const seen=new Map();
  all.forEach((c,i)=>{
    const title = c.querySelector(".title").value.trim();
    const client = c.querySelector(".client").value.trim();
    const description=c.querySelector(".job").value.trim().toLowerCase().replace(/\s+/g," ");
    const repeat=seen.get(description);
    if(description&&!repeat)seen.set(description,i+1);
    c.querySelector("summary").textContent = (i+1) + ". " + (title || "New job") + (client ? " · " + client : "") +
      (repeat?" · Repeat of job "+repeat+" · fresh resume":"");
    c.querySelector("button").disabled = all.length === 1;
  });
}
function addCard(data={}, open=true) {
  if(!bulkMode&&cards().length)throw new Error("Only one job is allowed for an individual resume.");
  if (cards().length >= 60) throw new Error("A batch can contain up to 60 jobs.");
  const card = bulkMode?el("details","","posting"):el("div","","posting singlePosting");
  if(bulkMode){
    card.open=open;
    card.append(el("summary"));
  }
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
  card.append(labelField("Job description",job),labelField("Target job title",title),
    labelField("Hiring client or company · optional",client));
  if(bulkMode)card.append(button("Remove job",()=>{card.remove();refreshCards();},"subtle"));
  $("postings").append(card);
  infer();
}
let cardsReady=false;
$("addJob").onclick = $("nextJob").onclick = () => {
  if(!bulkMode&&cards().length)return;
  for(const row of submittedRows().querySelectorAll("details"))row.open=false;
  cards().forEach(c=>c.open=false);
  addCard();
  cards().at(-1).querySelector("textarea").focus();
};
function importJobs(rows) {
  const empty = postings().length === 1 && Object.values(postings()[0]).every(x=>!x);
  if(!bulkMode){
    if(rows.length!==1)throw new Error("Use Batch processing to import multiple jobs.");
    if(!empty&&cards().length&&!confirm("Replace the current job description, title and client?"))return;
    $("postings").replaceChildren();
    addCard(rows[0]);
    return;
  }
  if ((empty ? 0 : cards().length) + rows.length > 60) throw new Error("Split the postings into batches of at most 60.");
  if (empty) $("postings").replaceChildren();
  cards().forEach(c=>c.open=false);
  rows.forEach((row,i)=>addCard(row,i===0));
}
async function read(file) {
  const ext=file.name.toLowerCase().match(/\.[a-z0-9]+$/)?.[0];
  if(!$("resumeFile").accept.split(",").includes(ext)){
    throw new Error("Choose a DOCX, DOC, text PDF, ODT, RTF, TXT or Markdown file.");
  }
  if(!file.size)throw new Error("This file is empty. Choose a document with readable text.");
  if(file.size>5*1024*1024)throw new Error("Choose a file of 5 MB or less.");
  return (await request("/import/"+ext.slice(1),file)).text;
}
for (const [trigger,input] of [["uploadResume","resumeFile"],["uploadJobs","jobFiles"],["importCSV","csvFile"]]) {
  $(trigger).onclick = () => {$(input).value="";$(input).click();};
}
function importResume(files){
  return task(async()=>{
    if(files.length!==1)throw new Error("Choose one resume file at a time for this candidate.");
    const source=await read(files[0]);
    if(changedCandidate()&&!confirm("Replace your unsaved candidate edits with this resume?"))return;
    const stayManual=manualMode;
    let data;
    if(editing){
      data=await request("/candidate",{resume:source});
      stopDetection();
      $("resume").value=data.source;
      fillManual(data,$("resume").value);
    }else{
      data=await storeDraft(source);
    }
    if(!reusable()){
      entryMode(stayManual);
      drawPerson();
      showDetected(data);
    }
    return "Imported "+files[0].name+" · "+(data.name||"Name not detected");
  },"Reading resume locally…");
}
$("resumeFile").onchange=()=>{
  if($("resumeFile").files.length)importResume(Array.from($("resumeFile").files));
};

// Only file drags belong to the importer. Keep ordinary text drops in the editors.
const dropArea=$("sourceForm");
function fileDrag(event){
  return Array.from(event.dataTransfer?.types||[]).includes("Files");
}
function overResume(event){
  return !busy&&view==="inputs"&&!dropArea.hidden&&dropArea.contains(event.target);
}
function highlightDrop(event){
  if(!fileDrag(event))return;
  event.preventDefault();
  const accepted=overResume(event);
  event.dataTransfer.dropEffect=accepted?"copy":"none";
  dropArea.classList.toggle("dragging",accepted);
}
const clearDrop=()=>dropArea.classList.remove("dragging");
document.addEventListener("dragenter",highlightDrop);
document.addEventListener("dragover",highlightDrop);
dropArea.addEventListener("dragleave",event=>{
  if(!dropArea.contains(event.relatedTarget))clearDrop();
});
document.addEventListener("dragend",clearDrop);
document.addEventListener("drop",event=>{
  clearDrop();
  if(!fileDrag(event))return;
  // Never let a missed drop navigate away from the current form.
  event.preventDefault();
  if(!overResume(event))return;
  const transfer=event.dataTransfer;
  if(Array.from(transfer.items||[]).some(item=>item.webkitGetAsEntry?.()?.isDirectory)){
    message("Choose a resume file instead of a folder.");
    return;
  }
  importResume(Array.from(transfer.files));
});
$("jobFiles").onchange = () => task(async()=>{
  const files = Array.from($("jobFiles").files);
  if (!files.length) return;
  if(!bulkMode&&files.length>1)throw new Error("Choose one job file or use Batch processing.");
  if (files.length>60) throw new Error("Choose up to 60 files.");
  const rows=[];
  for (const f of files) {
    message("Reading " + (rows.length+1) + " of " + files.length);
    rows.push({job:await read(f)});
  }
  importJobs(rows);
});
$("csvFile").onchange = () => task(async()=>{
  if (bulkMode&&$("csvFile").files.length) importJobs(await request("/queue/csv",$("csvFile").files[0]));
});
const reusable = () => Boolean(person?.confirmed && !editing);
const manual=candidateForm();
let manualMode=true, manualSource="";
const importText=data=>(data?.manual?data.import_source||"":data?.source||"").replace(/\r\n?/g,"\n");
function showDetected(data){
  $("detected").textContent=(data.name||"Name not detected")+" · "+
    data.roles.length+(data.roles.length===1?" role":" roles")+" detected. Select Enter manually to edit the fields.";
}
function fillManual(data,source){
  if(person?.manual&&source===importText(person))data=person;
  manual.reset(data?.manual??data?.manual_prefill);
  manualSource=source;
  $("prefillHint").hidden=!source;
}
function changedCandidate(){
  return manual.dirty()||$("resume").value!==importText(person);
}
function entryMode(useManual){
  manualMode=useManual;
  $("manualMode").setAttribute("aria-pressed",String(useManual));
  $("importMode").setAttribute("aria-pressed",String(!useManual));
  $("manualForm").hidden=!useManual;
  $("importForm").hidden=useManual;
  profile=null;
  $("confirm").checked=false;
}
async function editFields(){
  stopDetection();
  const source=$("resume").value;
  if(source.trim()&&source!==manualSource){
    if(!manual.dirty()||confirm("Replace your unsaved manual edits with the updated resume? Cancel keeps your edits.")){
      const data=await request("/candidate",{resume:source});
      fillManual(data,source);
      showDetected(data);
    }else{
      $("detected").textContent="Your manual edits are still in the form.";
    }
  }
  entryMode(true);
  drawPerson();
}
$("manualMode").onclick=()=>task(editFields);
$("importMode").onclick=()=>{
  message("");
  entryMode(false);
  drawPerson();
};
function personLabel(p, list) {
  const duplicate=list.some(other=>other.id!==p.id&&other.name===p.name);
  const suffix=duplicate?" · "+new Date(p.used*1000).toLocaleDateString()+" · "+p.id.slice(0,6):"";
  return p.name+suffix+(p.confirmed?"":" · confirm once");
}
function fillPeople(node, list, first, selectedId) {
  const options=list.map(p=>[personLabel(p,list),p.id]);
  const signature=JSON.stringify(options);
  if(node.dataset.options!==signature){
    node.replaceChildren(new Option(first,""),...options.map(([name,id])=>new Option(name,id)));
    node.dataset.options=signature;
  }
  node.value=list.some(p=>p.id===selectedId)?selectedId:"";
}
const choosingCandidate=()=>!person&&!creating&&people.length>0;
function drawPerson() {
  const ready=reusable(), choosing=choosingCandidate();
  $("profilePanel").classList.toggle("ready",ready);
  fillPeople($("person"),people,"Select a candidate",person?.id);
  $("savedCard").hidden=!person;
  $("sourceForm").hidden=ready||choosing;
  $("cancelEdit").hidden=!editing;
  $("editPerson").hidden=!ready;
  $("inspect").hidden=ready||choosing;
  $("savedDetails").open=false;
  $("savedPreview").replaceChildren();
  $("personName").textContent=person?.name||(person?"Unnamed candidate":"");
  $("personSummary").textContent=person?[person.email.join(" · "),person.roles.length+(person.roles.length===1?" role":" roles"),
    person.experience&&person.experience+" of experience"].filter(Boolean).join(" · "):"";
  if(person){
    $("profileState").textContent=editing?"EDITING SAVED PROFILE":ready?"Confirmed":"SAVED SOURCE · CONFIRM ONCE";
    renderResume($("savedPreview"),person.template);
  }
  $("profileStorage").textContent=choosing||ready?"":
    manualMode?"Review and save locally. No resume, job description or API key is needed.":
    "New uploads are saved locally right away. Pasted resumes are saved when you review them.";
  $("reviewOnly").textContent=editing?"Review profile changes":"Review and save profile";
  (ready||choosing?$("savedOptions"):$("reviewLayout")).append($("options"));
  $("approval").hidden=ready||choosing;
  $("generation").hidden=!ready&&profileOnly;
  $("saveOnly").hidden=ready||!profileOnly;
  $("saveNotice").textContent=editing?"Update the saved profile for "+person.name+". Existing jobs keep their original details.":"Save this candidate under the name shown above.";
  if(manualMode&&manualSource)$("saveNotice").textContent+=" The imported text stays local. Saved fields are used for new resumes.";
  if(ready)profile=person;
  count();settings();
}
function setPerson(data,create=false) {
  stopDetection();
  person=data;editing=false;creating=create;profileOnly=false;profile=null;
  $("confirm").checked=false;
  $("resume").value=importText(data);
  fillManual(data,$("resume").value);
  entryMode(!data||Boolean(data.manual));
  $("corrections").value="";
  $("facts").replaceChildren();
  $("sourcePreview").replaceChildren();
  $("detected").textContent=manualSource?(data.name||"Candidate")+" · Select Enter manually to edit the extracted fields.":"";
  drawPerson();
}
async function choosePerson(id,create=false) {
  $("person").value=person?.id||"";
  if(changedCandidate()&&!confirm("Discard unsaved candidate changes? Your job descriptions will stay in the form."))return;
  const data=id?await request("/queue/profiles/"+id):null;
  setPerson(data,create);
}
async function refreshPeople(){
  people=await request("/queue/profiles");
  fillPeople($("person"),people,"Select a candidate",person?.id);
}
$("person").onchange=()=>task(()=>choosePerson($("person").value));
$("newPerson").onclick=()=>task(async()=>{
  initial=false;
  await choosePerson("",true);
});
$("editPerson").onclick=()=>{
  editing=true;profile=null;
  entryMode(true);
  $("detected").textContent="Edit the text or upload an updated resume for this candidate. To add another person, choose New candidate.";
  drawPerson();
  $("manualForm").elements.namedItem("name").focus();
};
$("cancelEdit").onclick=()=>setPerson(person);
$("removePerson").onclick=()=>task(async()=>{
  if(!confirm("Delete the saved profile for "+person.name+" ("+person.id.slice(0,6)+")? Existing jobs keep their source snapshots and exports. This cannot be undone."))return;
  await request("/queue/profiles/"+person.id+"/delete",{revision:person.revision,confirmed:true});
  await refreshPeople();
  setPerson(null);
  await poll();
  return "Candidate profile deleted. Existing resumes are unchanged.";
});
$("goSettings").onclick=()=>$("options").scrollIntoView({block:"start"});
async function storeDraft(source) {
  const data=await request("/queue/profiles/draft",{resume:source});
  await refreshPeople();
  setPerson(data);
  return data;
}
async function reviewSource(only) {
  stopDetection();
  const source=$("resume").value;
  if(!manualMode&&manual.dirty()&&!confirm("Review the imported text instead? This will replace your manual edits."))return;
  const data=manualMode?await request("/candidate/manual",manual.read()):
    person?await request("/candidate",{resume:source}):await storeDraft(source);
  if(!data||reusable())return;
  profileOnly=only;
  drawPerson();present(data);screen("scope");
}
$("reviewOnly").onclick=()=>{
  if(!manualMode||manual.validate())return task(()=>reviewSource(true));
};
async function savePerson(){
  count();
  if($("saveOnly").disabled)throw new Error("Review and confirm the current candidate details first.");
  const body={revision:profile.revision,confirmed:true};
  if(profile.manual){
    body.manual=profile.manual;
    if(manualSource)body.import_source=manualSource;
  }
  else body.resume=profile.source;
  if(person)Object.assign(body,{profile_id:person.id,previous_revision:person.revision});
  const {id}=await request(profile.manual?"/queue/profiles/manual":"/queue/profiles",body);
  const data=await request("/queue/profiles/"+id);
  people=[{id,name:data.name,confirmed:true,used:Date.now()/1000},...people.filter(p=>p.id!==id)];
  setPerson(data);
  screen("inputs");
}
$("saveOnly").onclick=()=>task(async()=>{
  await savePerson();
  return person.name+" is saved.";
});

function count() {
  if(reusable()||choosingCandidate()){
    $("approvalHint").textContent="";
    $("run").disabled=!reusable();
    return;
  }
  const dirty=!manualMode&&$("corrections").value!==$("resume").value;
  const problem=dirty?"Select Update details to review your corrections.":
    !profile?.name?"Add the candidate’s name on its own line at the top of the source.":
    !profile.roles.length?"Add an Experience heading, clients and dates.":"";
  $("approvalHint").textContent=problem;
  $("confirm").disabled=Boolean(problem);
  $("saveOnly").disabled=$("run").disabled=Boolean(problem)||!$("confirm").checked;
}
function fact(list, label, value) {
  const text=Array.isArray(value)?value.join("\n"):value;
  list.append(el("dt",label),el("dd",text||(profile?.manual?"Not provided":"Not detected"),text?"":"missing"));
}
function present(data) {
  if(!data.manual){
    $("resume").value=data.source;
    if(!manual.dirty()&&manualSource!==$("resume").value)fillManual(data,$("resume").value);
    showDetected(data);
  }
  profile=data;
  $("confirm").checked=false;
  $("correct").hidden=Boolean(data.manual);
  $("editFields").hidden=Boolean(data.manual);
  $("back").textContent=data.manual?"Edit details":bulkMode?"Back to jobs":"Back to resume";
  $("corrections").value=data.manual?"":$("resume").value;
  const facts=$("facts"), contact=el("dl","","facts");
  fact(contact,"Name",data.name);
  if(data.manual){
    fact(contact,"Location",data.manual.location);
    if(data.manual.website)fact(contact,"Website",data.manual.website);
  }else if(data.header.length)fact(contact,"Other header details",data.header);
  fact(contact,"Email",data.email);
  fact(contact,"Phone",data.phone);
  fact(contact,"LinkedIn",data.linkedin);
  if(data.manual?.profile)fact(contact,"Profile",data.manual.profile);
  facts.replaceChildren(contact,el("h2","Education and dates"),
    el("p",data.education.join("\n")||(data.manual?"Not provided":"Not detected"),"education"),
    el("h2","Work experience"),
    el("p",data.experience?"Total work experience · "+data.experience:
      "Check each role’s start and end dates to include total experience in the summary. Use Present for a current role.","muted"));
  for(const [i,role] of data.roles.entries()){
    const card=el("section","","roleCard"), fields=el("dl","","facts");
    card.append(el("small","ROLE "+(i+1),"eyebrow"));
    fact(fields,"Client or employer",role.client);
    fact(fields,"Title",data.manual?.roles[i].title||"Astra will choose");
    fact(fields,"Dates",role.dates);
    card.append(fields);
    facts.append(card);
  }
  facts.append(el("p","Check each client, date range and education entry before saving.","muted"));
  if(data.manual?.roles.some(role=>role.title)){
    facts.append(el("p","Your job titles are added locally. The model scores its suggested titles.","muted"));
  }
  renderResume($("sourcePreview"),data.template);
  $("correct").open=!data.name||!data.roles.length;
  count();settings();
}
$("corrections").oninput=()=>{$("confirm").checked=false;count();};
async function refreshSource(){
  stopDetection();
  const source=$("corrections").value;
  const data=await request("/candidate",{resume:source});
  present(data);
}
$("refresh").onclick=()=>task(refreshSource);
$("editFields").onclick=()=>task(async()=>{
  if($("corrections").value!==$("resume").value)await refreshSource();
  await editFields();
  screen("inputs");
  $("manualForm").scrollIntoView({block:"start"});
});
function validateJobs(){
  const items=postings();
  if(!items.length)throw new Error("Add a new job before generating.");
  if(!bulkMode&&items.length!==1)throw new Error("Enter one job description for this resume.");
  for (const [i,p] of items.entries()) {
    if (!clean(p.title) || !p.job || p.job.length>45000 || p.title.length>200 || p.client.length>200) {
      cards()[i].open=true;
      cards()[i].scrollIntoView();
      throw new Error((bulkMode?"Check job "+(i+1)+". ":"")+"Enter a title and a description of up to 45,000 characters. Title and client can each be up to 200 characters.");
    }
  }
}
$("inspect").onclick=()=>{
  if(manualMode&&!manual.validate())return;
  return task(async()=>{
    const empty=postings().every(p=>!p.job&&!p.title&&!p.client);
    if(!empty)validateJobs();
    await reviewSource(empty);
  });
};
$("confirm").onchange=count;
const usd=n=>"$"+n.toFixed(n>0&&n<.01?5:n<1?4:2);
const tierNames={standard:"Standard",fast:"OpenAI Fast",economy:"Economy · 2h",batch:"OpenAI Batch"};
const effortNames={low:"Low",medium:"Medium",high:"High",xhigh:"Extra High"};
function options(processing,effort){
  return {generated:true,keep_details:true,processing,effort,improve:true};
}
function requestSummary(n){
  return n+"–"+(2*n)+" paid requests. Astra makes a second call only for fixable gaps or invalid output.";
}
function settings(){
  const tier=$("processing").value, economy=tier==="economy", fast=tier==="fast";
  $("fastNotice").hidden=!fast;
  $("batchNotice").hidden=!economy;
  const o=options(tier,$("effort").value),n=cards().length;
  $("goSettings").hidden=!n||!reusable();
  $("run").hidden=!n||(!reusable()&&profileOnly);
  $("cost").hidden=!n;
  $("batchSummary").hidden=!bulkMode||!n;
  $("savedOptions").hidden=!n;
  $("counts").textContent=profile?.name?"Candidate · "+profile.name:"Select a candidate to enable generation.";
  $("model").textContent=modelLabel+" · "+effortNames[o.effort];
  $("cost").textContent=requestSummary(n);
  $("batchSummary").textContent=n+(n===1?" posting":" postings")+" · "+tierNames[tier];
  $("run").textContent=(bulkMode?"Submit batch · "+n+(n===1?" resume":" resumes"):"Generate resume")+(fast?" · paid Fast":"");
}
for(const id of ["processing","effort"])$(id).onchange=settings;
$("back").onclick=()=>{message("");screen("inputs");};
$("run").onclick=()=>task(async()=>{
  validateJobs();
  if(!reusable()&&view==="scope")await savePerson();
  if(!reusable()||$("person").value!==person.id)throw new Error("Select or confirm a candidate before generating resumes.");
  const jobs=postings(),active=editor();
  const processing=$("processing").value,effort=$("effort").value;
  const body=bulkMode?{revision:person.revision,postings:jobs,...options(processing,effort)}:
    {revision:person.revision,posting:jobs[0],generated:true,processing,effort};
  const url="/queue/profiles/"+person.id+(bulkMode?"/generate":"/resume");
  const signature=JSON.stringify([url,body]);
  if (active.pending?.signature!==signature) {
    active.pending={signature,id:crypto.randomUUID().replaceAll("-","")};
  }
  const data=await request(url,{...body,request_id:active.pending.id});
  active.pending=null;
  if(body.processing==="fast")$("processing").value="standard";
  $("confirm").checked=false;
  $("postings").replaceChildren();
  active.tracker.submitted(data,jobs,person.name);
  refreshCards();
  submittedRows().firstElementChild?.scrollIntoView({block:"nearest"});
},"Saving locally…");

let dayChoice="", batchChoice="", epoch=0, cycle=0, initial=true, online=false, dirtyLimit=false, polling=false;
let focusJob="", returnJob="";
for(const workspace of [singleEditor,bulkEditor]){
  workspace.tracker=jobTracker({
    request,clock,bulk:workspace===bulkEditor,
    visible:()=>view==="inputs"&&workspace===editor()&&!document.hidden,
    openJob:(batch,id)=>openBoard(batch,id),
    onChange:()=>{
      if(workspace===editor()&&!workspace.tracker.hasJobs()&&!cards().length)addCard();
    }
  });
}
function openBoard(batch="",job="") {
  initial=false;
  focusJob=returnJob=job;
  if(job){
    expanded.clear();
    expanded.add(job);
  }
  $("backToJobs").hidden=!job||!editor().tracker.hasJobs();
  $("backToJobs").textContent=bulkMode?"← Back to batch processing":"← Back to resume";
  batchChoice=batch;dayChoice="";personChoice="";
  $("search").value="";$("stateFilter").value="";
  message("");screen("board");
  if (board && (!job || board.jobs.some(j=>j.id===job))) renderBoard();
  else $("sync").textContent=job?"Loading progress…":"Connecting…";
  poll();
}
$("dashboard").onclick=()=>openBoard();
$("backToJobs").onclick=()=>{
  focusJob="";
  message("");
  screen("inputs");
  const row=Array.from(submittedRows().children).find(entry=>entry.dataset.id===returnJob);
  if(row)row.querySelector("button").focus();
  (row||submittedRows()).scrollIntoView({block:"nearest"});
};
const jobTools=document.querySelector("#jobPanel .importTools");
function setEditor(bulk){
  if(bulk!==bulkMode){
    // Keep the actual inputs so custom titles, open cards and pending request IDs survive navigation.
    Object.assign(editor(),{drafts:cards(),tier:$("processing").value,effort:$("effort").value,
      candidate:person?.id||""});
    bulkMode=bulk;
    $("postings").replaceChildren(...editor().drafts);
    editor().drafts=[];
    if(bulk)$("processing").prepend(new Option("Economy · 2-hour background","economy"));
    else $("processing").querySelector('[value="economy"]')?.remove();
    $("processing").value=editor().tier;
    $("effort").value=editor().effort;
  }
  $("inputs").dataset.mode=bulk?"bulk":"single";
  $("editorStep").textContent=bulk?"01 / MULTIPLE RESUMES":"01 / NEW RESUME";
  $("editorTitle").textContent=bulk?"Batch processing":"Generate a resume";
  $("editorIntro").textContent=bulk?
    "Create up to 60 resumes for one candidate. Add jobs individually or import a list.":
    "Choose a candidate and add a job description. Follow progress and see the score here.";
  $("settingsTitle").textContent=bulk?"Batch settings":"Generation settings";
  $("singleProgress").hidden=bulk;
  $("bulkProgress").hidden=!bulk;
  $("addJob").hidden=$("importCSV").hidden=$("csvTemplate").hidden=jobTools.hidden=!bulk;
  $("jobFiles").multiple=bulk;
  $("uploadJobs").textContent=bulk?"Upload job files":"Upload job file";
  if(bulk)jobTools.prepend($("uploadJobs"));
  else $("jobPanel").querySelector(".bar").append($("uploadJobs"));
  refreshCards();
}
function openEditor(bulk){
  return task(async()=>{
    initial=false;
    await refreshPeople();
    const next=bulk?bulkEditor:singleEditor;
    const id=next!==editor()&&next.candidate!==undefined?next.candidate:person?.id;
    let data;
    if(!changedCandidate()&&!editing&&(reusable()||id!==person?.id)){
      data=id&&people.some(p=>p.id===id)?await request("/queue/profiles/"+id):null;
    }
    setEditor(bulk);
    if(data!==undefined)setPerson(data);
    else drawPerson();
    if(!cards().length)addCard();
    screen("inputs");
  });
}
$("new").onclick=$("addResume").onclick=()=>openEditor(false);
$("bulk").onclick=()=>openEditor(true);
function issue(j) {return Boolean(j.warning)||["failed","interrupted"].includes(j.state);}
function covered(f) {
  return Boolean(f&&f.required&&f.shown===f.required&&!f.unchecked);
}
function needsCheck(f) {
  return Boolean(f&&(!covered(f)||f.screening||f.gaps));
}
function fitText(f) {
  const parts=[f.required?f.shown+"/"+f.required+" required items supported":"No explicit minimums identified"];
  if(f.gaps)parts.push(f.gaps+(f.gaps===1?" core gap":" core gaps"));
  if(f.screening)parts.push(f.screening+(f.screening===1?" screening check":" screening checks"));
  if(f.unchecked)parts.push(f.unchecked+(f.unchecked===1?" unverified citation":" unverified citations"));
  return parts.join("  ·  ");
}
function personJobs(){return (board?.jobs||[]).filter(j=>!personChoice||j.profile_id===personChoice);}
function dayJobs() {return personJobs().filter(j=>!dayChoice||j.day===dayChoice);}
function batchJobs() {
  if(batchChoice==="individual")return dayJobs().filter(j=>!j.bulk);
  return dayJobs().filter(j=>!batchChoice||j.batch===batchChoice);
}
function visibleJobs() {
  const q=$("search").value.trim().toLowerCase(), filter=$("stateFilter").value;
  return batchJobs().filter(j=>(!filter||j.state===filter)&&
    [j.stem,j.title,j.client,j.hybrid?"Sol + Astra":j.model].join(" ").toLowerCase().includes(q));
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
  if(verb==="retry"){
    const settings=[effortNames[j.effort],tierNames[j.processing]].filter(Boolean).join(" · ");
    const paid=j.processing==="fast"?" Paid Fast uses twice the Standard token rates.":"";
    if(!confirm("Retry with the same settings ("+settings+")? This starts a new billable attempt."+paid+
                " Choose Rerun to change processing or reasoning."))return;
  }
  await request("/queue/jobs/"+j.id+"/"+verb,{});
  await poll();
}
function hasResumeDraft(){
  const rows=bulkMode?singleEditor.drafts:cards();
  return rows.some(row=>Array.from(row.querySelectorAll("input,textarea")).some(field=>field.value.trim()));
}
async function reuse(j){
  const data=await request("/queue/jobs/"+j.id);
  if ((changedCandidate()||hasResumeDraft()) &&
      !confirm("Replace the current input form with this job’s saved details?")) return;
  await refreshPeople();
  const linked=people.some(p=>p.id===j.profile_id)?await request("/queue/profiles/"+j.profile_id):null;
  setEditor(false);
  if(linked&&linked.source===data.common.resume)setPerson(linked);
  else{
    setPerson(null,true);
    if(data.common.manual)manual.reset(data.common.manual);
    else{
      entryMode(false);
      $("resume").value=data.common.resume;
      $("resume").oninput();
    }
    drawPerson();
  }
  $("postings").replaceChildren();addCard();
  $("processing").value="standard";$("effort").value="low";
  settings();screen("inputs");
}
function checks(fit,j){
  $("checkJob").textContent=j?j.stem:"Illustrative example";
  $("checkCounts").textContent=fitText(fit.counts);
  const list=$("checkList");
  list.replaceChildren();
  const labels={shown:"Evidence found",partial:"Partial evidence",missing:"No evidence found",check:"Check citation",confirm:"Confirm separately"};
  const groups={screening:"Application screening",required:"Required qualifications",duty:"Core responsibilities",preferred:"Preferred qualifications"};
  for(const [kind,title] of Object.entries(groups)){
    const items=fit.items.filter(i=>i.kind===kind).sort((a,b)=>(a.status==="shown")-(b.status==="shown"));
    if(!items.length)continue;
    list.append(el("h3",title));
    for(const i of items){
      const card=el("section","","criterion");
      card.append(el("strong",i.need),el("span",labels[i.status],i.status==="shown"?"goalMet":"goalMiss"),
        el("p",i.posting?"Posting · “"+i.posting+"”":"Could not locate this in the posting. Check it manually."));
      if(i.source&&i.source!==i.evidence)card.append(el("p","Source · “"+i.source+"”"));
      if(i.evidence)card.append(el("p","Saved resume · “"+i.evidence+"”"));
      if(i.status!=="shown"&&i.next_step)card.append(el("p",i.next_step,"nextStep"));
      list.append(card);
    }
  }
  if(!fit.items.length)list.append(el("p","No criteria were identified. Check the full posting manually.","warn"));
  if(fit.plan){
    const plan=el("details");
    plan.append(el("summary","View Sol’s initial plan"),el("p","Astra received the source and planning guidance. The reviewer assessed the draft separately."));
    if(fit.plan.discarded)plan.append(el("small","Filtered entries with unverifiable details · "+fit.plan.discarded));
    if(!fit.plan.items.length)plan.append(el("p","No planning entries could be traced to the posting."));
    for(const i of fit.plan.items){
      const card=el("section","","criterion");
      card.append(el("strong",i.need),el("span",labels[i.support]),el("p","Posting · “"+i.posting+"”"));
      if(i.keywords.length)card.append(el("p",i.keywords.join(" · ")));
      for(const source of i.sources)card.append(el("p","Source block starting on line "+(source.block+1)+" · “"+source.quote+"”"));
      if(i.targets.length)card.append(el("small","Suggested edits at source lines "+i.targets.map(id=>id+1).join(", ")));
      if(i.action)card.append(el("p",i.action,"nextStep"));
      plan.append(card);
    }
    list.append(plan);
  }
  $("checks").showModal();
  $("checks").scrollTop=0;
}
$("closeChecks").onclick=()=>$("checks").close();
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
  const notice=$("deleteActive");
  notice.hidden=!["queued","running"].includes(j.state);
  notice.textContent=j.processing==="batch"?
    "Other jobs in this batch will continue. If this is the last pending job, Astra requests cancellation of any submitted batch. Submitted work may still be billed.":
    "Astra removes queued work and stops local generation if it has started. Submitted work may still be billed.";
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
  message("Job and any saved exports deleted.");
});

for(const [dest,source] of [["rerunEffort","effort"],["rerunProcessing","processing"]]){
  $(dest).replaceChildren(...Array.from($(source).options,o=>o.cloneNode(true)));
  $(dest).onchange=updateRerun;
}
function rerunOptions(){
  return options($("rerunProcessing").value,$("rerunEffort").value);
}
function updateRerun(){
  const o=rerunOptions(), fast=o.processing==="fast";
  $("rerunFastNotice").hidden=!fast;
  $("startRerun").textContent=fast?"Generate resume · paid Fast":"Generate resume";
  $("rerunCost").textContent=requestSummary(1);
}
const rerunLabel=j=>j.keep_details?"Rerun":"Choose candidate";
function askRerun(j){
  if(!j.keep_details)return task(async()=>{
    if((changedCandidate()||hasResumeDraft())&&
       !confirm("Replace the current form with this job posting and choose a candidate?"))return;
    const data=await request("/queue/jobs/"+j.id);
    await refreshPeople();
    setEditor(false);
    setPerson(null);
    $("postings").replaceChildren();
    addCard(data);
    $("processing").value="standard";$("effort").value="low";
    settings();screen("inputs");
  });
  versionJob=j;
  $("rerunName").textContent=describe(j);
  $("rerunEffort").value="low";
  $("rerunProcessing").value="standard";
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
  openBoard("",data.job_id);
});
$("rerunResult").onclick=()=>askRerun(saved);
$("deleteResult").onclick=()=>askDelete(saved);
function elapsedLabel(start,end){
  const label=el("span",clock((end??serverTime())-start));
  if(end==null)label.dataset.since=start;
  return label;
}
function compareRerun(j,previous){
  const panel=el("div","","stageTimes");
  panel.append(el("strong","Same posting · compare versions"));
  for(const [label,v] of [["Previous",previous],["Current",j]]){
    const row=el("div"),link=el("a",label);
    link.href="/assets/view.html#"+v.id;link.target="_blank";link.rel="noopener";
    row.append(link,document.createTextNode(" · "+(v.hybrid?"Sol + Astra":v.model)+" · "+duration(v)+
      " · "+(v.usd==null?"Cost unavailable":"Est. "+usd(v.usd))+" · Internal score "+v.score));
    panel.append(row);
  }
  panel.append(el("small","Review both resumes against the posting. Different models can score the same text differently."));
  return panel;
}
function timingDetails(j){
  const panel=el("div","","stageTimes");
  panel.append(el("strong","Time by step · minutes and seconds"));
  const wait=el("div","Waiting in queue · ");
  wait.append(elapsedLabel(j.queued_at||j.created,j.started||j.ended));
  panel.append(wait);
  if(!j.timings?.length){
    if(j.processing==="batch")panel.append(el("small","OpenAI schedules this batch remotely."));
    else if(j.events.length)panel.append(el("small","See the recorded milestones below for this earlier job."));
    return panel;
  }
  j.timings.forEach((t,i)=>{
    const line=el("div",(i+1)+". "+t.title+" · ");
    line.append(elapsedLabel(t.started,t.ended||j.ended));
    panel.append(line);
    const facts=[];
    if(t.score!=null)facts.push("Self-score "+t.score+"/100");
    else if("score" in t)facts.push("No separate score");
    if(t.saved)facts.push("Saved draft");
    if(t.model)facts.push(t.model+" · "+(effortNames[t.effort]||""));
    if(t.usd!=null)facts.push("Est. "+usd(t.usd));
    if(t.first_text!=null)facts.push("First text after "+clock(t.first_text-t.started));
    if(t.output!=null)facts.push(t.output.toLocaleString()+" output tokens");
    if(t.reasoning!=null)facts.push(t.reasoning.toLocaleString()+" reasoning tokens included");
    if(t.tier)facts.push("Processed on "+(tierNames[t.tier]||t.tier));
    if(facts.length)panel.append(el("small",facts.join(" · ")));
  });
  return panel;
}
function jobCard(j) {
  const card=el("article","","jobRow");
  const main=el("div","","jobMain");
  const identity=el("div");
  identity.append(el("strong",j.title),el("small",j.client||"No client specified","clientName"));
  if(j.duplicate)identity.append(el("small","Repeat posting · new resume"));
  const status=el("div","","jobState");
  const state={queued:"Queued",running:"Running",done:"Completed",
    interrupted:"Interrupted",failed:"Failed",cancelled:"Cancelled"}[j.state];
  status.append(el("span",state,"pill "+(issue(j)?"issue":j.state)),el("span",j.phase,"phase"));
  if(j.keep_details&&j.state==="failed"&&j.phase?.includes("A generated field was empty, invalid or contained contact information.")){
    status.append(el("small","This older run did not save the rejected text or field name. Rerun starts a new paid attempt with Low reasoning by default."));
  }
  if(j.deadline&&(j.state==="queued"||j.state==="running")){
    status.append(el("small","Deadline "+new Date(j.deadline*1000).toLocaleTimeString()));
  }
  if(j.state==="running"){
    const active=j.timings?.at(-1);
    if(active&&!active.ended&&!(j.processing==="economy"&&j.calls===1)){
      const stage=el("small",active.first_text?"Receiving text · ":"Waiting for first text · ");
      stage.append(elapsedLabel(active.started,null));status.append(stage);
    }
    const p=el("progress");p.setAttribute("aria-label",j.phase);status.append(p);
    status.append(el("small",[j.calls?"Call "+j.calls+" of up to "+j.maximum:"",j.detail,
      j.characters?j.characters.toLocaleString()+" characters":""].filter(Boolean).join(" · ")));
  }
  if(j.fit)status.append(el("small",fitText(j.fit),needsCheck(j.fit)?"goalMiss":"goalMet"));
  else if(j.simulation&&j.state==="done")status.append(el("small",j.score==null?"Unscored resume":j.target_met?"All three internal scores reached 100":"Below the 100 target",j.target_met?"goalMet":"goalMiss"));
  else if(j.target_met!=null)status.append(el("small",j.target_met?"All three scores reached 99+":"Below the 99+ target",j.target_met?"goalMet":"goalMiss"));
  if(j.scores)status.append(el("small",Object.entries(j.scores).map(([name,value])=>name+" "+value).join(" · ")));
  if(j.previous_id)identity.append(el("small",j.fit||j.previous_score==null||j.simulation?"Rerun":"Rerun · previous version scored "+j.previous_score));
  if((j.simulation||j.changed===false)&&j.reason&&!j.warning?.includes(j.reason))status.append(el("small",j.reason));
  if(j.warning) status.append(el("small",j.warning,"warningText"));
  const timing=el("div","","jobTime");
  const t=el("strong",duration(j));t.dataset.timer=j.id;
  timing.append(t,el("small",j.score==null?(j.state==="queued"?"Waiting":"Elapsed"):
    j.generated?"Self-score "+j.score+"/100":"Internal "+j.before+" → "+j.score));
  timing.append(el("small",j.usd==null?"Cost pending or unavailable":"Est. "+usd(j.usd)));
  const models=j.hybrid?"Sol High + Astra Extra High":j.model+(j.effort?" · "+effortNames[j.effort]:"");
  identity.append(el("small",j.day+" · "+models+" · "+tierNames[j.processing]));
  if(j.remote_id) identity.append(el("small",j.remote_id));
  const actions=el("div","","tools actionsRow");
  if(j.state==="done"){
    const link=el("a","Open resume","openResume");
    link.href="/assets/view.html#"+j.id;link.target="_blank";link.rel="noopener";
    actions.append(link,button("Review",()=>task(()=>review(j))));
    if(j.fit)actions.append(button("Check requirements",()=>task(async()=>{
      const data=await request("/queue/jobs/"+j.id);
      checks(data.result.fit,j);
    })));
    actions.append(button(rerunLabel(j),()=>askRerun(j)));
    if(j.formats.includes("docx")) actions.append(button("Word",()=>task(()=>getFile(j,"docx"))));
  }else if(j.state==="queued"||j.state==="running"){
    if(j.phase!=="Saving files"&&!j.cancelling) {
      const remote=Boolean(j.group);
      actions.append(button(remote?"Cancel whole batch":"Cancel",()=>task(()=>action(j,remote?"cancel-batch":"cancel"))));
    }
  }else{
    actions.append(button(rerunLabel(j),()=>askRerun(j)));
    if(j.generated&&j.keep_details&&j.processing!=="batch")actions.append(button("Retry same settings",()=>task(()=>action(j,"retry"))));
  }
  actions.append(button("Delete",()=>askDelete(j),"danger"));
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
    const priorJob=j.previous_id&&board.jobs.find(v=>v.id===j.previous_id);
    if(priorJob&&!j.simulation&&j.state==="done"&&(j.hybrid||priorJob.hybrid))detail.append(compareRerun(j,priorJob));
    detail.append(timingDetails(j));
    const buttons=el("div","","tools");
    for(const fmt of j.formats) buttons.append(button(formatNames[fmt],()=>task(()=>getFile(j,fmt))));
    if(!j.generated||j.keep_details)buttons.append(button("Reuse fixed details",()=>task(()=>reuse(j))));
    detail.append(buttons);
    let previous=j.started||j.created;
    for(const [time,title] of j.events){
      detail.append(el("div",new Date(time*1000).toLocaleTimeString()+" · "+title+" (+"+clock(time-previous)+")","muted"));
      previous=time;
    }
    card.append(detail);
  }
  return card;
}
function renderBoard() {
  if(!board)return;
  if(!board.profiles.some(p=>p.id===personChoice))personChoice="";
  fillPeople($("personFilter"),board.profiles,"All candidates",personChoice);
  const days=[...new Set(personJobs().map(j=>j.day))].sort().reverse();
  if(dayChoice&&!days.includes(dayChoice))dayChoice="";
  if($("dayFilter").dataset.options!==JSON.stringify(days)){
    $("dayFilter").replaceChildren(new Option("All dates",""),...days.map(day=>new Option(day,day)));
    $("dayFilter").dataset.options=JSON.stringify(days);
  }
  $("dayFilter").value=dayChoice;
  const batches=new Map();
  for(const j of dayJobs()){
    if(!j.bulk)continue;
    if(!batches.has(j.batch))batches.set(j.batch,{created:j.created,size:0});
    batches.get(j.batch).size++;
  }
  $("groupFilter").hidden=!batches.size;
  if(!batches.size||batchChoice!=="individual"&&!batches.has(batchChoice))batchChoice="";
  const choices=JSON.stringify([...batches]);
  if($("batchFilter").dataset.options!==choices){
    const groups=Array.from(batches,([id,{created,size}])=>{
      const date=new Date(created*1000).toLocaleString(undefined,{month:"short",day:"numeric",hour:"numeric",minute:"2-digit",second:"2-digit"});
      return new Option("Batch · "+date+" · "+size+(size===1?" resume":" resumes"),id);
    });
    $("batchFilter").replaceChildren(new Option("All resumes",""),new Option("Individual resumes","individual"),...groups);
    $("batchFilter").dataset.options=choices;
  }
  $("batchFilter").value=batchChoice;
  const group=batchJobs(), visible=visibleJobs();
  const count=state=>group.filter(j=>j.state===state).length;
  const finished=group.length-count("running")-count("queued");
  const active=board.jobs.filter(j=>["queued","running"].includes(j.state)).length;
  const metrics=[["Total",group.length,""],["Queued",count("queued"),"queued"],["Running",count("running"),"running"],
    ["Completed",count("done"),"done"],["Failed",count("failed"),"failed"]];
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
  $("workerNote").textContent="Up to "+board.parallel+" Standard or Fast jobs run at once. Economy runs separately. Pausing holds new starts and keeps existing deadlines.";
  $("pause").textContent=board.pause?"Resume queue":"Pause queue";
  if(board.pause&&$("pauseReason").hidden)$("queueSettings").open=true;
  $("pauseReason").textContent=board.pause;$("pauseReason").hidden=!board.pause;
  const ready=zipJobs();
  $("zip").textContent="Download ZIP ("+ready.length+")";
  $("zip").disabled=!ready.length||ready.length>60;
  $("zipHint").hidden=ready.length<=60;
  $("zipHint").textContent="Narrow the search to at most 60 completed resumes.";
  $("zip").title="Download matching completed resumes in the selected format";
  const list=$("jobList");
  const existing=new Map(Array.from(list.children).map(c=>[c.dataset.id,c]));
  if(!visible.length){
    list.replaceChildren(el("p",board.jobs.length?"No resumes match these filters.":"No resumes yet. Select New resume to get started."));
    return;
  }
  const available=new Set(board.jobs.map(j=>j.id));
  visible.forEach((j,i)=>{
    const signature=JSON.stringify([j,expanded.has(j.id),available.has(j.previous_id)]);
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
  if(focusJob){
    const target=Array.from(list.children).find(card=>card.dataset.id===focusJob);
    if(target){
      focusJob="";
      target.tabIndex=-1;
      target.focus({preventScroll:true});
      target.scrollIntoView({block:"start"});
    }
  }
}
async function poll(){
  const id=++cycle;
  polling=true;
  try{
    const data=await request("/queue");
    if(id!==cycle)return;
    board=data;epoch=performance.now();online=true;
    if(view==="board")renderBoard();
  }catch{
    if(id!==cycle)return;
    online=false;
    $("sync").textContent="Disconnected. Check the local server. Reconnecting…";
  } finally { if(id===cycle)polling=false; }
}
$("personFilter").onchange=()=>{personChoice=$("personFilter").value;dayChoice=batchChoice="";renderBoard();};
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
  for(const node of document.querySelectorAll("[data-since]")){
    node.textContent=clock(serverTime()-Number(node.dataset.since));
  }
  for(const node of document.querySelectorAll("[data-timer]")){
    const j=index.get(node.dataset.timer);if(j)node.textContent=duration(j);
  }
},1000);
document.addEventListener("visibilitychange",()=>{
  if(!document.hidden&&view==="board")poll();
  if(!document.hidden&&view==="inputs")editor().tracker.sync();
});
setEditor(false);
if(!editor().tracker.hasJobs())addCard();
cardsReady=true;refreshCards();drawPerson();
request("/settings").then(s=>{
  $("key").hidden=s.configured;
  modelLabel=s.model.replace(/^gpt-/,"GPT-").replace(/-astra$/," Astra");
  settings();
}).catch(e=>message(e.message));
request("/queue/profiles").then(list=>{
  if(!initial||view!=="inputs"||busy)return;
  initial=false;
  people=list;
  if(!person&&changedCandidate())creating=true;
  drawPerson();
}).catch(e=>message(e.message));
editor().tracker.sync();

$("demo").onclick=()=>task(async()=>show(await request("/demo"),null));
$("again").onclick=()=>{
  if(example)return screen("inputs");
  message("");screen("board");renderBoard();poll();
};
function renderScores(data){
  const host=$("scores");
  host.replaceChildren();
  if(data.after==null){host.textContent="No verified scores are available for this draft.";return;}
  host.className=data.score_stages?"":"scores";
  if(data.generated&&Object.keys(data.score_stages).length===2){
    host.className="scores";
    for(const [label,value] of Object.entries({...data.scores,Overall:data.after})){
      const box=el("div",label,"score");box.append(el("b",value));host.append(box);
    }
    return;
  }
  if(!data.score_stages){
    // Older results and the other workflows only stored the two overall scores and final breakdown.
    for(const [label,value] of [["Source → result",data.before+" → "+data.after],...Object.entries(data.scores)]){
      const box=el("div",label,"score");box.append(el("b",value));host.append(box);
    }
    return;
  }
  const table=el("table","","scoreTable"), header=table.createTHead().insertRow();
  table.setAttribute("aria-label","Internal scores by version, out of 100");
  for(const label of ["Score",...Object.keys(data.score_stages)]){
    const th=el("th",label);th.scope="col";header.append(th);
  }
  const body=table.createTBody();
  for(const axis of ["Machine","Recruiter","Engineering","Overall"]){
    const row=body.insertRow(), th=el("th",axis);th.scope="row";row.append(th);
    for(const scores of Object.values(data.score_stages)){
      row.insertCell().textContent=axis==="Overall"?Math.min(...Object.values(scores)):scores[axis];
    }
  }
  host.append(table);
}
function show(data,j){
  result=data;saved=j;example=!j;
  $("rerunResult").hidden=$("deleteResult").hidden=!j;
  if(j)$("rerunResult").textContent=rerunLabel(j);
  $("resultTitle").textContent=j?j.title+(j.client?" · "+j.client:""):"Resume review";
  $("timing").textContent=j?(j.hybrid?"Astra first draft · Sol review · ":"")+usage(j)+" · "+j.stem:"";
  $("again").textContent=j?"Back to dashboard":"Back to inputs";
  const passed=["Machine","Recruiter","Engineering"].every(k=>data.scores[k]>=(data.simulation?100:99));
  $("diagnostics").querySelector("summary").textContent=data.generated?"Astra self-assessment":"Internal scores";
  $("testReport").hidden=!data.simulation;
  $("testReport").open=false;
  $("testText").textContent=data.simulation?data.report:"";
  $("kind").textContent=example?"OFFLINE EXAMPLE":"RESUME REVIEW";
  $("diagnostics").open=true;
  $("checkResult").hidden=!data.fit;
  $("checkResult").onclick=()=>checks(data.fit,j);
  if(data.simulation){
    $("goal").className=passed?"goalMet":"goalMiss";
    $("goal").textContent=data.after==null?"Unscored resume":data.status+" · "+data.after+"/100 · See the score report for details.";
  }else if(data.fit){
    $("goal").className=needsCheck(data.fit.counts)?"goalMiss":"goalMet";
    $("goal").textContent=fitText(data.fit.counts);
  }else{
    $("goal").className=passed?"goalMet":"goalMiss";
    $("goal").textContent=passed?"Target met on all three scores.":"Below target. Each score needs to reach 99 or higher.";
    if(j?.previous_id)$("goal").textContent+=" Previous version scored "+j.previous_score+". Different runs can grade differently.";
  }
  $("stop").textContent=j?.warning?.includes(data.stop)?j.warning:[data.stop,j?.warning].filter(Boolean).join(" ");
  renderScores(data);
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
