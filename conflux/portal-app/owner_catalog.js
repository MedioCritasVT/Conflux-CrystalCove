"use strict";
(() => {
  const desk=document.getElementById("owner-packages");
  if (!desk) return;
  const status=document.getElementById("owner-catalog-status");
  const list=document.getElementById("owner-catalog-list");
  const filter=document.getElementById("owner-catalog-filter");
  let catalog=null, token=null, busy=false, poll=null;
  const local=location.hostname==="127.0.0.1";
  let catalogLink="";
  if(local&&location.hash.startsWith("#owner-catalog=")){
    try{catalogLink=decodeURIComponent(location.hash.slice("#owner-catalog=".length));}catch(_){}
    history.replaceState(null,"",location.pathname+location.search);
    // Fragment is never sent to server; no import until the owner clicks.
  }
  function parseCatalogLink(value){
    let url;try{url=new URL(value);}catch(_){throw Error("Paste the exact pinned GitHub catalog link.");}
    const match=url.pathname.match(/^\/([A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+)\/blob\/([0-9a-f]{40})\/owner-catalog\.json$/);
    if(url.protocol!=="https:"||url.hostname!=="github.com"||url.port||url.username||url.password||url.search||url.hash||!match)throw Error("Use the exact pinned GitHub owner-catalog.json link, not a branch or arbitrary URL.");
    return {repo:match[1],commit:match[2]};
  }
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
  function setup(){
    const panel=el("details",undefined,"download-panel");
    panel.open=!catalog.configured||!catalog.github_authorized;
    panel.append(el("summary","First-time setup · optional owner catalog and GitHub account"),
      el("p","Portal itself runs without GitHub. Private package downloads require your own authorized GitHub account. Never enter a token into this page."));
    if(!catalog.tools_ready)panel.append(el("p","Install Git and GitHub CLI using your approved system package manager first."));
    else panel.append(el("p",catalog.github_authorized?"GitHub CLI reports an authorized account.":"In your terminal, run this documented device authorization command. Approve only your own account, then refresh."),el("pre","gh auth login --hostname github.com --git-protocol https --web --skip-ssh-key","mirror-code"));
    if(!catalog.configured&&local){
      panel.append(el("p","Choose your owner-supplied private catalog JSON. Portal validates it and saves a private local copy. Existing catalogs are never overwritten."));
      const file=el("input");file.type="file";file.accept=".json,application/json";file.setAttribute("aria-label","Owner catalog JSON");
      const button=el("button","Import selected private catalog","action secondary");button.type="button";
      button.addEventListener("click",async()=>{try{
        if(!file.files.length||file.files[0].size>1024*1024)throw Error("Select a catalog JSON smaller than 1 MiB.");
        const data=JSON.parse(await file.files[0].text());
        await request("import",data);await refresh();
      }catch(e){showMessage(e.message);}});
      panel.append(file,button);
      panel.append(el("p","Or open the owner's prefilled Portal setup link, or paste their exact GitHub catalog permalink below. No commit typing is needed. Access requires your own authorized GitHub CLI account."));
      const permalink=el("input"),fetchCatalog=el("button","Import authorized GitHub catalog","action secondary");
      permalink.type="url";permalink.placeholder="Pinned GitHub owner-catalog.json link";permalink.setAttribute("aria-label","Pinned private catalog link");permalink.autocomplete="off";permalink.value=catalogLink;
      fetchCatalog.type="button";fetchCatalog.disabled=!catalog.github_authorized;
      fetchCatalog.addEventListener("click",async()=>{try{
        fetchCatalog.disabled=true;catalogLink=permalink.value.trim();await request("import-github",parseCatalogLink(catalogLink));catalogLink="";await refresh();
      }catch(e){showMessage(e.message);fetchCatalog.disabled=false;}});
      panel.append(permalink,fetchCatalog);

    }
    list.append(panel);
  }
  function render(){
    list.replaceChildren();
    if(!catalog)return;
    setup();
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
        const button=el("button",job.state==="downloading"?"Downloading…":["ready","present"].includes(job.state)?"Verify downloaded copy":"Download package","action secondary");
        button.type="button";button.disabled=entry.kind==="reference"||busy||!catalog.tools_ready||!catalog.github_authorized||catalog.entries.some(e=>e.job?.state==="downloading");
        if(entry.kind!=="reference"){
          card.append(button);
          button.addEventListener("click",async()=>{
            try{busy=true;button.disabled=true;showMessage("Requesting "+entry.name+" only. No installer will run.");await request("download",{id:entry.id});await refresh();}
            catch(e){showMessage(e.message);}
            finally{busy=false;render();}
          });
        }
        if(["ready","present"].includes(job.state)){
          card.append(el("p",(job.state==="ready"?"Verified files staged separately. ":"Existing staged files found; verification available. ")+job.directory,"theme-note"));
        }else if(job.state==="error")card.append(el("p",job.message,"status-line"));
        const progress=entry.progress||{};
        if(entry.kind!=="reference"){
          const guide=el("details");guide.append(el("summary","Install / Configure / Launch"));
          guide.append(el("p","Install guide: use the package's own instructions. Configure separately where supported. Ordinary launch must not repeat installation. Portal does not execute package code or activate services."));
          const read=el("button",entry.kind==="git"?"Read pinned README (after download)":"Read file setup guide","action secondary"),out=el("pre",undefined,"mirror-code");read.type="button";out.hidden=true;
          read.addEventListener("click",async()=>{try{out.hidden=false;out.textContent=(await request("guide",{id:entry.id})).text;}catch(e){out.textContent=e.message;}});
          guide.append(read,out);
          if(local){
            guide.append(el("p","Record your verified completion. These are your attestations, not automatic runtime checks."));
            for(const [phase,label] of [["installed","Install"],["configured","Configure"],["launched","Launch"]]){
              const mark=el("button",progress[phase]?label+" · recorded":label+" · mark complete","action secondary");mark.type="button";
              mark.disabled=!!progress[phase]||(phase!=="installed"&&!progress.installed)||(phase==="installed"&&!["ready","present"].includes(job.state));
              mark.addEventListener("click",async()=>{try{await request("progress",{id:entry.id,phase});await refresh();}catch(e){showMessage(e.message);}});
              guide.append(mark);
            }
            if(progress.installed){const reset=el("button","Reset completion record only","action secondary");reset.type="button";reset.addEventListener("click",async()=>{if(window.confirm("Clear only this package's completion record? Files and installed programs stay untouched.")){try{await request("progress",{id:entry.id,phase:"reset"});await refresh();}catch(e){showMessage(e.message);}}});guide.append(reset);}
          }
          card.append(guide);
        }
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
      showMessage(catalog.configured?(catalog.tools_ready&&catalog.github_authorized?"Choose one project. Downloads are verified; no installers or services start automatically.":"Catalog available. Git and GitHub CLI must be installed and authorized on this host to download."):"This host has no owner catalog. Existing Portal and Media Services remain unchanged.");
      render();
      if(catalog.entries.some(e=>e.job?.state==="downloading"))poll=setTimeout(refresh,2000);
    }catch(e){showMessage(e.message);catalog=null;list.replaceChildren();}
  }
  document.getElementById("owner-catalog-refresh").addEventListener("click",refresh);
  filter.addEventListener("input",render);
  document.querySelectorAll('[data-page="updates"],[data-go="updates"]').forEach(b=>b.addEventListener("click",refresh));
  if(catalogLink){
    const nav=document.querySelector('[data-page="updates"],[data-go="updates"]');
    if(nav)nav.click();else refresh();
    desk.scrollIntoView({behavior:"smooth",block:"start"});
  }
})();
