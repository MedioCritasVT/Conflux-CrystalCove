"use strict";
(() => {
  const desk=document.getElementById("owner-packages");
  if (!desk) return;
  const status=document.getElementById("owner-catalog-status");
  const list=document.getElementById("owner-catalog-list");
  const filter=document.getElementById("owner-catalog-filter");
  let catalog=null, token=null, busy=false, poll=null;
  const local=location.hostname==="127.0.0.1";
  const el=(name,txt,cls) => {const x=document.createElement(name);if(txt!==undefined)x.textContent=txt;if(cls)x.className=cls;return x;};
  async function request(action,body={}) {
    const headers={"Content-Type":"application/json"};
    if(local) {
      if(!token){const r=await fetch("/api/status",{cache:"no-store"});if(!r.ok)throw Error("Open the local owner Portal.");token=(await r.json()).launch_token;}
      headers["X-Conflux-Token"]=token;
    }
    const r=await fetch("/api/owner-catalog/"+action,{method:"POST",headers,body:JSON.stringify(body),cache:"no-store",credentials:"same-origin"});
    const data=await r.json();
    if(!r.ok)throw Error(data.error||"Package desk unavailable.");
    return data;
  }
  function showMessage(t){status.textContent=t;}
  function render(){
    list.replaceChildren();
    if(!catalog)return;
    const query=filter.value.trim().toLowerCase();
    let count=0;
    for(const group of catalog.groups){
      const rows=catalog.entries.filter(e=>e.group===group && (!query||(e.name+" "+e.purpose+" "+group).toLowerCase().includes(query)));
      if(!rows.length)continue;
      count+=rows.length;
      const groupNode=el("details",undefined,"download-panel owner-package-group");
      groupNode.open=!!query||group==="Local assistants";
      groupNode.append(el("summary",group+" · "+rows.length+" packages"));
      const cards=el("div",undefined,"cards");
      for(const entry of rows){
        const card=el("article",undefined,"card");
        card.append(el("h3",entry.name),el("p",entry.purpose),el("p",entry.status,"pill"),el("p","Target: "+entry.target));
        if(entry.version)card.append(el("p","Pinned version: "+entry.version,"theme-note"));
        const details=el("details");details.append(el("summary","Dependencies and installation"));
        const ul=el("ul");for(const dep of entry.dependencies)ul.append(el("li",dep));details.append(ul,el("pre",entry.instructions,"mirror-code"));
        card.append(details);
        const job=entry.job||{};
        const button=el("button",job.state==="downloading"?"Downloading…":job.state==="ready"?"Check downloaded copy":"Download package","action secondary");
        button.type="button";button.disabled=entry.kind==="reference"||busy||!catalog.tools_ready||job.state==="downloading";
        if(entry.kind!=="reference"){
          card.append(button);
          button.addEventListener("click",async()=>{
            try{busy=true;button.disabled=true;showMessage("Requesting "+entry.name+" only. No installer will run.");await request("download",{id:entry.id});await refresh();}
            catch(e){showMessage(e.message);}
            finally{busy=false;render();}
          });
        }
        if(job.state==="ready"){
          card.append(el("p","Verified files staged separately. "+job.directory,"theme-note"));
          if(entry.kind==="git"){
            const guide=el("button","Read downloaded README","action secondary"), out=el("pre",undefined,"mirror-code");guide.type="button";out.hidden=true;
            guide.addEventListener("click",async()=>{try{out.hidden=false;out.textContent=(await request("guide",{id:entry.id})).text;}catch(e){out.textContent=e.message;}});
            card.append(guide,out);
          }
        } else if(job.state==="error") card.append(el("p",job.message,"status-line"));
        cards.append(card);
      }
      groupNode.append(cards);list.append(groupNode);
    }
    if(!count) list.append(el("p",catalog.configured?"No matching projects.":"No owner catalog configured on this host. Follow the local Portal setup guide; no downloads have started."));
  }
  async function refresh(){
    clearTimeout(poll);
    try {
      catalog=await request("list");
      showMessage(catalog.configured?(catalog.tools_ready?"Choose one project. Downloads are verified; no installers or services start automatically.":"Catalog available. Git and GitHub CLI must be installed and authorized on this host to download."):"This host has no owner catalog. Existing Portal and Media Services remain unchanged.");
      render();
      if(catalog.entries.some(e=>e.job?.state==="downloading"))poll=setTimeout(refresh,2000);
    }catch(e){showMessage(e.message);catalog=null;list.replaceChildren();}
  }
  document.getElementById("owner-catalog-refresh").addEventListener("click",refresh);
  filter.addEventListener("input",render);
  document.querySelectorAll('[data-page="updates"],[data-go="updates"]').forEach(b=>b.addEventListener("click",refresh));
})();
