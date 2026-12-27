"use strict";
const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
class Element{
  constructor(name){this.tagName=name;this.children=[];this.events={};this.value="";}
  append(...children){this.children.push(...children);}
  replaceChildren(){this.children=[];}
  setAttribute(k,v){this[k]=v;}
  addEventListener(k,f){this.events[k]=f;}
  click(){return this.events.click?.();}
  scrollIntoView(){}
}
const ids={};for(const id of ["owner-packages","owner-catalog-status","owner-catalog-list","owner-catalog-filter","owner-catalog-refresh"])ids[id]=new Element("div");
const nav=new Element("button"),pin="a".repeat(40),link="https://github.com/fixture/private-catalog/blob/"+pin+"/owner-catalog.json", calls=[];
let replaced=false,configured=false;
const assertExact=(a,b)=>assert.equal(JSON.stringify(a),JSON.stringify(b));
const ctx={document:{getElementById:id=>ids[id],createElement:n=>new Element(n),querySelectorAll:()=>[nav],querySelector:()=>nav},location:{hostname:"127.0.0.1",pathname:"/",search:"",hash:"#owner-catalog="+encodeURIComponent(link)},history:{replaceState:()=>{replaced=true}},URL,decodeURIComponent,clearTimeout,setTimeout,window:{confirm:()=>true},fetch:async(url,opts)=>{
  const body=opts?.body?JSON.parse(opts.body):{};calls.push([url,body]);
  if(url==="/api/status")return {ok:true,json:async()=>({launch_token:"fixture"})};
  if(url.endsWith("/list"))return {ok:true,json:async()=>({configured,tools_ready:true,github_authorized:true,entries:[],groups:[]})};
  if(url.endsWith("/import-github")){assertExact(body,{repo:"fixture/private-catalog",commit:pin});configured=true;return {ok:true,json:async()=>({entries:1})};}
  throw Error("Unexpected request");
}};
const all=e=>[e,...e.children.flatMap(all)];
(async()=>{
  assert(fs.readFileSync("index.html","utf8").includes('data-page="updates"'));
  vm.runInNewContext(fs.readFileSync("owner_catalog.js","utf8"),ctx);
  await new Promise(r=>setImmediate(r));
  assert(replaced);
  assert(!calls.some(([url])=>url.endsWith("/import-github")));
  const els=all(ids["owner-catalog-list"]);
  assert(els.find(e=>e.type==="url").value===link);
  const submit=els.find(e=>e.textContent==="Import authorized GitHub catalog");
  await submit.click();
  assert(configured);
  assert.equal(calls.filter(([url])=>url.endsWith("/import-github")).length,1);
  console.log("PASS prefilled private link, no automatic import, one explicit click, exact pin");
})().catch(e=>{console.error(e);process.exitCode=1;});
