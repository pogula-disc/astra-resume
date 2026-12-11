"use strict";

// Use the same editor for typed profiles and locally extracted suggestions.
function candidateForm() {
  const form=document.getElementById("manualForm");
  const contact=document.getElementById("contactFields");
  const roles=document.getElementById("manualRoles");
  const education=document.getElementById("manualEducation");
  let original="";
  const fields=node=>Object.fromEntries(Array.from(node.querySelectorAll("input:not([type=checkbox]),textarea"),
    field=>[field.name,field.value.trim()]));
  const entries=list=>Array.from(list.children,fields);
  function read(){
    return {...fields(contact),roles:entries(roles),
      education:entries(education).filter(entry=>Object.values(entry).some(Boolean))};
  }
  function fill(node,values){
    for(const input of node.querySelectorAll("input:not([type=checkbox]),textarea")){
      input.value=values[input.name]||"";
    }
  }
  function number(list){
    const work=list===roles;
    const label=work?"Role":"Education";
    Array.from(list.children).forEach((row,i)=>{
      row.querySelector("legend").textContent=label+" "+(i+1);
      const remove=row.querySelector(".removeEntry");
      remove.hidden=work&&list.children.length===1;
      remove.setAttribute("aria-label","Remove "+label.toLowerCase()+" "+(i+1));
    });
    document.getElementById(work?"addRole":"addEducation").disabled=list.children.length>=60;
  }
  function add(list,values={},focus=false){
    const template=document.getElementById(list===roles?"roleEntry":"educationEntry");
    const row=template.content.firstElementChild.cloneNode(true);
    fill(row,values);
    const current=row.querySelector("[name=current]");
    if(current){
      const end=row.querySelector("[name=end]");
      current.checked=end.value==="Present";
      end.disabled=current.checked;
      let previous=current.checked?"":end.value;
      current.onchange=()=>{
        if(current.checked)previous=end.value;
        end.disabled=current.checked;
        end.value=current.checked?"Present":previous;
      };
    }
    row.querySelector(".removeEntry").onclick=()=>{
      if(Object.values(fields(row)).some(Boolean)&&!confirm("Remove this entry from the form?"))return;
      row.remove();
      number(list);
    };
    list.append(row);
    if(focus){
      number(list);
      row.querySelector("input").focus();
    }
  }
  function reset(value={}){
    fill(contact,value);
    roles.replaceChildren();
    education.replaceChildren();
    for(const role of value.roles?.length?value.roles:[{}])add(roles,role);
    for(const entry of value.education?.length?value.education:[{}])add(education,entry);
    number(roles);
    number(education);
    original=JSON.stringify(read());
  }
  function validate(){
    const invalid=form.querySelector("input:invalid, textarea:invalid");
    if(invalid){
      invalid.reportValidity();
      return false;
    }
    return true;
  }
  document.getElementById("addRole").onclick=()=>add(roles,{},true);
  document.getElementById("addEducation").onclick=()=>add(education,{},true);
  form.onsubmit=e=>{e.preventDefault();document.getElementById("reviewOnly").click();};
  reset();
  return {read,reset,validate,dirty:()=>JSON.stringify(read())!==original};
}
