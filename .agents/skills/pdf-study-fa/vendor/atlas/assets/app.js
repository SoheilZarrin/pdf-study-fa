/* Study Atlas app. All course content comes from COURSE (built from course.json). */
const C=COURSE,META=C.meta||{},D=C.units,THEMES=C.themes||{},CONFUSE=C.confuse||[],INTRO=C.intro||{},COVERAGE=C.coverage||[];
const LAST=Math.max(...D.map(w=>w.n)),FIRST=Math.min(...D.map(w=>w.n));
const $=(s,r=document)=>r.querySelector(s),$$=(s,r=document)=>[...r.querySelectorAll(s)];
const esc=s=>String(s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
const fa=v=>String(v).replace(/\d/g,d=>"۰۱۲۳۴۵۶۷۸۹"[d]);
const KEY=META.storageKey||("study-atlas-"+(META.title||"course")).toLowerCase().replace(/[^a-z0-9]+/g,"-");
const load=()=>{try{return JSON.parse(localStorage.getItem(KEY))||{}}catch(e){return{}}};
const S=Object.assign({read:{}},load());
const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}};
const WK=n=>D.find(w=>w.n===n);
const tc=()=>"--tc:var(--accent)";
const pdfLink=(page,label)=>`<a class="ref" href="source.pdf${page?"#page="+page:""}" target="_blank" rel="noopener">${label}</a>`;

/* Source links use the copied PDF in drafts and the embedded PDF in final HTML. */
const embeddedSource = document.getElementById("embedded-source");
let embeddedSourceURL;
function linkEmbeddedSource(event) {
  const link = event.target.closest('a[href="source.pdf"], a[href^="source.pdf#page="]');
  if (!link) return;
  if (!embeddedSourceURL) {
    const chunks = embeddedSource.textContent.trim().split(/\s+/);
    const bytes = chunks.map(chunk => Uint8Array.from(atob(chunk), char => char.charCodeAt(0)));
    embeddedSourceURL = URL.createObjectURL(new Blob(bytes, {type: "application/pdf"}));
  }
  const fragment = link.getAttribute("href").split("#")[1];
  link.href = fragment ? embeddedSourceURL + "#" + fragment : embeddedSourceURL;
}
if (embeddedSource) {
  for (const event of ["click", "auxclick", "contextmenu"]) {
    document.addEventListener(event, linkEmbeddedSource);
  }
}

/* Navigation */
const VIEWS=[["intro","معرفی"],["guide","درس‌نامه"],["map","نقشهٔ مفاهیم"],["sheet","برگهٔ مرور"],...(COVERAGE.length?[["coverage","پوشش منبع"]]:[])];
const rendered={};
function go(v){
  if(!VIEWS.some(x=>x[0]===v))v="intro";
  $$(".tabs button").forEach(b=>b.setAttribute("aria-selected",b.dataset.v===v));
  $$(".view").forEach(e=>e.hidden=e.id!=="v-"+v);
  try{history.replaceState(null,"","#"+v)}catch(e){}
  if(v==="intro")renderIntro();
  else if(!rendered[v]){rendered[v]=1;({map:initMap,guide:renderGuide,sheet:renderSheet,coverage:renderCoverage})[v]()}
  if(v==="map")fit();
  Notes.refresh();
}
$(".tabs").innerHTML=VIEWS.map(v=>`<button role="tab" data-v="${v[0]}">${v[1]}</button>`).join("");
$(".tabs").addEventListener("click",e=>{const b=e.target.closest("button");if(b)go(b.dataset.v)});
const isDark=()=>{const t=document.documentElement.dataset.theme;return t?t==="dark":matchMedia("(prefers-color-scheme:dark)").matches};
const labelTheme=()=>{$("#theme").textContent=isDark()?"پوستهٔ روشن":"پوستهٔ تیره"};
$("#theme").onclick=()=>{S.theme=document.documentElement.dataset.theme=isDark()?"light":"dark";save();labelTheme()};
if(S.theme)document.documentElement.dataset.theme=S.theme;
labelTheme();

const lessonRow=(w,current)=>`<li><button data-w="${w.n}"${w.n===current?' aria-current="true"':""}><span class="num">${fa(w.n)}</span><span>${esc(w.title)}</span>${S.read[w.n]?'<span class="done-mark" aria-label="خوانده شده">✓</span>':"<span></span>"}</button></li>`;
const openOnClick=root=>$$("[data-w]",root).forEach(b=>b.onclick=()=>openWeek(+b.dataset.w));

/* Introduction */
function renderIntro(){
  const read=D.filter(w=>S.read[w.n]).length,next=D.find(w=>!S.read[w.n]);
  const facts=[["pages","صفحهٔ منبع"],["lessons","درس"],["exercises","تمرین حل‌شده"],["simulations","شبیه‌سازی"],["figures","شکل منبع"]].filter(([k])=>INTRO[k]);
  const parts=INTRO.path&&INTRO.path.length?INTRO.path:[{title:"درس‌ها",text:"",lessons:D.map(w=>w.n)}];
  const v=$("#v-intro");
  v.innerHTML=`<div class="page"><h1>${esc(META.title||"")}</h1>${INTRO.about||""}
  <dl class="facts">${facts.map(([k,label])=>`<div><dt>${label}</dt><dd>${fa(INTRO[k])}</dd></div>`).join("")}</dl>
  <button class="btn primary" data-w="${next?next.n:FIRST}">${read===0?"شروع مطالعه":next?"ادامه از درس "+fa(next.n):"مرور از ابتدا"}</button>
  <h2>ساختار مطالب</h2>${read?`<p>${fa(read)} درس از ${fa(D.length)} درس را خوانده‌اید.</p>`:""}
  ${parts.map(p=>`<section class="part"><div><h3>${p.title}</h3>${p.text?`<p>${p.text}</p>`:""}</div><ol class="lessons">${p.lessons.map(n=>lessonRow(WK(n))).join("")}</ol></section>`).join("")}
  <h2>روش استفاده</h2>${INTRO.use||""}<p>برای هایلایت یا یادداشت، بخشی از متن را انتخاب کنید. برای ویرایش یا پاک کردن، روی هایلایت بزنید. فهرست همه را دکمهٔ «یادداشت‌ها» در بالای صفحه نشان می‌دهد.</p>${INTRO.footnotes?`<section class="study-footnotes"><h2>پاورقی نام‌ها و اصطلاحات</h2>${INTRO.footnotes}</section>`:""}</div>`;
  openOnClick(v);
}

/* Mind map */
const M={root:null,all:{},sel:null,T:{x:0,y:0,k:1},q:""};
const measureCtx=document.createElement("canvas").getContext("2d");
function textW(t,d){measureCtx.font=d===0?"700 16px Vazirmatn,Inter,Tahoma,Arial,sans-serif":d===1?"600 14px Vazirmatn,Inter,Tahoma,'Segoe UI',Arial,sans-serif":`${d===2?600:500} 13px Vazirmatn,Inter,Tahoma,'Segoe UI',Arial,sans-serif`;return measureCtx.measureText(t).width}
const clip=(t,max)=>t.length>max?t.slice(0,max).replace(/\s+\S*$/,"")+"…":t;
function buildTree(){
const mk=(t,d,depth,parent,id,w,th)=>{const n={id,t,d:d||"",depth,parent,w,th,c:[],open:false};M.all[id]=n;return n};
M.root=mk(clip(META.title,48),META.title||"",0,null,"r",0,Object.keys(THEMES)[0]||"t1");M.root.open=true;
D.forEach(w=>{const wn=mk(clip(`${fa(w.n)}. ${w.title}`,48),w.idea,1,M.root,`w${w.n}`,w.n,w.th);M.root.c.push(wn);
w.map.forEach((t,i)=>{const tn=mk(clip(t[0],46),t[1],2,wn,`w${w.n}t${i}`,w.n,w.th);wn.c.push(tn);
(t[2]||[]).forEach((l,j)=>tn.c.push(mk(clip(l[0],46),l[1],3,tn,`w${w.n}t${i}l${j}`,w.n,w.th)))})});
const f=M.all["w"+FIRST];if(f)f.open=true;}
const NH=d=>d===0?44:d===1?34:28, GAPY=6, GAPX=44;
const nodeW=n=>Math.max(Math.ceil(textW(n.t,n.depth))+(n.c.length&&n.depth>0?52:22),40);
function spanH(n){if(!n.open||!n.c.length)return NH(n.depth);return Math.max(NH(n.depth),n.c.reduce((s,c)=>s+spanH(c)+GAPY,-GAPY))}
function place(n,x,top,side){const h=spanH(n);n.w0=nodeW(n);n.h0=NH(n.depth);n.cy=top+h/2;n.x0=side>0?x:x-n.w0;n.side=side;
if(n.open){let y=top;const inner=n.c.reduce((s,c)=>s+spanH(c)+GAPY,-GAPY);y=top+(h-inner)/2;n.c.forEach(c=>{place(c,side>0?n.x0+n.w0+GAPX:n.x0-GAPX,y,side);y+=spanH(c)+GAPY})}}
function layout(){const r=M.root,w=nodeW(r);r.w0=w;r.h0=44;r.x0=-w/2;r.cy=0;r.side=0;
const half=Math.ceil(r.c.length/2),R=r.c.slice(0,half),L=r.c.slice(half),total=a=>a.reduce((s,c)=>s+spanH(c)+14,-14);
let y=-total(R)/2;R.forEach(c=>{place(c,w/2+70,y,1);y+=spanH(c)+14});
y=-total(L)/2;L.forEach(c=>{place(c,-w/2-70,y,-1);y+=spanH(c)+14});}
function visible(n,o=[]){o.push(n);if(n.open)n.c.forEach(c=>visible(c,o));return o}
function drawMap(){layout();const ns=visible(M.root);let links="",nodes="";
ns.forEach(n=>{if(n.parent){const p=n.parent,x1=p.side===0?(n.side>0?p.x0+p.w0:p.x0):(n.side>0?p.x0+p.w0:p.x0),x2=n.side>0?n.x0:n.x0+n.w0,mx=(x1+x2)/2;
links+=`<path class="lk" style="${tc(n.th)}" d="M${x1} ${p.cy}C${mx} ${p.cy} ${mx} ${n.cy} ${x2} ${n.cy}"/>`}
const cls=["n",`d${n.depth}`,n.c.length?"":"leaf",M.sel===n?"sel":"",M.q&&matches(n)?"hit":""].join(" ");
const tx=n.depth===0?n.w0/2:11,anchor=n.depth===0?"middle":"end";
const badge=n.c.length&&n.depth>0?`<text class="badge" x="${n.w0-10}" y="${n.h0/2}" text-anchor="end">${n.open?"–":"+"+fa(n.c.length)}</text>`:"";
nodes+=`<g class="${cls}" data-id="${n.id}" tabindex="0" role="button" aria-label="${esc(n.t)}" style="${tc(n.th)}" transform="translate(${n.x0} ${n.cy-n.h0/2})"><rect width="${n.w0}" height="${n.h0}" rx="${n.depth<2?6:4}"/><text x="${tx}" y="${n.h0/2}" text-anchor="${anchor}" direction="rtl">${esc(n.t)}</text>${badge}</g>`});
$("#vp").innerHTML=links+nodes;applyT();}
const normalizeSearch = value => value.normalize("NFKC").toLowerCase()
  .replace(/[يى]/g, "ی").replace(/ك/g, "ک").replace(/[\s\u200c]/g, "")
  .replace(/[۰-۹٠-٩]/g, d => String(d.charCodeAt(0) & 15));
const matches=n=>{const q=normalizeSearch(M.q);return q&&(normalizeSearch(n.t).includes(q)||normalizeSearch(n.d).includes(q))};
function applyT(){const{x,y,k}=M.T;$("#vp").setAttribute("transform",`translate(${x} ${y}) scale(${k})`)}
function fit(){const svg=$("#mapsvg");if(!svg||!M.root)return;const r=svg.getBoundingClientRect();if(!r.width)return;layout();const ns=visible(M.root);
let a=1e9,b=-1e9,c=1e9,d=-1e9;ns.forEach(n=>{a=Math.min(a,n.x0);b=Math.max(b,n.x0+n.w0);c=Math.min(c,n.cy-n.h0/2);d=Math.max(d,n.cy+n.h0/2)});
const pad=64,raw=Math.min((r.width-40)/(b-a),(r.height-pad*2)/(d-c),1.05),k=Math.max(raw,r.width<620?.42:.6),tall=(d-c)*k>r.height-pad*2;M.T={k,x:r.width/2-(a+b)/2*k,y:tall?pad-c*k:r.height/2-(c+d)/2*k+8};applyT()}
function panel(n){const p=$("#panel");if(!n){p.classList.add("empty");p.innerHTML=`<h3>کار با نقشه</h3><ul class="tiplist"><li>روی هر گره بزنید تا شاخه‌هایش باز شود و توضیح آن را ببینید.</li><li>نقشه را با کشیدن جابه‌جا کنید. با چرخ ماوس یا دو انگشت بزرگ و کوچک می‌شود.</li></ul>`;return}
p.classList.remove("empty");const path=[];for(let x=n;x;x=x.parent)path.unshift(x.t.replace(/\s\s/," "));
p.innerHTML=`<div class="crumb">${esc(path.slice(1,-1).join(" / ")||"نقشهٔ مفاهیم")}</div><h3>${esc(n.t)}</h3>${n.d?`<p>${esc(n.d)}</p>`:n.c.length?`<p>${fa(n.c.length)} زیرشاخه دارد.</p>`:""}
${n.w?`<div class="row"><button class="btn" data-open="${n.w}">رفتن به درس ${fa(n.w)}</button></div>`:""}`;
$$("[data-open]",p).forEach(b=>b.onclick=()=>openWeek(+b.dataset.open));}
function clickNode(n){M.sel=n;if(n.c.length&&n.depth>0)n.open=!n.open;panel(n);drawMap()}
function setAll(open){Object.values(M.all).forEach(n=>{if(n.depth>0)n.open=open});drawMap();fit()}
function initMap(){buildTree();
const v=$("#v-map");v.innerHTML=`<div class="mapstage"><svg id="mapsvg" role="application" aria-label="نقشهٔ مفاهیم درس"><g id="vp"></g></svg>
<div class="tool"><input class="field" id="mapq" placeholder="جست‌وجو در نقشه" aria-label="جست‌وجو در نقشه"><button class="btn" id="mExp">باز کردن همه</button><button class="btn" id="mCol">بستن شاخه‌ها</button><button class="btn" id="mFit">نمایش کل نقشه</button></div></div><aside class="panel empty" id="panel"></aside>`;
panel(null);$("#panel").classList.remove("empty");if(innerWidth<=900)$("#panel").classList.add("empty");
drawMap();
const svg=$("#mapsvg"),pts=new Map();let moved=false,start=null,pinch=0;
svg.addEventListener("pointerdown",e=>{pts.set(e.pointerId,[e.clientX,e.clientY]);moved=false;start=[e.clientX,e.clientY,M.T.x,M.T.y];if(pts.size===2){const[a,b]=[...pts.values()];pinch=Math.hypot(a[0]-b[0],a[1]-b[1])}});
svg.addEventListener("pointermove",e=>{if(!pts.has(e.pointerId))return;pts.set(e.pointerId,[e.clientX,e.clientY]);
if(pts.size===2){const[a,b]=[...pts.values()],d=Math.hypot(a[0]-b[0],a[1]-b[1]);const r=svg.getBoundingClientRect();zoomAt((a[0]+b[0])/2-r.left,(a[1]+b[1])/2-r.top,d/pinch);pinch=d;moved=true;return}
const dx=e.clientX-start[0],dy=e.clientY-start[1];if(Math.abs(dx)+Math.abs(dy)>5){moved=true;svg.classList.add("drag");if(!svg.hasPointerCapture(e.pointerId))svg.setPointerCapture(e.pointerId)}
if(moved){M.T.x=start[2]+dx;M.T.y=start[3]+dy;applyT()}});
const up=e=>{pts.delete(e.pointerId);svg.classList.remove("drag");if(!moved&&e.type==="pointerup"){const g=e.target.closest&&e.target.closest(".n");if(g)clickNode(M.all[g.dataset.id])}};
svg.addEventListener("pointerup",up);svg.addEventListener("pointercancel",up);
const zoomAt=(x,y,f)=>{const k=Math.min(2.5,Math.max(.15,M.T.k*f)),r=k/M.T.k;M.T.x=x-(x-M.T.x)*r;M.T.y=y-(y-M.T.y)*r;M.T.k=k;applyT()};
svg.addEventListener("wheel",e=>{e.preventDefault();const r=svg.getBoundingClientRect();zoomAt(e.clientX-r.left,e.clientY-r.top,e.deltaY<0?1.12:.89)},{passive:false});
svg.addEventListener("keydown",e=>{if((e.key==="Enter"||e.key===" ")&&e.target.closest(".n")){e.preventDefault();const id=e.target.closest(".n").dataset.id;clickNode(M.all[id]);$(`.n[data-id="${id}"]`)?.focus()}});
$("#mExp").onclick=()=>setAll(true);$("#mCol").onclick=()=>{setAll(false);M.sel=null};$("#mFit").onclick=fit;
$("#mapq").oninput=e=>{M.q=e.target.value.trim().toLowerCase();if(M.q.length>1){Object.values(M.all).forEach(n=>{if(matches(n))for(let x=n.parent;x;x=x.parent)x.open=true})}else M.q="";drawMap();if(M.q)fit()};
addEventListener("resize",()=>{if(!$("#v-map").hidden)fit()});fit();}

/* Lessons */
let curWeek=(S.last&&WK(S.last))?S.last:FIRST,clozeOn=false,query="";
const plain=(()=>{const cache={};return w=>cache[w.n]||(cache[w.n]=normalizeSearch(new DOMParser().parseFromString([w.title,w.idea_html||w.idea,...w.sections.map(s=>s.h+" "+s.b),w.exercise_section||""].join(" ").replace(/data-study-model="[^"]*"/g,""),"text/html").body.textContent))})();
function openWeek(n){curWeek=n;if(rendered.guide)drawWeek();go("guide");$(".gmain").scrollTop=0;$("#v-guide .guide").scrollTop=0}
function renderGuide(){drawWeek()}
function lessonList(){
  const q=normalizeSearch(query),found=q.length>1?D.filter(w=>plain(w).includes(q)):D;
  return found.length?found.map(w=>lessonRow(w,curWeek)).join(""):'<li class="empty">در متن درس‌ها پیدا نشد.</li>';
}
function drawWeek(){
  const v=$("#v-guide"),w=WK(curWeek);S.last=curWeek;save();
  const parts=w.sections.map((s,i)=>[`s${i}`,s.h,s.b,""]);
  if((w.traps_html||[]).length)parts.push(["traps","خطاهای رایج",`<ul>${w.traps_html.map(t=>`<li>${t}</li>`).join("")}</ul>`,"trap"]);
  if(w.exercise_section)parts.push(["exercises","تمرین‌ها",w.exercise_section,"sec study-exercises"]);
  if(w.footnotes)parts.push(["notes","پاورقی نام‌ها و اصطلاحات",w.footnotes,"sec study-footnotes"]);
  const strip=h=>h.replace(/<sup\b[\s\S]*?<\/sup>/g,"");
  const hasTerms=w.sections.some(s=>/<b>/.test(s.b)),step=n=>WK(n)?`<button class="btn" data-w="${n}">`:"";
  v.innerHTML=`<div class="guide"><details class="side"${innerWidth>900?" open":""}><summary>فهرست درس‌ها</summary><input class="field" type="search" id="find" placeholder="جست‌وجو در متن درس‌ها" aria-label="جست‌وجو در متن درس‌ها" value="${esc(query)}"><ol class="lessons" id="lessonList">${lessonList()}</ol></details>
  <div class="gmain"><article class="gwrap${clozeOn?" cloze":""}" id="gw"><header><div class="wk">درس ${fa(w.n)} از ${fa(LAST)}</div><h1>${w.title_html||esc(w.title)}</h1></header>
  <div class="idea">${w.idea_html||esc(w.idea)}</div>
  <div class="row"><button class="btn${S.read[w.n]?" good":""}" id="readBtn" aria-pressed="${!!S.read[w.n]}">${S.read[w.n]?"✓ خوانده شد":"این درس را خواندم"}</button>${hasTerms?`<button class="btn" id="clozeBtn" aria-pressed="${clozeOn}">پنهان کردن واژه‌های کلیدی</button>`:""}</div>
  ${parts.map(([id,h,b,cls])=>`<section class="${cls||"sec"}" id="lesson-${id}"><h2>${h}</h2>${b}</section>`).join("")}
  <nav class="row spread pager" aria-label="درس قبل و بعد">${WK(w.n-1)?`<button class="btn" data-w="${w.n-1}">درس قبل: ${esc(WK(w.n-1).title)}</button>`:"<span></span>"}${WK(w.n+1)?`<button class="btn primary" data-w="${w.n+1}">درس بعد: ${esc(WK(w.n+1).title)}</button>`:""}</nav></article>
  <nav class="outline" aria-label="بخش‌های این درس"><ol>${parts.map(([id,h])=>`<li><a href="#lesson-${id}">${strip(h)}</a></li>`).join("")}</ol></nav></div></div>`;
  openOnClick(v);
  $("#find").oninput=e=>{query=e.target.value;$("#lessonList").innerHTML=lessonList();openOnClick($("#lessonList"))};
  if(hasTerms)$("#clozeBtn").onclick=()=>{clozeOn=!clozeOn;$("#gw").classList.toggle("cloze",clozeOn);$("#clozeBtn").setAttribute("aria-pressed",clozeOn);$$(".sec b.rev").forEach(b=>b.classList.remove("rev"))};
  $("#readBtn").onclick=e=>{const on=S.read[w.n]=!S.read[w.n],b=e.currentTarget;save();b.classList.toggle("good",on);b.setAttribute("aria-pressed",on);b.textContent=on?"✓ خوانده شد":"این درس را خواندم";$("#lessonList").innerHTML=lessonList();openOnClick($("#lessonList"))};
  mountStudySimulations(v);
  mountStages(v);
  watchOutline(v);
  $(".outline").onclick=e=>{const a=e.target.closest("a");if(a){e.preventDefault();document.getElementById(a.getAttribute("href").slice(1)).scrollIntoView({block:"start"})}};
  $("#gw").addEventListener("click",e=>{
    const note=e.target.closest(".study-note-ref a, .study-note-back");
    if(note){
      const target=document.getElementById(note.getAttribute("href").slice(1));
      if(target){
        e.preventDefault();
        const details=target.closest("details");
        if(details)details.open=true;
        target.focus({preventScroll:true});
        target.scrollIntoView({block:"center"});
      }
      return;
    }
    const term=e.target.closest(".sec b");
    if(term&&clozeOn)term.classList.toggle("rev");
  });
}
function watchOutline(v){
  const links=new Map($$(".outline a",v).map(a=>[a.getAttribute("href").slice(1),a])),shown=new Set();
  const watcher=new IntersectionObserver(entries=>{
    entries.forEach(e=>e.isIntersecting?shown.add(e.target.id):shown.delete(e.target.id));
    const first=[...links.keys()].find(id=>shown.has(id));
    if(first)links.forEach((a,id)=>a.setAttribute("aria-current",id===first));
  },{root:innerWidth>900?$(".gmain",v):null,rootMargin:"0px 0px -55% 0px"});
  links.forEach((_,id)=>watcher.observe(document.getElementById(id)));
}

/* Exercises: reveal hints, then the solution one step at a time */
function mountStages(view){
  for(const box of $$(".study-staged",view)){
    const hints=$$(".study-hints>li",box),steps=$$(".study-solution>.study-steps>li",box),tools=document.createElement("div");
    let h=0,s=0;
    tools.className="stage-tools";
    box.append(tools);
    const show=(list,count)=>list.forEach((li,i)=>{li.classList.toggle("stage-new",i===count-1);li.hidden=i>=count});
    const draw=()=>{
      show(hints,h);show(steps,s);
      const hintList=$(".study-hints",box);if(hintList)hintList.hidden=!h;
      $(".study-solution",box).hidden=!s;
      tools.innerHTML=(h<hints.length&&!s?`<button class="btn" data-do="hint">راهنمایی ${fa(h+1)} از ${fa(hints.length)}</button>`:"")
        +(s<steps.length?`<button class="btn" data-do="step">${s?`گام ${fa(s+1)} از ${fa(steps.length)}`:"گام اول حل"}</button><button class="btn" data-do="all">نمایش کامل حل</button>`:"")
        +(h||s?'<button class="btn" data-do="reset">پنهان کردن</button>':"");
    };
    tools.onclick=e=>{
      const action=e.target.dataset.do;if(!action)return;
      if(action==="hint")h++;else if(action==="step")s++;else if(action==="all")s=steps.length;else h=s=0;
      draw();
      ($(`[data-do="${action}"]`,tools)||$("button",tools)).focus({preventScroll:true});
    };
    /* A note inside a closed stage opens the stages up to it. */
    box.reveal=target=>{const hint=hints.findIndex(li=>li.contains(target)),step=steps.findIndex(li=>li.contains(target));h=Math.max(h,hint+1);s=Math.max(s,step+1);draw()};
    draw();
  }
}

/* Review sheet and source coverage */
function renderSheet(){
  const v=$("#v-sheet"),rich=C.confuse_html||[];
  v.innerHTML=`<div class="page"><h1>برگهٔ مرور</h1><p>نتیجهٔ اصلی هر درس، به همان ترتیب درس‌نامه.</p><dl class="sheet">${CONFUSE.map((c,i)=>{const r=rich[i];return `<div><dt><button data-w="${D[i]?D[i].n:FIRST}">${r?r[0].replace(/<sup\b[\s\S]*?<\/sup>/g,""):esc(c[0])}</button></dt><dd>${r?r[1].replace(/<sup\b[\s\S]*?<\/sup>/g,""):esc(c[1])}</dd></div>`}).join("")}</dl></div>`;
  openOnClick(v);
}
function renderCoverage(){
  const v=$("#v-coverage"),missing=COVERAGE.filter(p=>!p.lessons.length&&!p.excluded.length).length;
  v.innerHTML=`<div class="page"><h1>پوشش منبع</h1><p>${missing?`برای ${fa(missing)} صفحه از ${fa(COVERAGE.length)} صفحهٔ فایل مرجع درسی ثبت نشده است.`:C.audited?`محتوای همهٔ ${fa(COVERAGE.length)} صفحهٔ فایل مرجع بررسی شده است.`:`هر ${fa(COVERAGE.length)} صفحهٔ فایل مرجع دست‌کم به یک درس پیوند دارد یا کنار گذاشتن آن توضیح داده شده است.`} جدول زیر نشان می‌دهد هر صفحه در کدام درس تدریس شده و چه بخش‌هایی کنار گذاشته شده‌اند.</p>
  <div class="study-table"><table class="cover-table"><thead><tr><th scope="col">صفحه</th><th scope="col">درس‌ها</th><th scope="col">کنارگذاشته‌شده</th></tr></thead><tbody>${COVERAGE.map(p=>`<tr><td>${pdfLink(p.p,"صفحهٔ "+fa(p.p))}</td><td>${p.lessons.length?p.lessons.map(n=>`<button class="link" data-w="${n}">${fa(n)}. ${esc(WK(n).title)}</button>`).join("<br>"):'<span class="none">ثبت نشده</span>'}</td><td>${p.excluded.map(esc).join("، ")||(C.audited?"ندارد":"ثبت نشده")}</td></tr>`).join("")}</tbody></table></div></div>`;
  openOnClick(v);
}

/* Local numeric simulations. Formula nodes are validated when publishing. */
const SIM_OPERATIONS = {
  "+": (a, b) => a + b,
  "-": (a, b) => a - b,
  "*": (a, b) => a * b,
  "/": (a, b) => a / b,
  "**": (a, b) => a ** b,
  positive: a => a,
  negative: a => -a,
  abs: Math.abs,
  sqrt: Math.sqrt,
  log: Math.log,
  exp: Math.exp,
  min: Math.min,
  max: Math.max,
  step: a => a >= 0 ? 1 : 0
};

function simulationValue(node, variables) {
  if (typeof node === "number") return node;
  if (typeof node === "string") return variables[node];
  const [operation, ...args] = node;
  return SIM_OPERATIONS[operation](...args.map(arg => simulationValue(arg, variables)));
}

function simulationElement(parent, tag, attributes, value) {
  const child = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, attr] of Object.entries(attributes)) child.setAttribute(name, attr);
  if (value !== undefined) child.textContent = value;
  parent.append(child);
}

/* Round tick values, so that the axis can be read without a calculator. */
function niceTicks(low, high, count) {
  const raw = (high - low) / count, power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map(m => m * power).find(s => s >= raw * .999);
  const ticks = [];
  for (let i = Math.ceil(low / step - 1e-9); i * step <= high + step * 1e-9; i++) ticks.push(+(i * step).toPrecision(12));
  return ticks;
}

/* A narrow screen gets a narrower drawing, so that axis numbers keep a readable size. */
const plotFrame = chart => chart.clientWidth && chart.clientWidth < 460 ? {width: 370, left: 48, right: 360, top: 14, bottom: 248, ticks: 4} : {width: 612, left: 62, right: 600, top: 14, bottom: 268, ticks: 6};
function drawSimulation(chart, model, variables, selected, format) {
  const [minX, maxX, step] = model.domain;
  const intervals = model.discrete ? Math.round((maxX - minX) / step) : 200;
  const values = model.series.map(formula => Array.from({length: intervals + 1}, (_, i) => {
    const x = i === intervals ? maxX : minX + i * (model.discrete ? step : (maxX - minX) / intervals);
    return [x, simulationValue(formula, {...variables, [model.axis]: x})];
  }));
  let low, high;
  if (model.yRange) [low, high] = model.yRange;
  else {
    const ys = [...values.flat().map(point => point[1]), ...selected].filter(Number.isFinite);
    low = ys.length ? Math.min(...ys) : -1;
    high = ys.length ? Math.max(...ys) : 1;
    const spread = high - low, size = Math.max(Math.abs(low), Math.abs(high));
    if (spread <= size * 1e-9) { low -= size * .5 || 1; high += size * .5 || 1; }
    else {
      if (low > 0 && low < spread * .4) low = 0; else if (low !== 0) low -= spread * .06;
      if (high < 0 && -high < spread * .4) high = 0; else if (high !== 0) high += spread * .06;
    }
  }
  const {width, left, right, top, bottom, ticks} = plotFrame(chart);
  const sx = x => left + (x - minX) / (maxX - minX) * (right - left);
  const sy = y => bottom - (y - low) / (high - low) * (bottom - top);
  chart.setAttribute("viewBox", `0 0 ${width} ${bottom + 28}`);
  chart.replaceChildren();
  for (const y of niceTicks(low, high, 5)) {
    simulationElement(chart, "line", {x1: left, y1: sy(y), x2: right, y2: sy(y), class: y === 0 ? "sim-axes" : "sim-grid"});
    simulationElement(chart, "text", {x: left - 8, y: sy(y) + 4, "text-anchor": "end"}, format(y));
  }
  for (const x of niceTicks(minX, maxX, ticks)) {
    if (model.discrete && Math.abs((x - minX) / step - Math.round((x - minX) / step)) > 1e-6) continue;
    simulationElement(chart, "text", {x: sx(x), y: bottom + 20, "text-anchor": "middle"}, format(x));
  }
  simulationElement(chart, "path", {d: `M${left} ${bottom}H${right}`, class: "sim-axes"});
  (model.markers || []).forEach(formula => {
    const x = simulationValue(formula, variables);
    if (x >= minX && x <= maxX) simulationElement(chart, "line", {x1: sx(x), x2: sx(x), y1: top, y2: bottom, class: "sim-marker"});
  });
  const probeX = sx(variables[model.axis]);
  simulationElement(chart, "line", {x1: probeX, y1: top, x2: probeX, y2: bottom, class: "sim-probe"});
  const inside = y => Number.isFinite(y) && y >= low - (high - low) * 1e-6 && y <= high + (high - low) * 1e-6;
  values.forEach((points, index) => {
    let next = "M";
    const path = [], color = "sim-series-" + index;
    for (const [x, y] of points) {
      if (!inside(y)) { next = "M"; continue; }
      path.push(next + sx(x).toFixed(2) + " " + sy(y).toFixed(2));
      next = "L";
    }
    simulationElement(chart, "path", {d: path.join(" "), class: "sim-line " + color});
    if (model.discrete) for (const [x, y] of points) if (inside(y)) simulationElement(chart, "circle", {cx: sx(x), cy: sy(y), r: 3, class: "sim-point " + color});
  });
  selected.forEach((y, index) => {
    if (inside(y)) simulationElement(chart, "circle", {cx: probeX, cy: sy(y), r: 5.5, class: "sim-point sim-series-" + index});
  });
}

function mountStudySimulations(view) {
  const digits = new Intl.NumberFormat("fa-IR", {maximumSignificantDigits: 4});
  const scientific = new Intl.NumberFormat("fa-IR", {notation: "scientific", maximumSignificantDigits: 3});
  const format = value => {
    if (!Number.isFinite(value)) return "تعریف‌نشده";
    const magnitude = Math.abs(value);
    if (magnitude < 1e-9) value = 0;
    return (magnitude >= 1e6 || (magnitude >= 1e-9 && magnitude < 1e-3) ? scientific : digits).format(value).replace(/\u200e?−|\u200e?-/g, "−");
  };
  for (const figure of view.querySelectorAll(".study-simulation")) {
    const model = JSON.parse(figure.dataset.studyModel);
    const sliders = $$("input[data-variable]", figure);
    const outputs = $$(".sim-results output", figure), readouts = $$(".sim-readouts output", figure), marked = $$(".sim-markers output", figure);
    const chart = $(".sim-chart", figure);
    const axis = sliders.find(input => input.dataset.variable === model.axis);
    const redraw = () => {
      const variables = Object.fromEntries(sliders.map(input => {
        const value = input.valueAsNumber;
        input.parentElement.querySelector("output").textContent = format(value);
        return [input.dataset.variable, value];
      }));
      const selected = model.series.map(formula => simulationValue(formula, variables));
      const fill = (nodes, formulas) => nodes.forEach((node, i) => { node.textContent = format(simulationValue(formulas[i], variables)); });
      fill(outputs, model.series); fill(readouts, model.readouts || []); fill(marked, model.markers || []);
      drawSimulation(chart, model, variables, selected, format);
    };
    sliders.forEach(input => input.addEventListener("input", redraw));
    $(".sim-reset", figure).addEventListener("click", () => {
      sliders.forEach(input => { input.value = input.defaultValue; });
      redraw();
    });
    $$("[data-preset]", figure).forEach(button => button.addEventListener("click", () => {
      for (const [name, value] of Object.entries(model.presets[+button.dataset.preset])) {
        sliders.find(input => input.dataset.variable === name).value = value;
      }
      redraw();
    }));
    /* Point at the chart to read values at that place on the axis. */
    const point = event => {
      const box = chart.getBoundingClientRect(), frame = plotFrame(chart), x = (event.clientX - box.left) / box.width * frame.width;
      const share = Math.min(1, Math.max(0, (x - frame.left) / (frame.right - frame.left)));
      axis.value = model.domain[0] + share * (model.domain[1] - model.domain[0]);
      redraw();
    };
    chart.addEventListener("pointerdown", event => { chart.setPointerCapture(event.pointerId); point(event); });
    chart.addEventListener("pointermove", event => { if (chart.hasPointerCapture(event.pointerId)) point(event); });
    redraw();
    new ResizeObserver(redraw).observe($(".sim-stage", figure) || figure);
  }
}

Notes.init();
go((location.hash||"#intro").slice(1));
if (document.fonts) {
  Promise.all([
    document.fonts.load("700 16px Vazirmatn", "درس‌نامه"),
    document.fonts.load("700 16px Inter", "Study")
  ]).then(() => {
    const map = $("#v-map");
    if (M.root && map && !map.hidden) { drawMap(); fit(); }
  }, () => {});
}
