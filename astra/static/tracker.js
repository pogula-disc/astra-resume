"use strict";

// Submitted postings are read-only and live outside the list of billable drafts.
// Only job IDs survive a tab refresh. Candidate information stays on the server.
function jobTracker({request, openJob, visible, onChange, clock, bulk}) {
  const host=document.getElementById(bulk?"bulkJobs":"submittedJobs");
  const notice=document.getElementById(bulk?"bulkNotice":"progressNotice");
  const storageKey=bulk?"astra.bulk.jobs":"astra.single.jobs";
  const rows=new Map();
  const legacy=new Set();
  let ids=[], syncing=false, revision=0, retry=false;
  try {
    // Older tabs used one list for every submission. Split it on the first restore.
    const current=sessionStorage.getItem(storageKey);
    const stored=JSON.parse(current??sessionStorage.getItem("astra.jobs"));
    if(Array.isArray(stored))ids=stored.filter(id=>typeof id==="string"&&/^[a-f0-9]{32}$/.test(id)).slice(0,60);
    if(current===null)ids.forEach(id=>legacy.add(id));
  }catch { /* Storage can be disabled in private browsing. */ }

  function remember(){
    try { sessionStorage.setItem(storageKey,JSON.stringify(ids)); }catch { /* In-memory tracking still works. */ }
  }
  function announce(text=""){
    notice.hidden=!text;
    notice.textContent=text;
  }
  function makeRow(id, job, open=false){
    const row=document.createElement("div");
    row.className="submittedJob";
    row.dataset.id=id;
    const details=document.createElement("details");
    details.open=open;
    const summary=document.createElement("summary");
    summary.textContent=job.title;
    const meta=document.createElement("small");
    meta.textContent=[job.client,job.candidate].filter(Boolean).join(" · ");
    const note=document.createElement("small");
    note.hidden=true;
    summary.append(meta,note);
    const description=document.createElement("p");
    description.textContent=job.job;
    details.append(summary,description);
    const badge=document.createElement("button");
    badge.className="jobProgress";
    badge.type="button";
    const label=document.createElement("span"), stats=document.createElement("span");
    const draft=document.createElement("span"),timer=document.createElement("span");
    label.setAttribute("aria-live","polite");
    stats.className="progressStats";
    stats.append(draft,timer);
    badge.append(label,stats);
    badge.onclick=()=>openJob(bulk?job.batch:"",id);
    row.append(details,badge);
    const entry={row,badge,label,draft,timer,note,title:job.title};
    rows.set(id,entry);
    return entry;
  }
  function runningLabel(job){
    if(job.phase==="Saving files")return "Saving";
    if(job.phase==="Checking resume")return "Checking";
    if(job.processing==="batch"){
      if(job.phase==="Waiting for queue to resume")return "Paused";
      if(job.phase.startsWith("Uploading"))return "Uploading";
      if(job.phase.endsWith("finalizing"))return "Finalizing";
      return "Batch";
    }
    if(job.calls>1)return job.draft_score==null?"Correcting":"Improving";
    if(job.processing==="economy")return job.phase==="Waiting for OpenAI"?"Waiting":"Economy";
    return job.calls?"Writing":"Starting";
  }
  function update(entry, job, paused){
    const {badge,label,draft,timer,title}=entry;
    const state=job.state;
    const text=state==="done"?(job.score==null?"Unscored":job.score+"/100"):
      state==="running"?runningLabel(job):
      state==="queued"?(paused?"Paused":"Queued"):
      ({failed:"Failed",cancelled:"Cancelled",interrupted:"Interrupted"})[state]||"Details";
    entry.active=state==="queued"||state==="running";
    const deadline=entry.active&&job.deadline?"Deadline "+new Date(job.deadline*1000).toLocaleTimeString():"";
    entry.note.textContent=[job.duplicate?"Repeat posting · new resume":"",deadline].filter(Boolean).join("\n");
    entry.note.hidden=!entry.note.textContent;
    entry.started=state==="running"?performance.now()-job.elapsed*1000:null;
    timer.textContent=state==="running"?clock(job.elapsed):"";
    const firstScore=text==="Improving"?job.draft_score+"/100":"";
    draft.textContent=firstScore?firstScore+" · ":"";
    if(label.textContent!==text)label.textContent=text;
    badge.dataset.state=state==="done"&&job.score==null?"unscored":state;
    badge.setAttribute("aria-label",[title,text,firstScore,"Open dashboard details"].filter(Boolean).join(" · "));
    badge.title="Open dashboard details for "+title;
  }
  function reconcile(){
    for(const [id,entry] of rows){
      if(!ids.includes(id)){
        entry.row.remove();
        rows.delete(id);
      }
    }
    let index=0;
    for(const id of ids){
      const row=rows.get(id)?.row;
      if(!row)continue;
      if(host.children[index]!==row)host.insertBefore(row,host.children[index]||null);
      index++;
    }
    remember();
    onChange();
  }
  async function sync(){
    if(syncing||!ids.length||!visible())return;
    const start=revision;
    syncing=true;
    try{
      const restore=ids.some(id=>!rows.has(id));
      const {jobs,paused}=await request("/queue/progress",{ids,include_postings:restore});
      if(start!==revision)return;
      const removed=ids.some(id=>!jobs[id]);
      ids=ids.filter(id=>jobs[id]&&(!legacy.has(id)||jobs[id].bulk===bulk));
      legacy.clear();
      for(const id of ids)update(rows.get(id)||makeRow(id,jobs[id]),jobs[id],paused);
      if(restore||removed)reconcile();
      retry=false;
      announce();
    }catch{
      if(start===revision){
        retry=true;
        announce("Progress unavailable. Reconnecting to the local server…");
      }
    }finally{
      syncing=false;
      if(start!==revision)sync();
    }
  }
  function submitted(data, postings, candidate){
    revision++;
    const fresh=bulk?data.job_ids:[data.job_id];
    // Keep active jobs visible as new work arrives. All results remain on the dashboard.
    const prior=ids.filter(id=>!fresh.includes(id));
    ids=[...fresh,...prior.filter(id=>rows.get(id)?.active),...prior.filter(id=>!rows.get(id)?.active)].slice(0,60);
    if(fresh.length===postings.length){
      fresh.forEach((id,index)=>{
        const job={...postings[index],candidate,batch:data.batch,state:"queued"};
        const entry=rows.get(id)||makeRow(id,job,postings.length===1);
        update(entry,job,false);
      });
    }
    reconcile();
    sync();
  }
  setInterval(()=>{
    if(!visible())return;
    if(retry||ids.some(id=>!rows.has(id)||rows.get(id).active))sync();
  },2000);
  setInterval(()=>{
    if(!visible()||retry)return;
    for(const entry of rows.values()){
      if(entry.started!=null)entry.timer.textContent=clock((performance.now()-entry.started)/1000);
    }
  },1000);
  return {sync,submitted,hasJobs:()=>ids.length>0};
}
