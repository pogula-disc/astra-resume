"use strict";
const $ = id=>document.getElementById(id);
const key = location.hash.slice(1);
const base = "/queue/jobs/"+key;
let pdfURL;
async function read(path) {
  const r = await fetch(base+path,{headers:{"X-Astra":"1"},cache:"no-store"});
  if (!r.ok) throw new Error("Unable to open this saved file. Check the job on the dashboard.");
  return r;
}
function warn(text) {
  $("warning").hidden=false;
  $("warning").textContent=[$("warning").textContent,text].filter(Boolean).join(" ");
}
function save(url,name) {
  const a=document.createElement("a");
  a.href=url;a.download=name;a.click();
}
function display(pdf) {
  $("paper").hidden=pdf;
  $("document").hidden=!pdf;
  $("print").hidden=pdf;
  $("switch").textContent=pdf?"Read as text":"View PDF";
}
async function openResume(){
  if(!/^[0-9a-f]{32}$/.test(key))throw new Error("Invalid resume link.");
  const data=await (await read("/preview")).json();
  document.title=$("name").textContent=data.stem;
  if(data.calibration)warn("Fictional test resume. Do not submit.");
  if(data.warning)warn(data.warning);
  const headings=/^(professional summary|summary|technical skills|skills|professional experience|experience|work experience|education|profile|certifications):?$/i;
  let first=true;
  for(const line of data.resume.split("\n")){
    if(!line.trim())continue;
    const node=document.createElement(first?"h1":headings.test(line.trim())?"h2":"p");
    node.textContent=line;$("paper").append(node);first=false;
  }
  display(false);
  $("print").onclick=()=>window.print();
  if(data.formats.includes("docx")){
    $("docx").hidden=false;
    $("docx").onclick=async()=>{
      try{
        const url=URL.createObjectURL(await (await read("/file/docx")).blob());
        save(url,data.stem+".docx");setTimeout(()=>URL.revokeObjectURL(url),30000);
      }catch(e){warn(e.message);}
    };
  }
  if(!data.formats.includes("pdf"))return;
  try{
    const file=await (await read("/file/pdf")).blob();
    pdfURL=URL.createObjectURL(file);
    $("pdf").hidden=false;$("pdf").onclick=()=>save(pdfURL,data.stem+".pdf");
    if(navigator.pdfViewerEnabled!==false){
      $("switch").hidden=false;
      $("switch").onclick=()=>{
        if(!$("document").src)$("document").src=pdfURL;
        display($("document").hidden);
      };
    }
  }catch{warn("The saved PDF is unavailable. Showing the stored resume text.");}
}
openResume().catch(e=>warn(e.message));
