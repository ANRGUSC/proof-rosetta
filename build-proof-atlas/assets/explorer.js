"use strict";
const data = JSON.parse(document.querySelector("#atlas-data").textContent);
const claims = new Map(data.claims.map(c => [c.id,c]));
const views = {english:"Plain English", paper:"Paper", lamport:"Lamport proof", lean:"Lean"};
const pane = document.querySelector("#content");
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function link(text, href, cls) {
  const a = el("a",text,cls); a.href = href; return a;
}
function route(id,view="english",graph=false) {
  return location.pathname+"#/"+(graph?"graph/":"claim/")+encodeURIComponent(id)+(graph?"":"?view="+view);
}
function locationState() {
  const [path,query] = location.hash.slice(1).split("?");
  let id; try {id = decodeURIComponent(path.replace(/^\/(graph|claim)\//,""));} catch { id=""; }
  const view = new URLSearchParams(query).get("view");
  return {id:id || data.focus || data.claims[0]?.id, view:Object.hasOwn(views,view)?view:"english", graph:path.startsWith("/graph/")};
}
function rich(text,tag="p") {
  const p=el(tag);
  for (const part of (text || "").split(/(\$[^$\n]+\$)/g)) {
    if (part.startsWith("$") && part.endsWith("$") && window.katex) {
      const span=el("span"); katex.render(part.slice(1,-1),span,{throwOnError:false,output:"htmlAndMathml",trust:false,macros:data.macros||{}}); p.append(span);
    } else p.append(document.createTextNode(part));
  }
  return p;
}
function fillList(selected) {
  const list=document.querySelector("#claim-list"), term=document.querySelector("#search").value.toLowerCase().trim();
  list.replaceChildren();
  for (const c of claims.values()) {
    const terms = [c.reference,c.title,c.id,c.audit_bindings?.expected,c.draft_search?.outcome,
      c.draft_search?.retrieval,c.draft_search?.strategy,c.comparison_status,c.verification.label];
    if (!terms.join(" ").toLowerCase().includes(term)) continue;
    const a=link("",route(c.id),"claim-choice");
    a.append(el("small",c.reference),el("span",c.title));
    if(c.verification.strategy_badge || c.verification.axiom_ledger?.length) a.append(el("small",c.verification.label,"status"));
    else if(c.verification.evidence) a.append(el("small","✓ Machine verified on GitHub","verified-badge"));
    else a.append(el("small", [c.verification.label, c.verification.remote].filter(Boolean).join(" · ")));
    if(c.verification.approval) a.append(el("small",c.verification.approval,c.verification.approved?"approval approved":"approval"));
    if(c.draft_search) a.append(el("small","Draft search · "+c.draft_search.outcome,"draft-link"));
    if(c.id===selected) a.setAttribute("aria-current","page");
    list.append(a);
  }
  if (!list.childElementCount) list.append(el("p","No matching claims."));
}
function relations(c, reverse=false) {
  return data.dependencies.filter(e=>reverse?e.prerequisite===c.id:e.claim===c.id);
}
function evidenceView(c) {
  const draft=c.draft_search, binding=c.audit_bindings;
  if(draft) {
    const note=el("section",null,"draft-note");
    note.append(el("strong","Draft search · "+draft.outcome));
    const facts=[];
    if(draft.strategy) facts.push(draft.strategy.replace("_"," ")+" search");
    if(draft.retrieval) facts.push(draft.retrieval+" retrieval");
    for(const [key,label] of [["attempts","Attempts"],["cycles","Cycles"],["premise_count","Premises retrieved"]]){
      if(draft[key]!==undefined) facts.push(label+" "+draft[key]);
    }
    if(draft.elapsed_ms!==undefined) facts.push("Final search "+draft.elapsed_ms+" ms");
    if(facts.length) note.append(el("p",facts.join(" · ")));
    note.append(el("p","This run targeted the same statement. A draft alone cannot establish a proof or a refutation."),
      link("Run details","progress.html#draft-search"));
    pane.append(note);
  }
  if(binding) {
    const evidence=el("details",null,"audit-binding");
    evidence.append(el("summary","Statement and comparison · "+binding.expected),el("p",c.comparison_status));
    if(c.verification.needs_author_confirmation) evidence.append(el("p","Needs author confirmation."));
    for(const item of c.verification.needs_author_confirmation_via || []) {
      const line=el("p","Confirmation pending on ");
      line.append(link(item.reference,item.review_url));
      evidence.append(line);
    }
    const metrics=c.proof_metrics || {}, facts=[];
    for(const [key,label] of [["checked_lean_loc","Checked lines"],["reachable_local_theorems","Local theorems"],
                             ["reachable_local_defs","Local definitions"]]) {
      if(metrics[key]!==undefined) facts.push(label+" "+metrics[key]);
    }
    if(facts.length) evidence.append(el("p",facts.join(" · ")));
    if(c.audit_scope) evidence.append(el("p",[c.audit_scope,c.axiom_profile].filter(Boolean).join(" · ")));
    for(const [key,label] of [["toolchain","Toolchain"],["statement","Statement SHA-256"],
                              ["paper","Manuscript binding"],["manifest","Lake manifest SHA-256"]]){
      if(binding[key]){
        const line=el("p");
        line.append(el("b",label+" "),el("code",binding[key]));
        evidence.append(line);
      }
    }
    for(const item of c.unfolded_signatures || []) {
      evidence.append(el("p",item.name+" · "+item.file),el("pre",item.pp_no_notation));
    }
    evidence.append(link("Review the readings side by side",c.verification.review_url));
    pane.append(evidence);
  }
  const edges=relations(c);
  if(edges.length) {
    const details=el("details",null,"audit-binding");
    details.append(el("summary","Prerequisites · "+edges.length));
    for(const edge of edges) {
      const dep=claims.get(edge.prerequisite);
      const line=el("p");
      line.append(link(dep.reference+" · "+dep.title,route(dep.id,"lean")),
        document.createTextNode(" · "+edge.grounding_label+" · "+dep.verification.label));
      if(edge.lean_refs?.length) line.append(el("br"),el("code",edge.lean_refs.join(", ")));
      details.append(line);
    }
    pane.append(details);
  }
}
function proofView(c,view) {
  pane.append(el("small",c.reference),el("h2",c.title));
  const live=el("div",null,"reader-activity");
  live.dataset.claim=c.id;
  live.append(el("span",null,"claim-activity"));
  pane.append(live);
  const v=c.verification;
  if(v.review_url) pane.append(link("Review this claim",v.review_url,"graph-link"),document.createTextNode(" · "));
  for(const [key,title] of [["stronger_result","Lean proves more"],["author_scope","Author’s scope note"]]){
    if(v[key]){
      const note=el("aside",null,"scope-note");
      note.append(el("strong",title),el("p",v[key]));
      pane.append(note);
    }
  }
  if(v.refutation){
    const r=v.refutation, note=el("aside",null,"scope-note");
    note.append(el("strong","Formal statement refuted in Lean"),
      el("p",r.declaration+" proves ¬ "+r.expected),el("p",r.case),
      link("Read the negation audit",r.log));
    pane.append(note);
  }
  if(v.strategy_badge){
    const note=el("aside",null,"scope-note");
    note.append(el("strong",v.strategy_badge),el("p",v.strategy_note));
    for(const [key,label] of [["manuscript_approach","Manuscript approach"],["lean_approach","Lean approach"],["pivot_point","Pivot point"]]){
      if(v.strategy_diff[key]) note.append(el("b",label),el("p",v.strategy_diff[key]));
    }
    if(v.proof_alignment==="statement_only_accepted") note.append(el("p","Author accepted as statement-verified."));
    pane.append(note);
  }
  if(v.axiom_ledger?.length){
    pane.append(el("h3","Cited external axioms"));
    for(const row of v.axiom_ledger) pane.append(el("p",row.name+" · "+row.citation));
  }
  if(v.approval){
    // Two separate claims: Lean proved the formal statement; the author approved it as the paper's.
    const marks=el("div",null,"lean-checks");
    marks.append(el("span","✓ "+v.label,"status"),link(v.approval,v.review_url,"approval approved"));
    pane.append(marks);
  }
  if(v.evidence){
    const proof=el("div",null,"lean-checks");
    proof.append(link("✓ "+v.remote,v.url,"verified-badge"));
    proof.append(link("Verification record · "+v.commit.slice(0,7),v.evidence));
    if(v.artifact){
      const download=link("GitHub artifact (sign-in required)",v.artifact);
      download.dataset.artifactRecord=v.evidence;
      proof.append(download);
    }
    pane.append(proof);
  }
  pane.append(link("Show in dependency graph",route(c.id,"english",true),"graph-link"));
  const tabs=el("nav",null,"views");tabs.setAttribute("aria-label","Reading view");
  for(const [id,label] of Object.entries(views)){
    const a=link(label,route(c.id,id)); if(id===view) a.setAttribute("aria-current","page"); tabs.append(a);
  }
  pane.append(tabs);
  // Only the Lean view is tied to the checked proof; the readable views are written separately.
  if(view==="english" || view==="lamport") pane.append(el("p","Explanation, not machine-checked. The Lean view shows what Lean checked.","unchecked-note"));
  if(view==="english") {
    pane.append(el("h3","What the claim says"),rich(c.summary || "An English summary is pending. The manuscript view contains the source statement."));
    if(!v.refutation) pane.append(el("h3",c.kind==="conjecture"?"Open question":"High-level proof sketch"),rich(c.sketch || (c.kind==="conjecture"?"The manuscript presents this as a conjecture.":"A proof sketch has yet to be recorded.")));
  } else if(view==="paper"){
    const url="manuscript.pdf"+(c.page?"#page="+c.page:"");
    pane.append(link(c.page?"Open PDF at page "+c.page:"Open manuscript PDF",url));
    if(c.page){const frame=el("iframe");frame.title="Paper passage, page "+c.page;frame.src=url;pane.append(frame);}
    const details=el("details");details.open=!c.page;
    details.append(el("summary","Verbatim TeX · "+c.file+", line "+c.line),el("pre",c.excerpt));pane.append(details);
    if(c.differences!==undefined){
      // From the comparison the author reviews: each case that does not simply agree with the paper.
      pane.append(el("h3","Differences from the paper"));
      if(c.differences===null) pane.append(el("p","Differences not classified.","muted"));
      else if(!c.differences.length) pane.append(el("p","Every compared case agrees.","muted"));
      for(const d of c.differences||[]){
        const item=el("div",null,"proof-step");
        item.append(el("strong",d.kind+" · "+d.case),rich("Paper: "+d.paper),rich("Lean: "+d.lean),rich(d.why));
        pane.append(item);
      }
    }
  } else if(view==="lamport"){
    if(c.steps){
      pane.append(el("p",c.origin || "Structured proof","muted"));
      if(c.source_url && /^https?:\/\//.test(c.source_url)) pane.append(link("Source companion and mapping ledger",c.source_url));
      for(const line of c.steps.split(/\n\s*\n/)){
        const match=line.match(/^\*\*(.*?)\*\*\s*([\s\S]*)$/);
        if(match){const step=el("div",null,"proof-step");step.append(rich(match[1],"strong"),rich(match[2]));pane.append(step);}
        else pane.append(rich(line));
      }
    }
    if(c.structured){const note=el("details");note.open=!c.steps;note.append(el("summary","Pilot supplement"),el("pre",c.structured));pane.append(note);}
    if(!c.steps && !c.structured) pane.append(el("p",c.kind==="conjecture"?"This conjecture has no recorded proof.":"No structured argument has been imported yet."));
  } else {
    const checks=el("div",null,"lean-checks");
    checks.append(el("strong",c.verification.label));
    if(v.approval) checks.append(el("strong",v.approval));
    if(c.audit_log) checks.append(link("Declaration and axiom audit",c.audit_log));
    if(c.log) checks.append(link("Lean run log",c.log));
    if(v.remote && !v.evidence) checks.append(link(v.remote,v.url));
    pane.append(checks);
    evidenceView(c);
    if(c.correspondence_evidence) pane.append(correspondencePanel(c.correspondence_evidence));
    if(c.hypotheses){
      // The audit derived this proposition from the statement and checked the example proves it.
      const note=el("p","The hypotheses can hold. ","muted");
      note.append(el("code",c.hypotheses.declaration),document.createTextNode(" proves:"));
      pane.append(note,el("pre",c.hypotheses.proposition));
    } else if(c.audit_log) pane.append(el("p","No checked example shows the hypotheses can hold.","muted"));
    if(c.scope) pane.append(rich(c.scope));
    else if(!c.audit_bindings && !v.refutation && !c.audit_log) pane.append(el("p","No Lean formalization has been selected for this claim."));
    if(c.subproofs?.length){
      const list=el("ol");
      for(const part of c.subproofs){
        const item=el("li",part.title+" · "+part.status);
        if(part.declaration) item.append(document.createTextNode(" "),el("code",part.declaration));
        list.append(item);
      }
      pane.append(el("h3","Subproofs"),list);
    }
    if(c.minimality){
      const defs=el("details");
      defs.append(el("summary","Custom definitions in checked source files · "+c.minimality.count));
      for(const d of c.minimality.declarations) defs.append(el("p",d.kind+" "+d.name+" · "+d.file+":"+d.line));
      for(const w of c.minimality.warnings) defs.append(el("p",w));
      pane.append(defs);
    }
    if(c.defaults?.length){
      // Lean makes every function total; the comparison should account for each use.
      pane.append(el("h3","Lean default values in these definitions"),el("p","Lean gives these operations a value even where the mathematics leaves them undefined. The comparison should say, for each, why the default cannot arise under the hypotheses, or what it means if it does.","muted"));
      const list=el("ul");
      for(const d of c.defaults){
        const item=el("li");
        item.append(el("code",d.construct),document.createTextNode((d.type?" on "+d.type:"")+" in "),el("code",d.constant),
          document.createTextNode(" ("+d.file+(d.lines?" L"+d.lines[0]:"")+") · "+d.meaning));
        list.append(item);
      }
      pane.append(list);
    }
    for(const source of c.sources){pane.append(el("h3",source.path),el("pre",source.text));}
  }
}
function render(){
  const state=locationState();
  const home=document.body.dataset.entry==="home" && !location.hash.startsWith("#/");
  document.querySelector("#folio-home").hidden=!home;
  document.querySelector(".workspace").hidden=home;
  document.querySelector(".running").hidden=home;
  const current=home?"home":state.graph?"graph":"reader";
  for(const a of document.querySelectorAll("[data-nav]")){
    if(a.dataset.nav===current) a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  }
  document.querySelector(".citation").open=false;
  if(graphState.resize){graphState.resize.disconnect();graphState.resize=null;}
  const hadNodeFocus=document.activeElement?.closest(".graph-node");
  document.body.classList.toggle("graph-mode",state.graph);
  document.querySelector("#graph-nav").href=route(state.id || data.focus || "", "english",true);
  if(home){document.title=data.title+" | Proof Rosetta";return;}
  if(claims.has(state.id)) document.querySelector('[data-nav="reader"]').href=route(state.id,state.view);
  fillList(state.id);pane.replaceChildren();
  const c=claims.get(state.id);
  if(!c){pane.append(el("h2",claims.size?"Claim not found":"No claims imported yet"));return;}
  if(state.graph) graphView(c); else proofView(c,state.view);
  if(state.graph && hadNodeFocus) pane.querySelector('.graph-node[aria-current="true"]')?.focus({preventScroll:true});
  document.title=(state.graph?"Dependency graph":c.reference+" · "+c.title)+" | Proof Rosetta";
}
document.querySelector("#search").addEventListener("input",()=>fillList(locationState().id));
const summary=document.querySelector(".feature-summary");
if(summary) summary.replaceChildren(...rich(summary.textContent).childNodes);
window.addEventListener("hashchange",render);render();

function correspondencePanel(d) {
  const box=el("section",null,"contract-evidence");
  box.append(el("h3","Statement correspondence"));
  const labels={aligned:"Kernel-checked contract alignment",separated:"Kernel-checked contract discrepancy",
    different:"Discrepancy lead",identical:"Same structure, awaiting replay",
    normalized:"Normalized match, awaiting replay",unresolved:"Open interpretation"};
  box.append(el("strong",labels[d.status]),el("p",d.origin,"muted"));
  if(d.agrees_on_domain) box.append(el("strong","Lean verified equal input conditions and equal outcomes on every admissible assignment."));
  if(d.domain_policy) box.append(el("p","This claim uses the admissible domain for proof scheduling. The strict comparison remains visible."));
  if(d.negative_input) box.append(el("p","Admissible signed assignment outside the naturals "+JSON.stringify(d.negative_input)));
  if(d.text_witness) box.append(el("p", d.text_witness==="exact"
    ? "Lean checked a grammar derivation for the exact extracted theorem body."
    : "Lean checked the canonical English rendering. The step from manuscript wording to that rendering remains external."));
  if(d.controlled_match) box.append(el("p","Controlled text matched. Confirm that it includes all intended conventions."));
  const section=(name,body,open=false)=>{
    if(!body || !body.length) return;
    const fold=el("details");
    fold.open=open;
    fold.append(el("summary",name));
    for(const item of body) fold.append(item);
    box.append(fold);
  };
  const block=(label,text)=>{
    const item=el("div",null,"proof-step");
    item.append(el("strong",label),el("pre",typeof text==="string"?text:JSON.stringify(text,null,2)));
    return item;
  };
  for(const row of d.uncertainty) box.append(el("p",row,"muted"));
  for(const key of ["clauses","matrix"]){
    const rows=(d[key]||[]).map(({role,...items})=>{
      const row=el("div",null,"contract-row");
      row.append(el("h4",role));
      for(const [side,item] of Object.entries(items)) row.append(block(side,item));
      return row;
    });
    section(key==="matrix"?"Independent readings and challenges":"Clause comparison",rows);
  }
  if(d.scope_reading) section("Kernel-checked logical structure",[
    el("p","Displayed terms refer to the original expressions. Their mathematical interpretation remains open."),
    block("Scope and connectives",d.scope_reading)]);
  section("Readings",["source_reading","reading","outline"].filter(k=>d[k])
    .map(k=>block(k==="source_reading"?"Manuscript contract":k==="reading"?"Lean contract":"Unverified outline",d[k])));
  section("Separating assignments",(d.counterexamples||[]).map(w=>block(w.role,
    "In binder order "+JSON.stringify(w.assignment)+"\nPaper "+w.paper+" · Lean "+w.lean+
    (w.admitted && w.role==="output" ? "\nAdmitted by paper "+w.admitted[0]+" · Admitted by Lean "+w.admitted[1] : "")+
    "\n"+w.method)),true);
  section("Risks and assumptions",[...d.warnings,...(d.diagnostics||[]),
    ...Object.entries(d.concerns||{}).flatMap(([k,v])=>v.map(s=>k+" · "+s))].map(t=>el("p",t)));
  section("Manuscript context",(d.context?.anchors||[]).map(a=>
    block(a.kind+" · "+a.file+" · lines "+a.start+"–"+a.end,a.text)));
  section("Definitions and prerequisites",[...d.reachable,...d.dependencies].map(t=>el("code",t)));
  section("Alternative formalizations",Object.entries(d.alternative_checks||{}).map(([k,v])=>block(k,v)));
  if(d.kernel) section("Replayable Lean evidence",[block(d.kernel.toolchain,d.kernel.sha256),
    block("Axioms by declaration",d.kernel.axioms),block("Lean source",d.kernel.program)]);
  if(d.kernel_error) box.append(block("Replay unresolved",d.kernel_error));
  if(d.proposal) box.append(block("Proposed replacement, pending a new statement audit",d.proposal));
  section("Revision history",[...(d.history||[]),...(d.revisions||[])].map(row=>block(row.phase||"Repair",row)));
  return box;
}
