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
let person=null, people=[], editing=false, profileOnly=false, personChoice="";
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
  if(person?.confirmed&&!editing)settings();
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
  const source=await read($("resumeFile").files[0]);
  if(editing){
    $("resume").value=source;
    $("resume").oninput();
  }else await storeDraft(source);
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
const reusable = () => Boolean(person?.confirmed && !editing);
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
function scopeText(data) {
  const editable=["client responsibilities"], missing=[];
  for(const [kind,name] of [["summary","professional summary"],["skills","technical skills"]]){
    (data.overview.includes(kind)?editable:missing).push(name);
  }
  return "Eligible for tailoring · "+editable.join(", ")+". "+
    (missing.length?"No editable "+missing.join(" or ")+" detected. Put each heading on its own line above the text.":"");
}
function drawPerson() {
  const ready=reusable();
  fillPeople($("person"),people,"New candidate",person?.id);
  $("savedCard").hidden=!person;
  $("sourceForm").hidden=ready;
  $("cancelEdit").hidden=!editing;
  $("editPerson").hidden=!ready;
  $("inspect").hidden=ready;
  $("goSettings").hidden=!ready;
  $("savedDetails").open=false;
  $("savedPreview").replaceChildren();
  $("personName").textContent=person?.name||(person?"Unnamed candidate":"");
  $("personSummary").textContent=person?[person.email.join(" · "),person.roles.length+" roles · "+person.count+" responsibility lines"].filter(Boolean).join("\n"):"";
  if(person){
    $("profileState").textContent=editing?"EDITING SAVED PROFILE":ready?"CONFIRMED · READY TO REUSE":"SAVED SOURCE · CONFIRM ONCE";
    renderResume($("savedPreview"),person.template);
  }
  $("profileStorage").textContent=ready?"This original source will be used for every new job. Edit it when the candidate’s details change.":
    "New uploads are saved locally right away. Pasted resumes are saved when you review them. No job description or API key is needed.";
  $("reviewOnly").textContent=editing?"Review profile changes":"Review and save profile";
  (ready?$("savedOptions"):$("reviewLayout")).append($("options"));
  $("approval").hidden=ready;
  $("generation").hidden=$("generationPrivacy").hidden=!ready&&profileOnly;
  $("saveOnly").hidden=ready||!profileOnly;
  $("run").hidden=!ready&&profileOnly;
  $("saveNotice").textContent=editing?"Update the saved profile for "+person.name+". Existing jobs keep their original details.":"Save this candidate under the name shown above.";
  if(ready){
    profile=person;
    $("counts").textContent="Using "+person.name+". "+scopeText(person);
  }
  count();settings();
}
function setPerson(data) {
  $("evidenceTips").hidden=true;
  clearTimeout(detectTimer);
  person=data;editing=false;profileOnly=false;profile=null;
  $("confirm").checked=false;
  $("resume").value=data?.source||"";
  $("corrections").value="";
  $("facts").replaceChildren();
  $("sourcePreview").replaceChildren();
  $("detected").textContent=data?(data.name||"Candidate")+" · Source saved. Review the details and confirm once.":"Upload or paste a source resume.";
  drawPerson();
}
async function choosePerson(id,ask=true) {
  $("person").value=person?.id||"";
  if(ask&&$("resume").value!==(person?.source||"")&&!confirm("Discard unsaved source changes and switch candidates? Your job descriptions will stay in the form."))return;
  const data=id?await request("/queue/profiles/"+id):null;
  setPerson(data);
}
async function refreshPeople(){
  people=await request("/queue/profiles");
  fillPeople($("person"),people,"New candidate",person?.id);
}
$("person").onchange=()=>task(()=>choosePerson($("person").value));
$("newPerson").onclick=()=>task(()=>choosePerson(""));
$("editPerson").onclick=()=>{
  editing=true;profile=null;
  $("detected").textContent="Edit the text or upload an updated resume for this candidate. To add another person, choose New candidate.";
  drawPerson();$("resume").focus();
};
$("cancelEdit").onclick=()=>setPerson(person);
$("removePerson").onclick=()=>task(async()=>{
  if(!confirm("Delete the saved profile for "+person.name+" ("+person.id.slice(0,6)+")? Existing jobs keep their source snapshots and exports. This cannot be undone."))return;
  await request("/queue/profiles/"+person.id+"/delete",{revision:person.revision,confirmed:true});
  setPerson(null);
  await refreshPeople();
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
  const source=$("resume").value;
  const data=person?await request("/candidate",{resume:source}):await storeDraft(source);
  if(reusable())return;
  profileOnly=only;
  drawPerson();present(data);screen("scope");
}
$("reviewOnly").onclick=()=>task(()=>reviewSource(true));
async function savePerson(){
  count();
  if($("saveOnly").disabled)throw new Error("Review and confirm the current candidate details first.");
  const body={resume:profile.source,revision:profile.revision,confirmed:true};
  if(person)Object.assign(body,{profile_id:person.id,previous_revision:person.revision});
  const {id}=await request("/queue/profiles",body);
  const data={...profile,id,confirmed:true};
  people=[{id,name:data.name,confirmed:true,used:Date.now()/1000},...people.filter(p=>p.id!==id)];
  setPerson(data);
  screen("inputs");
}
$("saveOnly").onclick=()=>task(async()=>{
  await savePerson();
  return person.name+" is saved. Add job descriptions whenever you are ready.";
});

function count() {
  if(reusable()){
    $("approvalHint").textContent="";
    $("run").disabled=false;
    return;
  }
  const dirty=$("corrections").value!==$("resume").value;
  const problem=dirty?"Select Update details to review your corrections.":
    !profile?.name?"Add the candidate’s name on its own line at the top of the source.":
    !profile.count?"No responsibilities detected. Check the Experience heading and add bullets under each role.":"";
  $("approvalHint").textContent=problem;
  $("confirm").disabled=Boolean(problem);
  $("saveOnly").disabled=$("run").disabled=Boolean(problem)||!$("confirm").checked;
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
  $("counts").textContent=data.roles.length+" roles found · "+data.count+" responsibility lines. "+scopeText(data);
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
function validateJobs(){
  const items=postings();
  for (const [i,p] of items.entries()) {
    if (!clean(p.title) || !p.job || p.job.length>45000 || p.title.length>200 || p.client.length>200) {
      cards()[i].open=true;
      cards()[i].scrollIntoView();
      throw new Error("Check job "+(i+1)+". Enter a title and a description of up to 45,000 characters. Title and client can each be up to 200 characters.");
    }
  }
}
$("inspect").onclick=()=>task(async()=>{
  const empty=postings().every(p=>!p.job&&!p.title&&!p.client);
  if(!empty)validateJobs();
  await reviewSource(empty);
});
$("confirm").onchange=count;
let rates={};
const usd=n=>"$"+n.toFixed(n>0&&n<.01?5:n<1?4:2);
const tierNames={standard:"Standard",fast:"OpenAI Fast",batch:"OpenAI Batch"};
const effortNames={low:"Low",medium:"Medium",high:"High",xhigh:"Extra High"};
const rateFactor={standard:1,fast:2,batch:0.5};
const testNotice="Fictional grading exercise only. Astra writes new responsibilities, summary and skills from the posting. It can invent projects, tools and metrics and standardize recognized engineering titles. Contact details, Profile, clients, dates and education stay fixed. Test files are separate. Do not submit them.";
const testHint="Each round writes and grades automatically. No evidence questions. Astra saves the best generated draft, stopping at 100 on all three scores, an unfixable gap or your round limit.";
function workflowOptions(mode,fixes,rounds){
  const hybrid=mode==="hybrid",match=hybrid||mode==="match";
  return {hybrid,match,simulation:mode==="simulation",single:mode==="single",refine:match&&fixes,rounds:Number(rounds)};
}
function maxCalls(o){
  if(o.simulation)return 2*o.rounds;
  if(o.single)return 1;
  if(!o.match)return 1+2*o.rounds;
  return 2+Number(o.hybrid)+Number(o.refine);
}
function hybridHint(refine){
  return "Sol High maps requirements to client evidence. Astra Extra High writes the draft. Sol High independently reviews and scores it."+
    (refine?" If Sol proposes usable corrections, a fourth request verifies and rescores them.":" Three requests, with no correction round.");
}
function setWriter(model,effort,hybrid,simulation=false){
  for(const [field,value] of [[model,"gpt-6.2-astra"],[effort,"xhigh"]]){
    const lock=hybrid||(simulation&&field===model);
    if(lock&&!field.disabled){field.dataset.previous=field.value;field.value=value;}
    if(!lock&&field.disabled)field.value=field.dataset.previous;
    field.disabled=lock;
  }
}
function hybridCost(per,n,refine,factor){
  const base=n*factor*(per("gpt-6.2-astra")+2*per("gpt-6.2-sol"));
  return usd(base)+(refine?"–"+usd(base+n*factor*per("gpt-6.2-sol")):"");
}
function priceCell(value){
  const cell=el("td");
  value.split("–").forEach((part,i)=>cell.append(el("span",(i?"to ":"")+part)));
  return cell;
}
function priceExample(n,options) {
  const {single,hybrid,refine}=options,calls=n*maxCalls(options);
  const input=Number($("inputCount").value),output=Number($("outputCount").value);
  const model=$("modelChoice").value,tier=$("processing").value;
  $("comparison").replaceChildren();
  if(!rates[model]||!$("inputCount").checkValidity()||!$("outputCount").checkValidity()){
    $("illustration").textContent="Cost example unavailable";
    $("assumptions").textContent="";
    return;
  }
  const per=m=>(input*rates[m][0]+output*rates[m][2])/1000000;
  const total=hybrid?hybridCost(per,n,refine,rateFactor[tier]):usd(per(model)*calls*rateFactor[tier]);
  $("illustration").textContent=total+" "+tierNames[tier]+" example for "+n+(n===1?" posting":" postings");
  $("assumptions").textContent="Assumes "+input.toLocaleString()+" input and "+output.toLocaleString()+
    " output tokens per request"+(hybrid?", with one Astra request and "+(refine?"two or three":"two")+" Sol requests per posting.":single?".":", using all "+calls+" calls.")+
    " Actual charges vary. This is not a spending limit.";
  if(hybrid){
    const tr=el("tr");
    tr.append(el("td","Sol + Astra"),priceCell(hybridCost(per,n,refine,1)),priceCell(hybridCost(per,n,refine,2)),el("td","—"));
    $("comparison").append(tr);
  }
  const soloCalls=hybrid?calls-n:calls;
  for(const m of Object.keys(rates)){
    if(options.simulation&&m!==model)continue;
    const tr=el("tr");
    const name=m.split("-").at(-1);
    const solo=factor=>(hybrid&&refine?usd(per(m)*2*n*factor)+"–":"")+usd(per(m)*soloCalls*factor);
    tr.append(el("td",name[0].toUpperCase()+name.slice(1)),priceCell(solo(1)),priceCell(solo(2)),priceCell(options.simulation?"—":usd(per(m)*n*.5)));
    $("comparison").append(tr);
  }
}
for(const id of ["inputCount","outputCount"]) $(id).oninput=()=>settings();
function settings() {
  const remote=processingMode($("processing"),$("mode"));
  const fast=$("processing").value==="fast";
  $("fastNotice").hidden=!fast;
  const options=workflowOptions($("mode").value,$("refine").checked,$("rounds").value);
  const {single,match,hybrid,refine}=options,items=postings(),n=items.length;
  const test=options.simulation;
  setWriter($("modelChoice"),$("effort"),hybrid,test);
  $("testNotice").hidden=!test;
  $("testNotice").textContent=testNotice;
  $("counts").hidden=test;
  $("speedOptions").hidden=remote||hybrid||(!fast&&$("effort").value==="low");
  $("batchNotice").hidden=!remote;
  $("demo").textContent=test?"View offline Job match example":hybrid?"View free Sol + Astra example":"View offline example";
  $("refineOption").hidden=!match;
  $("roundSettings").hidden=single||match;
  $("workflowHint").textContent=test?testHint:hybrid?hybridHint(refine):refine?
    "The reviewer scores the first draft and writes supported fixes. Only a changed version needs a third request to check the edits and update the scores. Turn this off to stop after two requests.":match?
    "One request tailors the resume. A second compares it with the source and flags missing evidence and screening questions.":
    single?"One request writes and checks the draft. No separate requirements check.":
    "Repeat until all internal scores reach 99, the round limit is reached or no supported fix remains. These scores cannot predict a shortlist.";
  $("model").textContent=hybrid?"Sol High → Astra Extra High → Sol High":$("modelChoice").selectedOptions[0].text+" · "+$("effort").selectedOptions[0].text.split(" · ")[0];
  const calls=n*maxCalls(options);
  $("cost").textContent="Up to "+calls+" billable API "+(calls===1?"request":"requests")+" for this batch. "+
    (single?"The model scores its own rewrite. ":hybrid?"You need API access to both models. ":"Each rewrite receives a separate review. ")+
    (fast?"Paid Fast is selected for this submission.":"");
  priceExample(n,options);
  $("batchSummary").textContent=n+" target "+(n===1?"job":"jobs")+". Example filename · "+(test?"TEST ONLY - ":"")+
    [profile?.name,items[0]?.title,items[0]?.client].filter(Boolean).map(clean).join(" - ")+".docx";
  $("run").textContent=(test?"Test only · ":"")+(fast?"Queue with paid Fast · ":"Queue ")+n+(n===1?" resume":" resumes")+" · up to "+calls+(calls===1?" call":" calls");
}
for(const id of ["mode","refine","rounds","effort","modelChoice","processing"]) $(id).onchange=()=>{
  count();settings();
};
$("lowCostSpeed").onclick=()=>{
  $("processing").value="standard";$("effort").value="low";settings();
};
$("back").onclick=()=>{message("");screen("inputs");};
$("run").onclick=()=>task(async()=>{
  validateJobs();
  if(!reusable())await savePerson();
  const body={postings:postings(),revision:person.revision,
    model:$("modelChoice").value,processing:$("processing").value,
    tailor_overview:true,effort:$("effort").value,
    ...workflowOptions($("mode").value,$("refine").checked,$("rounds").value)};
  const signature=JSON.stringify([person.id,body]);
  if (!lastSubmission || lastSubmission.signature!==signature) {
    lastSubmission={signature,id:crypto.randomUUID().replaceAll("-","")};
  }
  const data=await request("/queue/profiles/"+person.id+"/generate",{...body,request_id:lastSubmission.id});
  lastSubmission=null;
  if(body.processing==="fast")$("processing").value="standard";
  if(body.simulation){$("mode").value="match";settings();}
  $("confirm").checked=false;
  $("postings").replaceChildren();addCard();
  openBoard(data.batch);
},"Saving this batch locally. Wait for the dashboard before closing the tab.");

let dayChoice="", batchChoice="", epoch=0, cycle=0, initial=true, online=false, dirtyLimit=false, polling=false;
function openBoard(batch="") {
  initial=false;
  batchChoice=batch;dayChoice="";personChoice="";
  $("search").value="";$("stateFilter").value="";
  message("");screen("board");
  if (board && (!batch || board.jobs.some(j=>j.batch===batch))) renderBoard();
  else $("sync").textContent=batch?"Batch saved. Loading progress…":"Connecting…";
  poll();
}
$("dashboard").onclick=()=>openBoard();
$("new").onclick=$("addBatch").onclick=()=>task(async()=>{
  initial=false;
  await refreshPeople();
  const filtered=people.find(p=>p.id===personChoice);
  if(filtered&&filtered.id!==person?.id)await choosePerson(filtered.id);
  else if(!person&&!$("resume").value&&people.length)await choosePerson(people[0].id,false);
  else if(reusable()&&people.some(p=>p.id===person.id))await choosePerson(person.id,false);
  else if(reusable())setPerson(null);
  screen("inputs");
});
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
function attention(j) {return issue(j)||(j.fit?needsCheck(j.fit):j.target_met===false);}
function personJobs(){return (board?.jobs||[]).filter(j=>!personChoice||j.profile_id===personChoice);}
function dayJobs() {return personJobs().filter(j=>!dayChoice||j.day===dayChoice);}
function batchJobs() {return dayJobs().filter(j=>!batchChoice||j.batch===batchChoice);}
function visibleJobs() {
  const q=$("search").value.trim().toLowerCase(), filter=$("stateFilter").value;
  function matches(j){
    switch(filter){
      case "":return true;
      case "covered":return j.state==="done"&&covered(j.fit);
      case "tests":return j.simulation;
      case "applications":return !j.simulation;
      case "gaps":return j.state==="done"&&needsCheck(j.fit);
      case "issues":return attention(j);
      case "met":return j.target_met===true;
      case "below":return j.target_met===false;
      default:return j.state===filter;
    }
  }
  return batchJobs().filter(j=>matches(j)&&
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
  if (verb==="retry"&&!confirm(j.processing==="fast"?
      "Retry with paid Fast at twice the Standard token rates?":"Retry this job? A new API request may incur charges.")) return;
  await request("/queue/jobs/"+j.id+"/"+verb,{});
  await poll();
}
async function reuse(j,improve=false){
  const data=await request("/queue/jobs/"+j.id);
  if (($("resume").value||postings().some(p=>p.job||p.title||p.client)) &&
      !confirm("Replace the current input form with this saved source resume?")) return;
  await refreshPeople();
  const linked=people.some(p=>p.id===j.profile_id)?await request("/queue/profiles/"+j.profile_id):null;
  if(linked&&(improve||linked.source===data.common.resume))setPerson(linked);
  else{
    setPerson(null);
    $("resume").value=data.common.resume;
    $("resume").oninput();
  }
  $("postings").replaceChildren();addCard(improve?data:{});
  setWriter($("modelChoice"),$("effort"),false);
  $("modelChoice").value=data.common.model||"gpt-6.2-astra";
  $("processing").value=data.common.processing==="batch"?"batch":"standard";
  $("mode").disabled=false;
  $("refine").checked=improve||data.common.refine!==false;
  $("mode").value=data.common.simulation?"match":data.common.hybrid?"hybrid":data.common.match?"match":data.common.single?"single":"review";
  $("rounds").value=data.common.rounds;$("effort").value=data.common.effort;
  settings();screen("inputs");
  if(improve){
    if(reusable())$("editPerson").onclick();
    const tips=$("evidenceTips");
    tips.replaceChildren(el("strong",linked?"Editing the latest saved profile":"Creating a profile from the original source"),
      el("p","Add verified details under the correct client. The same posting is ready below. Check screening conditions separately."));
    for(const item of data.result.fit.items){
      if(item.status!=="shown"&&item.kind!=="screening")tips.append(el("p",item.need+" · "+item.next_step));
    }
    tips.hidden=false;
    tips.scrollIntoView({block:"start"});
  }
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
  $("improve").hidden=$("updateHint").hidden=!j;
  $("improve").onclick=()=>{$("checks").close();task(()=>reuse(j,true));};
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
$("rerunMode").onchange=()=>{
  if($("rerunMode").value==="simulation")$("rerunRounds").value="2";
  updateRerun();
};
function processingMode(processing,mode) {
  const remote=processing.value==="batch";
  processing.querySelector('option[value="batch"]').disabled=mode.value==="simulation"&&!remote;
  if(remote&&!mode.disabled){mode.dataset.standard=mode.value;mode.value="single";}
  if(!remote&&mode.disabled)mode.value=mode.dataset.standard||"match";
  mode.disabled=remote;
  return remote;
}
function rerunOptions(){
  return {model:$("rerunModel").value,effort:$("rerunEffort").value,processing:$("rerunProcessing").value,
    tailor_overview:true,...workflowOptions($("rerunMode").value,$("rerunRefine").checked,$("rerunRounds").value)};
}
$("rerunLowCostSpeed").onclick=()=>{
  $("rerunProcessing").value="standard";$("rerunEffort").value="low";updateRerun();
};
$("rerunRefine").onchange=updateRerun;
function updateRerun(){
  const batch=processingMode($("rerunProcessing"),$("rerunMode"));
  const test=$("rerunMode").value==="simulation";
  setWriter($("rerunModel"),$("rerunEffort"),$("rerunMode").value==="hybrid",test);
  $("rerunTestNotice").hidden=!test;
  $("rerunTestNotice").textContent=testNotice;
  const options=rerunOptions(), calls=maxCalls(options);
  $("rerunRefineOption").hidden=!options.match;
  $("rerunRoundLabel").hidden=options.single||options.match;
  const fast=options.processing==="fast";
  $("rerunFastNotice").hidden=!fast;
  $("rerunSpeedOptions").hidden=batch||options.hybrid||(!fast&&options.effort==="low");
  $("startRerun").textContent=test?(fast?"Queue test with paid Fast":"Queue fictional test"):fast?"Queue with paid Fast":"Queue new version";
  $("rerunBatchNotice").hidden=!batch;
  $("rerunCost").textContent=test?testHint+" Up to "+calls+" paid requests.":options.hybrid?hybridHint(options.refine):options.refine?
    "Two requests to write and review. A third checks and rescores any corrections before saving.":options.match?"Two paid requests. Write a targeted draft and check requirements against both versions.":options.single?"One paid request with a self-assessed score.":
    "Up to "+calls+" paid requests. Stops early if all three scores reach 99 or no supported fixes remain.";
  const rate=rates[options.model], input=Number($("inputCount").value),output=Number($("outputCount").value);
  if(options.hybrid){
    const per=m=>(input*rates[m][0]+output*rates[m][2])/1e6;
    $("rerunEstimate").textContent=rate?"Example cost "+hybridCost(per,1,options.refine,rateFactor[options.processing])+
      " at "+input.toLocaleString()+" input and "+output.toLocaleString()+" output tokens per request. Actual usage varies.":"Cost example unavailable.";
    return;
  }
  $("rerunEstimate").textContent=rate?"Example cost "+usd((input*rate[0]+output*rate[2])*calls*rateFactor[options.processing]/1e6)+
    " for all "+calls+" requests at "+input.toLocaleString()+" input and "+output.toLocaleString()+
    " output tokens each. Actual usage varies.":"Actual charges depend on token usage.";
}
function askRerun(j){
  versionJob=j;
  $("rerunName").textContent=describe(j);
  setWriter($("rerunModel"),$("rerunEffort"),false);
  $("rerunModel").value="gpt-6.2-astra";
  $("rerunEffort").value="xhigh";
  $("rerunProcessing").value="standard";
  $("rerunMode").disabled=false;
  for(const option of $("rerunMode").options)option.disabled=Boolean(j.simulation)&&option.value!=="simulation";
  $("rerunMode").value=j.simulation?"simulation":"match";
  $("rerunRefine").checked=true;
  $("rerunRounds").value=j.simulation?"2":"3";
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
  panel.append(el("small","Review both resumes against the posting. Different models can score the same text differently. A rerun can use earlier wording as a suggestion."));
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
  if(j.simulation)identity.append(el("small","FICTIONAL TEST · DO NOT SUBMIT","warningText"));
  identity.append(el("strong",j.title),el("small",j.client||"No client specified","clientName"));
  const status=el("div","","jobState");
  const state={queued:"Queued",running:"Running",done:j.warning?"Check result":"Completed",
    interrupted:"Interrupted",failed:"Failed",cancelled:"Cancelled"}[j.state];
  status.append(el("span",state,"pill "+(issue(j)?"issue":j.state)),el("span",j.phase,"phase"));
  if(j.state==="running"){
    const active=j.timings?.at(-1);
    if(active&&!active.ended){
      const stage=el("small",active.first_text?"Receiving text · ":"Waiting for first text · ");
      stage.append(elapsedLabel(active.started,null));status.append(stage);
    }
    const p=el("progress");p.setAttribute("aria-label",j.phase);status.append(p);
    status.append(el("small",[j.calls?"Call "+j.calls+" of up to "+j.maximum:"",j.detail,
      j.characters?j.characters.toLocaleString()+" characters":""].filter(Boolean).join(" · ")));
  }
  if(j.fit)status.append(el("small",fitText(j.fit),needsCheck(j.fit)?"goalMiss":"goalMet"));
  else if(j.simulation&&j.state==="done")status.append(el("small",j.score==null?"Unscored test draft":j.target_met?"All three internal scores reached 100":"Test draft · below 100",j.target_met?"goalMet":"goalMiss"));
  else if(j.target_met!=null)status.append(el("small",j.target_met?"All three scores reached 99+":"Below the 99+ target",j.target_met?"goalMet":"goalMiss"));
  if(j.scores)status.append(el("small",Object.entries(j.scores).map(([name,value])=>name+" "+value).join(" · ")));
  if(j.previous_id)identity.append(el("small",j.fit||j.previous_score==null||j.simulation?"Rerun":"Rerun · previous version scored "+j.previous_score));
  if((j.simulation||j.changed===false)&&j.reason&&!j.warning?.includes(j.reason))status.append(el("small",j.reason));
  if(j.warning) status.append(el("small",j.warning,"warningText"));
  const timing=el("div","","jobTime");
  const t=el("strong",duration(j));t.dataset.timer=j.id;
  timing.append(t,el("small",j.score==null?(j.state==="queued"?"Waiting":"Elapsed"):
    "Internal "+j.before+" → "+j.score));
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
    const priorJob=j.previous_id&&board.jobs.find(v=>v.id===j.previous_id);
    if(priorJob&&!j.simulation&&j.state==="done"&&(j.hybrid||priorJob.hybrid))detail.append(compareRerun(j,priorJob));
    detail.append(timingDetails(j));
    const buttons=el("div","","tools");
    for(const fmt of j.formats) buttons.append(button(formatNames[fmt],()=>task(()=>getFile(j,fmt))));
    buttons.append(button("Reuse source resume",()=>task(()=>reuse(j))));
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
  $("workerNote").textContent="Up to "+board.parallel+" Standard or Fast jobs run at once. OpenAI schedules discounted batches separately. Pausing holds new starts. Submitted work can still be billed.";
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
      people=board.profiles;
      fillPeople($("person"),people,"New candidate",person?.id);
      if(!$("resume").value&&!postings().some(p=>p.job||p.title||p.client)){
        if(board.jobs.length)screen("board");
        else if(people.length)await task(()=>choosePerson(people[0].id,false));
      }
    }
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
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&view==="board")poll();});
request("/settings").then(s=>{
  rates=s.rates||{};settings();
  $("key").textContent=s.configured?"API key configured. Import and candidate confirmation are local.":
    "For live generation, set OPENAI_API_KEY in .env and restart. You can still view saved results.";
}).catch(e=>message(e.message));
poll();

$("demo").onclick=()=>task(async()=>show(await request($("mode").value==="hybrid"?"/demo?hybrid=true":"/demo"),null));
$("again").onclick=()=>{
  if(example)return screen("inputs");
  message("");screen("board");renderBoard();poll();
};
function renderScores(data){
  const host=$("scores");
  host.replaceChildren();
  if(data.after==null){host.textContent="No verified scores are available for this draft.";return;}
  host.className=data.score_stages?"":"scores";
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
  $("resultTitle").textContent=j?j.title+(j.client?" · "+j.client:""):"Resume review";
  $("timing").textContent=j?(j.hybrid?"Astra first draft · Sol review · ":"")+usage(j)+" · "+j.stem:"";
  $("again").textContent=j?"Back to dashboard":"Back to inputs";
  const passed=["Machine","Recruiter","Engineering"].every(k=>data.scores[k]>=(data.simulation?100:99));
  $("testReport").hidden=!data.simulation;
  $("testReport").open=false;
  $("testText").textContent=data.simulation?data.report:"";
  $("kind").textContent=example?"OFFLINE EXAMPLE / ILLUSTRATIVE SCORES":
    data.calibration?"FICTIONAL TEST / DO NOT SUBMIT":passed?data.status.toUpperCase():"DRAFT";
  $("diagnostics").open=true;
  $("checkResult").hidden=!data.fit;
  $("checkResult").onclick=()=>checks(data.fit,j);
  if(data.simulation){
    $("goal").className=passed?"goalMet":"goalMiss";
    $("goal").textContent=data.after==null?"Unscored test draft":data.status+" · "+data.after+"/100 · See test results for exact changes and deductions.";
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
