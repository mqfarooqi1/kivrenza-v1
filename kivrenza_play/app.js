"use strict";
const $ = id => document.getElementById(id);
const code=$("code"), result=$("result"), statusLine=$("status"), suggest=$("suggest");
const names={"reversal.kvz":"Removal evidence","retain.kvz":"Retention evidence","people.kvz":"Person evidence","paired.kvz":"Paired evidence","expression_history.kvz":"Expression provenance","history_window.kvz":"Selected history","history.kvz":"History","changes.kvz":"Changes","growth.kvz":"Growth","profile.kvz":"Profile","later.kvz":"Later periods","groups.kvz":"New customers","learn.kvz":"Learn","forecast.kvz":"Forecast","investigate.kvz":"Investigate","risk.kvz":"Risk","achieve.kvz":"Goals","simulate.kvz":"What if","quality.kvz":"Quality","chart.kvz":"Chart","ranking.kvz":"Stability","orders.kvz":"Connect","tickets.kvz":"Tickets","sales.kvz":"Sales","rows.kvz":"Rows","decisions.kvz":"Functions","explore.kvz":"Explore","within.kvz":"Within","ask.kvz":"Ask","effect.kvz":"Case mix","challenge.kvz":"Challenge","worlds.kvz":"Worlds","uncertainty.kvz":"Uncertainty","demo.kvz":"Mean","median.kvz":"Median","p90.kvz":"90th percentile"};
const drafts={}, uploads={};
let gallery, active, report, revision=0, raw=false, selected=0;
function node(parent,tag,text,cls=""){
  const el=document.createElement(tag); el.className=cls;
  if(text!==undefined) el.textContent=text;
  parent.append(el); return el;
}
const keywords="trace expressions origin dependencies across understand data discover structure duplicates relationships assess quality findings suggest improvements profile gap period periods learn using models validate automatically predictions important features reliability performance observe over detect trend seasonality identify anomalies forecast next months future investigate affects consider observed alternative assumptions sensitivity confidence uncertainty safest risks achieve adjust limit change find smallest solution alternatives simulate rises falls original difference impact unique on failure quarantine visualise highlight unstable show evidence explain ranking test stability connect expect many to one fill with present trim upper lower days_between take keep derive summarise rank ascending descending define return let import when otherwise reveal explore within at least each from ask of is below above try more use group by claim mean median sum min max p90 breakpoint add up to records at challenge missing between and measurement error allow removal budget world extends compare estimate uncertain probability effect outcome exposure adjust standardize sample mix".split(" ");
function paint(){
  const src=code.value;
  $("lines").textContent=src.split("\n").map((_,i)=>i+1).join("\n");
  const layer=$("paint"); layer.replaceChildren();
  let start=0;
  for(const m of src.matchAll(/"[^"\n]*"?|#[^\n]*|\b[a-zA-Z_]\w*|\b\d+(?:\.\d+)?/g)){
    layer.append(src.slice(start,m.index));const word=m[0];
    node(layer,"span",word,word.startsWith("#")?"com":word.startsWith('"')?"str":/^\d/.test(word)?"num":keywords.includes(word)?"kw":"");
    start=m.index+word.length;
  }
  layer.append(src.slice(start)+"\n");sync();
  const file=uploads[active];
  $("dataset").textContent=file?.name||src.match(/^\s*(?:use|from)\s+"([^"]+)"/)?.[1]||"No CSV required";
  $("clear").hidden=!file;
}
function sync(){
  $("paint").style.width=Math.max(0,code.clientWidth-46)+"px";
  $("paint").style.height=code.clientHeight+"px";
  $("paint").scrollTop=$("lines").scrollTop=code.scrollTop;
  $("paint").scrollLeft=code.scrollLeft;
}
new ResizeObserver(sync).observe(code);code.onscroll=sync;
function invalidate(){
  revision++; report=null; $("export").disabled=true; result.replaceChildren(); $("evidence-status").textContent=""; $("evidence-status").title="";
  statusLine.textContent="Edited · run to update results";suggest.hidden=true;
}
function complete(force){
  const token=code.value.slice(0,code.selectionStart).match(/[a-zA-Z_]\w*$/)?.[0]||"";
  suggest.hidden=true;
  if(!force && token.length<2)return;
  const found=[...new Set([...keywords,...code.value.matchAll(/(?:let|define)\s+([a-zA-Z_]\w*)/g),...code.value.matchAll(/([a-zA-Z_]\w*)\s*:/g)].map(x=>typeof x==="string"?x:x[1]))]
    .filter(x=>x.startsWith(token)&&x!==token);
  if(!found.length)return;
  suggest.replaceChildren();selected=0;
  for(const word of found){
    const b=node(suggest,"button",word);
    b.onclick=()=>{code.setRangeText(word,code.selectionStart-token.length,code.selectionEnd,"end");code.focus();invalidate();paint();};
  }
  suggest.firstChild.className="sel";suggest.hidden=false;suggest.scrollLeft=0;
}
code.oninput=()=>{invalidate();paint();complete(false);};
code.onclick=()=>suggest.hidden=true;
code.onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key==="Enter"){e.preventDefault();run();return;}
  if((e.ctrlKey||e.metaKey)&&e.code==="Space"){e.preventDefault();complete(true);return;}
  if(!suggest.hidden){
    if(e.key==="Enter"){e.preventDefault();suggest.children[selected].click();return;}
    if(["ArrowDown","ArrowUp"].includes(e.key)){
      e.preventDefault();const items=suggest.children;items[selected].className="";
      selected=(selected+(e.key==="ArrowDown"?1:-1)+items.length)%items.length;
      items[selected].className="sel";items[selected].scrollIntoView({block:"nearest",inline:"nearest"});return;
    }
    if(["Escape","ArrowLeft","ArrowRight","Tab","Home","End"].includes(e.key))suggest.hidden=true;
  }
};
function sourceText(){
  const original=gallery.examples[active];
  return code.value===original.replace(/\r\n/g,"\n") ? original : code.value;
}
function choose(key){
  if(active) drafts[active]=code.value;
  active=key;code.value=drafts[key]??gallery.examples[key];
  $("filename").textContent=key;code.scrollTop=code.scrollLeft=0;
  for(const b of document.querySelectorAll("nav button"))b.classList.toggle("chosen",b.dataset.key===key);
  raw=false;paint();run();
}
function fail(reason){
  invalidate();statusLine.textContent="Check your program";node(result,"p",reason,"error");
}
async function run(){
  invalidate();const ticket=revision;
  statusLine.textContent="Running locally…";
  try{
    const response=await fetch("/run",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({source:sourceText(),upload:uploads[active]})});
    const data=await response.json();
    if(ticket!==revision)return;
    if(data.error)throw Error(data.error);
    report=data.report;$("export").disabled=false;
    statusLine.textContent="✓ Completed   ·   "+(uploads[active]?"Local CSV":code.value===gallery.examples[active].replace(/\r\n/g,"\n")?"Example":"Custom program");
    render();
  }catch(e){if(ticket===revision)fail(e.message);}
}
function num(x){const [a,b=1]=String(x).split("/");return Number(a)/Number(b);}
const fmt=x=>num(x).toLocaleString("en",{maximumFractionDigits:3});
const pct=x=>(num(x)*100).toFixed(2)+"%";
const pp=x=>(num(x)>0?"+":"")+(num(x)*100).toFixed(2)+" pp";
function row(label,value,root=result){
  const el=node(root,"div",undefined,"row");node(el,"span",label);return node(el,"b",value);
}
function bar(label,x,format=pct,scale=1,signed=false){
  const v=num(x);row(label,format(v));
  const track=node(result,"div",undefined,"bar"+(signed?" signed":""));
  const mark=node(track,"i",undefined,v<0?"minus":"");
  const width=Math.min(1,Math.abs(v)/(scale||1))*(signed?50:100);
  mark.style.width=width+"%";mark.style.left=(signed?50-(v<0?width:0):0)+"%";
}
function title(s){node(result,"h1",s);}
function sub(s){node(result,"h3",s);}
function note(s){node(result,"p",s,"muted");}
function showEffect(r){
  const cells=Object.values(r.strata);
  title(r.adjusted===null?"Missing overlap":pp(r.adjusted));
  note(r.adjusted===null?"Missing-cell bounds: "+pp(r.lower)+" to "+pp(r.upper):
    "Adjusted difference in "+r.outcome+" · "+r.observations+" observations");
  const scale=Math.max(...[r.crude,r.adjusted].filter(x=>x!==null).map(x=>Math.abs(num(x))),0.01)*1.15;
  if(r.crude!==null)bar("Observed",r.crude,pp,scale,true);
  if(r.adjusted!==null)bar("Same case mix",r.adjusted,pp,scale,true);
  if(r.reversal)node(result,"div","The direction reverses after adjustment.","box");
  sub("Population sensitivity");
  if(r.mix_distance!==null){
    row("Share to reallocate for a tie",pct(r.mix_distance));
  }else note(r.mix_status);
  const label=c=>Object.values(c.labels).join(" / ");
  if(cells.length===2&&r.adjusted!==null){
    const box=node(result,"div",undefined,"box");
    const display=row(label(cells[0])+" share","",box);
    const input=node(box,"input");input.type="range";input.min=0;input.max=100;input.step=0.01;
    input.value=num(cells[0].weight)*100;input.setAttribute("aria-label","Explore population mix");
    const diff=row("Simulated difference","",box);
    input.oninput=()=>{const w=input.value/100;display.textContent=pct(w);diff.textContent=pp(w*num(cells[0].difference)+(1-w)*num(cells[1].difference));};
    input.oninput();
  }
  sub("Within groups");
  for(const c of cells.slice(0,50))row(label(c)+" · "+c.n0+" / "+c.n1,c.difference===null?"No overlap":pp(c.difference));
  if(cells.length>50)note("Showing 50 groups. See JSON for all groups.");
  note("Associations only. Causal assumptions are unverified. The slider does not alter the saved report.");
}
function showWorlds(r){
  const entries=Object.entries(r.worlds);
  title(entries.length+" scenarios");note("Compared with "+r.baseline);
  for(const key of Object.keys(entries[0][1])){
    sub(key);const scale=Math.max(...entries.map(([,v])=>Math.abs(num(v[key].mean??0))));
    for(const [name,outputs] of entries){
      const v=outputs[key];
      if(v.type==="probability")bar(name+" · "+fmt(v.delta_pp)+" pp",v.value);
      else bar(name+" · Δ "+fmt(v.delta_mean),v.mean,fmt,scale,true);
    }
  }
}
function showPaired(r){
  title("Paired comparison");
  note(r.conclusion+" · "+r.matched+" matched pairs");
  row("Mean change",r.mean_change);
  row("Improved / unchanged / worsened",r.improved+" / "+r.unchanged+" / "+r.worsened);
  row("Unmatched start / end",r.start_only+" / "+r.end_only);
  if(r.replayed){
    sub("Hypothetical paired replay");
    row("Minimum removed pairs",r.minimum===null?"No strict reversal within constraints":r.minimum);
    row("Mean change after removals",r.current);
    row("Remaining matched pairs",r.remaining_target);
    if(r.first_tie!==null)row("Tie after removals",r.first_tie);
    for(const edit of Object.values(r.edits||{}))row("Remove pair "+edit.pair_number,edit.value);
    note("The observed input is unchanged. This is a hypothetical sensitivity analysis.");
  }
}
function showClaim(r){
  title(r.minimum===null?(r.replayed?(r.minimum_retained?"No strict reversal under these constraints":"No strict reversal within budget"):"Holds within budget"):r.minimum===0?"Already false":r.minimum+(r.minimum===1?" edit":" edits"));
  note(r.claim+" · "+r.statistic+" · "+(r.outcome||r.status));
  const items=[[r.target,r.values[r.target]],[r.reference+" (reference)",r.values[r.reference]]];
  if(r.previous!==undefined)items.push(["One edit earlier",r.previous]);
  if(r.current!==undefined)items.push(["After edits",r.current]);
  const scale=Math.max(...items.map(([,x])=>Math.abs(num(x))));
  const signed=items.some(([,x])=>num(x)<0);
  for(const [label,x] of items)bar(label,x,fmt,scale,signed);
  if(r.replayed){
    sub("Hypothetical replay");
    if(r.minimum_retained){
      if(r.unit==="people"){
        row("Target people remaining",r.remaining_target+" of "+r.target_people);
        row("Target records remaining",r.remaining_records);
      }else row("Target records remaining",r.remaining_target+" of "+r.counts[r.target]);
      row("Required minimum",String(r.minimum_retained));
      row("Permitted removals",r.effective_limit+" of "+r.limit+" budgeted");
    }
    if(r.first_tie!==null)row("Tie after removals",String(r.first_tie));
    for(const edit of Object.values(r.edits))row(edit.person_number!==undefined?
      "Remove person "+edit.person_number+" / record "+edit.record:"Remove record "+edit.record,edit.value);
    note("The reference stays fixed. The input is unchanged. A tie does not count as a reversal.");
  }else if(r.edits){
    sub(r.minimum?"Counterexample":"Attempted edits");
    for(const v of Object.values(r.edits))row(v.action+" × "+v.count,v.value+(v.to?" → "+v.to:""));
  }else note("Add up to "+r.limit+" observations at "+r.added_value+".");
  note("Evidence · "+r.evidence_sha256.slice(0,16)+"…");
}
function showExplore(r){
  const e=r.explore, parts=Object.entries(e.candidates);
  title(fmt(e.difference)+" "+r.field);
  note(r.target+" minus "+r.reference+" · "+e.ranked+" of "+parts.length+" splits ranked");
  const check=e.delete_one;
  if(check.status==="checked"){
    node(result,"div","After any single deletion: "+fmt(check.low.difference)+" to "+fmt(check.high.difference)+
         (check.stable?". Direction holds.":". Direction can change."),"box");
  }else note("A single deletion could empty a group.");
  sub("Change from group mix");
  const scale=Math.max(1,...parts.map(([,v])=>Math.abs(num(v.mean_change?.mix??0))));
  for(const [name,v] of parts){
    if(v.rank!==null)bar(v.rank+". "+name,v.mean_change.mix,fmt,scale,true);
    else row(name,v.status);
  }
  sub("Inspect a split");
  const select=node(result,"select");select.setAttribute("aria-label","Explore column");
  for(const [name] of parts)node(select,"option",name);
  const detail=node(result,"div");
  function update(){
    detail.replaceChildren();
    const name=select.value, part=e.candidates[name];
    node(detail,"p",part.finding||part.status);
    if(part.mean_change)row("Within groups",fmt(part.mean_change.within),detail);
    row("Groups compared",part.compared+" / "+part.total,detail);
    for(const c of Object.values(part.cells).slice(0,25)){
      const m=c.answers?.mean;
      row(c.labels[name],m?fmt(m.values[r.target])+" vs "+fmt(m.values[r.reference]):c.status,detail);
      const test=c.delete_one;
      if(test&&!test.stable)node(detail,"small",test.status==="checked"?"One deletion can change the direction.":"One deletion can break minimum coverage.");
    }
    if(part.total>25)node(detail,"p","Showing 25 groups. See JSON for all groups.");
  }
  select.onchange=update;update();note(e.caution);
}
function showWithin(r){
  const w=r.within,a=r.target,b=r.reference;
  const measures=Object.keys(w.summary);
  const reversed=measures.filter(m=>w.summary[m].full_reversal);
  title(reversed.length?"Direction reverses":w.compared<w.total?"Incomplete coverage":"Within "+w.dimensions);
  note(w.compared+" of "+w.total+" strata compared by "+w.dimensions+
       " · minimum "+w.min_each+" per group");
  if(reversed.length)node(result,"div","Opposite direction in every stratum: "+reversed.join(", ")+".","box");
  const d=w.mean_change;
  if(d){
    sub("Mean difference · "+a+" minus "+b);
    const scale=Math.max(...Object.values(d).map(v=>Math.abs(num(v))));
    bar("Overall",d.total,fmt,scale,true);
    bar("Within strata",d.within,fmt,scale,true);
    bar("Change in mix",d.mix,fmt,scale,true);
    note("Within + mix = overall. This is a descriptive breakdown.");
  }
  if(w.compared<w.total)note("The overall result includes unmatched or undersized strata. No complete breakdown is available.");
  sub("Compare "+r.field+" · "+a+" vs "+b);
  const select=node(result,"select");select.setAttribute("aria-label","Measure");
  for(const m of measures)node(select,"option",m);
  const list=node(result,"div");
  function update(){
    list.replaceChildren();
    const key=select.value;
    const show=(label,v)=>{
      row(label,fmt(v.values[a])+" vs "+fmt(v.values[b]),list);
      if(r.trial&&v.holds)node(list,"div",v.minimum?"First failure at "+v.minimum+" added":"Holds within budget","muted");
    };
    show("Overall",r.answers[key]);
    for(const c of Object.values(w.cells).slice(0,50)){
      const label=Object.values(c.labels).join(" / ")+" ("+c.counts[a]+" / "+c.counts[b]+")";
      if(c.answers)show(label,c.answers[key]);else row(label,c.status,list);
    }
    if(w.total>50)node(list,"p","First 50 shown. See JSON for all strata.","muted");
  }
  select.onchange=update;update();
}
function showProfile(p){
  title(p.count+" rows / "+Object.keys(p.fields).length+" columns");
  if(p.quality){
    const q=p.quality;
    if(p.visual)bar("Cell completeness",q.completeness);else row("Cell completeness",pct(q.completeness));
    note(q.blank+" blank cells out of "+q.cells+". Completeness does not measure accuracy.");
  }
  if(p.duplicates){
    row("Extra identical rows",p.duplicates.extra);
    for(const [key,first] of Object.entries(p.duplicates.examples))note("Row "+key+" repeats row "+first);
  }
  if(p.pairs && Object.keys(p.pairs).length){
    sub("Pearson correlation");
    const select=node(result,"select"), detail=node(result,"div",undefined,"pairDetail");
    select.setAttribute("aria-label","Numeric pair");
    for(const [key,item] of Object.entries(p.pairs))node(select,"option",item.left+" / "+item.right).value=key;
    select.onchange=()=>{
      detail.replaceChildren();
      const v=p.pairs[select.value];
      function metric(label,x){
        row(label,x===null?"Unavailable":Number(x).toFixed(3),detail);
        if(x!==null&&p.visual){
          const track=node(detail,"div",undefined,"bar signed");
          const mark=node(track,"i",undefined,x<0?"minus":"");
          mark.style.width=Math.abs(x)*50+"%";mark.style.left=(50+Math.min(x,0)*50)+"%";
        }
      }
      metric(v.count+" complete pairs",v.correlation);
      if(v.excluded){
        metric("Without "+v.excluded+" flagged rows",v.without_flags);
        node(detail,"p",(v.reversal?"Direction reverses. ":"")+"Flagged rows: "+v.excluded_rows,"muted");
      }
    };
    select.onchange();
  }
  sub("Inspect a column");
  const select=node(result,"select"), panel=node(result,"div",undefined,"fieldDetail");
  select.setAttribute("aria-label","Profile column");
  for(const key of Object.keys(p.fields))node(select,"option",key).value=key;
  select.onchange=()=>{
    panel.replaceChildren();
    const c=p.fields[select.value];
    row("Inferred type",c.kind,panel);
    row("Distinct nonblank values",c.distinct,panel);
    for(const [key,label] of [["missing","Blank cells"],["repeated","Repeated ID rows"],["outliers","Outliers"]]){
      if(c[key]!==undefined)row(label,c[key]+(c[key]?" / rows "+c[key+"_rows"]:""),panel);
    }
    if(c.median!==undefined)row("Min / median / max",[c.minimum,c.median,c.maximum].map(fmt).join(" / "),panel);
    if(c.gaps!==undefined)row("Calendar gaps",c.gaps+(c.examples?" / "+c.examples:""),panel);
    if(c.types)for(const [k,v] of Object.entries(c.types))row(k,v,panel);
    if(c.invalid_dates)row("Invalid date rows",c.invalid_dates,panel);
  };
  select.onchange();
  if(p.explain)note("Row samples show up to 10 records. Flags are for review. The data are unchanged.");
  if(p.suggestions && Object.keys(p.suggestions).length){
    sub("Suggested checks");
    for(const tip of Object.values(p.suggestions))note(tip);
  }
}
function showLearning(r){
  const c=r.confusion;
  title(r.target+" / "+r.selected);
  note(r.split.train+" training, "+r.split.validation+" validation and "+r.split.test+" test rows");
  if(r.validation){
    const a=r.validation;
    sub((a.mode==="by"?"Unseen groups / ":"Later periods / ")+a.field);
    for(const [name,block] of Object.entries(a.blocks)){
      row(name,a.mode==="by"?block.units+" groups":block.first+" to "+block.last);
    }
    if(a.gap)note(a.excluded+" rows excluded / "+a.excluded_periods);
    if(a.periods){
      sub("Test periods / predicted vs observed");
      const select=node(result,"select");
      select.setAttribute("aria-label","Test period");
      for(const period of Object.keys(a.periods))node(select,"option",period).value=period;
      const panel=node(result,"div",undefined,"periodDetail");
      panel.setAttribute("aria-live","polite");
      select.onchange=()=>{
        const v=a.periods[select.value];
        panel.replaceChildren();
        row(v.count+" rows",pct(v.predicted)+" vs "+pct(v.observed),panel);
        row("Prediction gap",pp(v.predicted-v.observed),panel);
        row("Brier score",v.brier.toFixed(5),panel);
      };
      select.onchange();
    }
  }
  sub("Held-out performance");
  if(r.visual)bar("Accuracy",r.accuracy);else row("Accuracy",pct(r.accuracy));
  row("False positives / false negatives",c.fp+" / "+c.fn);
  row("Test Brier score",r.test_brier.toFixed(5));
  row("Baseline Brier score",r.baseline_brier.toFixed(5));
  note("Lower Brier scores mean smaller probability errors. "+r.warning);
  sub("Model selection / validation Brier");
  for(const [k,v] of Object.entries(r.validation_brier)){
    if(r.visual)bar(k,v,x=>x.toFixed(5),Math.max(...Object.values(r.validation_brier),.001));
    else row(k,v.toFixed(5));
  }
  if(r.calibration){
    sub("Reliability / predicted vs observed");
    for(const [k,b] of Object.entries(r.calibration)){
      row((20*k)+" to "+(20*k+20)+"% / "+b.count+" rows",pct(b.predicted)+" vs "+pct(b.observed));
    }
    note("Small groups can give unstable rates. Inspect counts before using a probability.");
  }
  if(r.importance){
    sub("Change in test error after shuffling");
    for(const [k,v] of Object.entries(r.importance).sort((a,b)=>b[1]-a[1])){
      row(k,(v>0?"+":"")+v.toFixed(5));
    }
    note("A larger increase indicates greater model reliance. This does not establish cause.");
  }
  if(!r.predictions)return;
  sub("Inspect a held-out prediction");
  const select=node(result,"select");
  select.setAttribute("aria-label","Test row");
  for(const key of Object.keys(r.predictions))node(select,"option","Row "+key).value=key;
  const detail=node(result,"div",undefined,"learnDetail");
  detail.setAttribute("aria-live","polite");
  select.onchange=()=>{
    const p=r.predictions[select.value], m=r.model;
    detail.replaceChildren();
    row("Predicted probability",pct(p.probability),detail);
    row("Observed outcome",p.actual,detail);
    if(p.log_odds){
      row("Starting log odds",fmt(m.intercept),detail);
      for(const [k,v] of Object.entries(p.log_odds))row(k+" / log odds",(v>0?"+":"")+fmt(v),detail);
      node(detail,"p","Positive terms raise the predicted probability. Negative terms lower it.","muted");
    }else if(p.branch)row("Decision rule",m.field+(p.branch==="low"?" <= ":" > ")+m.threshold,detail);
    else row("Training event rate",pct(m.rate),detail);
  };
  select.onchange();
}
function showForecast(r){
  const past=Object.entries(r.history), future=Object.entries(r.future);
  title(r.value+" / "+r.horizon+" months");
  note("Selected model: "+r.model+" / "+r.observations+" observations");
  const picker=node(result,"select");
  picker.setAttribute("aria-label","Forecast month");
  for(const [month] of future)node(picker,"option",month).value=month;
  const detail=node(result,"div",undefined,"forecastDetail");
  detail.setAttribute("aria-live","polite");
  let focus=()=>{};
  if(r.visual){
    const svg=document.createElementNS("http://www.w3.org/2000/svg","svg");
    svg.setAttribute("viewBox","0 0 480 240");
    svg.setAttribute("role","img");
    svg.setAttribute("aria-label","Recent history, projected values and empirical prediction band");
    svg.style.width="100%";result.append(svg);
    function shape(tag,attrs,text){
      const el=document.createElementNS(svg.namespaceURI,tag);
      for(const [key,value] of Object.entries(attrs))el.setAttribute(key,value);
      if(text!==undefined)el.textContent=text;
      svg.append(el);return el;
    }
    const values=[...past.map(a=>a[1]),...future.flatMap(a=>[a[1].lower,a[1].upper])];
    const low=Math.min(...values),high=Math.max(...values),span=high-low;
    const x=i=>62+397*i/(values.length-future.length-1);
    const y=v=>span?196-172*(v-low)/span:110;
    const point=(i,v)=>x(i)+","+y(v);
    for(const tick of new Set([low,low+span/2,high])){
      shape("line",{x1:62,x2:459,y1:y(tick),y2:y(tick),stroke:"var(--rule)"});
      shape("text",{x:56,y:y(tick)+4,"text-anchor":"end",fill:"var(--mute)","font-size":11},Number(tick.toPrecision(4)));
    }
    const n=past.length;
    const history=past.map((a,i)=>point(i,a[1]));
    shape("polyline",{points:history.join(" "),fill:"none",stroke:"var(--blue)","stroke-width":2});
    const band=key=>future.map((a,i)=>point(n+i,a[1][key]));
    shape("polygon",{points:[...band("upper"),...band("lower").reverse()].join(" "),fill:"var(--mint)",opacity:.22});
    shape("polyline",{points:[history[n-1],...band("estimate")].join(" "),fill:"none",stroke:"var(--mint)","stroke-width":2,"stroke-dasharray":"5 3"});
    shape("text",{x:62,y:226,fill:"var(--mute)","font-size":12},past[0][0]);
    shape("text",{x:459,y:226,"text-anchor":"end",fill:"var(--mute)","font-size":12},future[future.length-1][0]);
    const cursor=shape("line",{stroke:"var(--amber)","stroke-width":2});
    const dot=shape("circle",{r:4,fill:"var(--amber)"});
    focus=i=>{
      const p=future[i][1];
      for(const key of ["x1","x2"])cursor.setAttribute(key,x(n+i));
      cursor.setAttribute("y1",y(p.upper));cursor.setAttribute("y2",y(p.lower));
      dot.setAttribute("cx",x(n+i));dot.setAttribute("cy",y(p.estimate));
    };
    future.forEach(([month],i)=>{
      const width=x(1)-x(0);
      const hit=shape("rect",{x:x(n+i)-width/2,y:8,width,height:200,fill:"transparent",cursor:"pointer"});
      hit.onclick=()=>{picker.value=month;picker.onchange();};
    });
    note("Solid line: recent observations. Dashed line: forecast. Shading: nominal "+r.confidence+"% prediction band.");
  }
  picker.onchange=()=>{
    const p=r.future[picker.value];
    detail.replaceChildren();
    row(picker.value,fmt(p.estimate),detail);
    row("Prediction band",fmt(p.lower)+" to "+fmt(p.upper),detail);
    focus(future.findIndex(([key])=>key===picker.value));
  };
  picker.onchange();
  note(r.origins+" historical errors per horizon. Coverage is approximate and can change over time.");
  if(r.capped)note("Too few errors for the requested rank. Showing the largest observed error.");
  if(r.explain){
    sub("Validation / mean absolute error");
    for(const [name,error] of Object.entries(r.scores))row(name,fmt(error));
    note("Selection through "+r.selection_end+". Band calibration from "+r.calibration_start+".");
  }
  if(r.monthly_slope!==undefined)row("Linear trend per month",fmt(r.monthly_slope));
  if(r.annual_improves!==undefined)row("Annual model improves validation",r.annual_improves?"Yes":"No");
  if(r.flags)note("Unusual annual changes: "+(Object.keys(r.flags).join(", ")||"none"));
}
function showInvestigation(r){
  title(r.adjusted===null?"Insufficient overlap":pp(r.adjusted));
  note("Adjusted gap in "+r.outcome+" / "+r.observations+" rows. Association only. Causal assumptions are unverified.");
  row("Observed rate",pct(r.observed));
  row("Raw gap",r.crude===null?"Unavailable":pp(r.crude));
  if(r.unsupported){
    row("Groups missing a comparison",r.unsupported);
    row("Missing-cell bounds",pp(r.lower)+" to "+pp(r.upper));
  }else{
    sub("Same group mix");
    for(const arm of ["0","1"]){
      const label=r.exposure+" = "+arm, rate=r["standardized"+arm];
      if(r.visual)bar(label,rate);else row(label,pct(rate));
    }
    row("Smallest subgroup arm",r.min_arm_count);
    if(r.reversal)note("Adjustment reverses the direction of the gap.");
  }
  if(r.sensitivity){
    const d=r.sensitivity.deletions;
    sub("Remove one observation");
    row("Lost overlap",d.lost_overlap+" of "+r.observations);
    if(d.comparable)row("Remaining range",pp(d.minimum)+" to "+pp(d.maximum));
    sub("Assumed bias in the adjusted gap");
    const slider=node(result,"input");
    slider.type="range";slider.min=Math.max(-100,Math.ceil(100*num(r.adjusted)-100));
    slider.max=Math.min(100,Math.floor(100*num(r.adjusted)+100));slider.value=0;
    slider.setAttribute("aria-label","Assumed bias in percentage points");
    const output=node(result,"p");
    output.setAttribute("aria-live","polite");
    slider.oninput=()=>{output.textContent=slider.value+" pp assumed bias / remaining gap "+pp(num(r.adjusted)-Number(slider.value)/100);};
    slider.oninput();
    note("Bias needed to erase the gap: "+pp(r.sensitivity.bias_to_tie)+". This is a hypothetical change, not a measured bias.");
  }
  sub("Inspect a subgroup");
  const select=node(result,"select");
  select.setAttribute("aria-label","Adjustment group");
  for(const [i,c] of Object.entries(r.strata)){
    node(select,"option",Object.entries(c.labels).map(([k,v])=>k+" = "+v).join(", ")).value=i;
  }
  const detail=node(result,"div");
  select.onchange=()=>{
    const c=r.strata[select.value];detail.replaceChildren();
    for(const a of ["0","1"])row(r.exposure+" = "+a,c["n"+a]?c["events"+a]+" / "+c["n"+a]:"Missing",detail);
    row("Gap",c.difference===null?"Unavailable":pp(c.difference),detail);
  };
  select.onchange();
  if(r.assumptions){sub("Assumptions to review");for(const text of Object.values(r.assumptions))note(text);}
}
function showRisk(g){
  const r=g.risk;
  title(g.measure+" "+g.comparison+" "+fmt(g.target));
  sub(g.status==="infeasible"?"Confidence unreachable":r.objective==="safest"?"Highest success probability":"Smallest qualifying change");
  note("Assumed normal error on the total, fixed standard deviation "+fmt(r.sd)+". All probabilities depend on this model.");
  row("Required probability",pct(r.confidence));
  row("Chosen probability",pct(r.chosen.success));
  row("Failure probability",pct(r.chosen.failure));
  row("Required mean",fmt(r.required_mean));
  row("Chosen mean",fmt(r.chosen.mean));
  if(r.minimum)row("Smallest qualifying change",fmt(r.minimum_pct)+"%");
  else row("Gap to required mean",fmt(g.remaining));
  for(const [key,item] of Object.entries(g.adjustments))row(key,fmt(item.percent)+"%");
  if(g.explain)note("The "+pct(r.confidence)+" one-sided "+(g.comparison===">="?"lower":"upper")+
    " bound is "+fmt(r.chosen.bound)+". The target applies to the total across "+g.count+" rows.");
  if(!g.visual&&!g.explain)return;
  const plans=[["Original",r.original],["Smallest qualifying",r.minimum],["Safest",r.best],
    ...Object.entries(g.alternatives).map(([k,v])=>[k+" alone",v.risk])].filter(x=>x[1]);
  sub("Chance of meeting target");
  for(const [label,p] of plans){
    if(g.visual)bar(label,p.success);
    else row(label,pct(p.success));
  }
  const select=node(result,"select");
  select.setAttribute("aria-label","Compare risk by plan");
  plans.forEach(([label,p],i)=>node(select,"option",label).value=i);
  select.value=plans.findIndex(([label])=>label===(r.objective==="smallest"&&r.minimum?"Smallest qualifying":"Safest"));
  const detail=node(result,"div",undefined,"riskDetail");
  detail.setAttribute("aria-live","polite");
  function update(){
    const p=plans[Number(select.value)][1];
    detail.replaceChildren();
    row("Expected total",fmt(p.mean),detail);
    row("One-sided bound",fmt(p.bound),detail);
    row("Failure probability",pct(p.failure),detail);
  }
  select.onchange=update;update();
}
function showGoal(t){
  if(t.goal.risk)return showRisk(t.goal);
  const g=t.goal, missed=g.status==="infeasible";
  const signed=x=>(num(x)>0?"+":"")+fmt(x);
  title(g.measure+" "+g.comparison+" "+fmt(g.target));
  sub(missed?"Outside the allowed range":g.status==="optimal"?"Target reached":"Already meets target");
  row("Original total",fmt(g.original));
  row(missed?"Best attainable":"Recomputed total",fmt(g.total));
  if(missed)row("Remaining gap",fmt(g.remaining));
  note(g.count+" rows held fixed / limit "+fmt(g.limit_pct)+"% per input");
  for(const [key,v] of Object.entries(g.adjustments)){
    row(key,signed(v.percent)+"% / effect "+signed(v.effect));
  }
  if(g.explain){
    note("Minimise the largest absolute percentage change. Exact maximum used: "+g.max_change_pct+"%. Displayed changes are rounded.");
    sub("Change one input alone");
    for(const [key,v] of Object.entries(g.alternatives)){
      row(key+" "+signed(v.percent)+"%",fmt(v.total)+(v.feasible?" / met":" / missed"));
    }
  }
  if(g.visual){
    const labels=[["Original",g.original],["Combined",g.total],
      ...Object.entries(g.alternatives).map(([key,v])=>[key+" alone",v.total])];
    const bars=labels.map(([label,total],i)=>({values:{label,total},bar:g.bars[i]}));
    drawChart({chart:{...g.scale,group:"label",measure:"total"},source:t.source},bars);
  }
}
function showSimulation(t){
  const s=t.simulation;
  const signed=x=>num(x)>0?"+"+fmt(x):fmt(x);
  title("Total "+s.measure+" / "+signed(s.delta));
  note(s.count+" rows held fixed. "+Object.entries(s.changes).map(([k,v])=>k+" "+signed(v)+"%").join(", "));
  if(s.visual){
    const c={...s.scale,group:"case",measure:"total"};
    const bars=["original","scenario"].map(k=>({values:{case:k,total:s[k]},bar:s.scale[k]}));
    drawChart({chart:c,source:t.source},bars);
  }else{
    row("Original",s.original);
    row("Scenario",s.scenario);
  }
  row("Relative change",s.percent===null?"Baseline is zero or negative":num(s.percent).toFixed(2)+"%");
  if(s.effects){
    sub("Change one input at a time");
    for(const [name,v] of Object.entries(s.effects))row(name+" alone",signed(v));
    row("Interaction",signed(s.interaction));
    note("Interaction is the combined change left after subtracting the separate effects.");
  }
  sub("Inspect a source row");
  const select=node(result,"select");
  select.setAttribute("aria-label","Source row");
  for(const key of Object.keys(s.rows))node(select,"option","Row "+key).value=key;
  const detail=node(result,"div",undefined,"simulationRow");
  detail.setAttribute("aria-live","polite");
  function update(){
    const r=s.rows[select.value];
    detail.replaceChildren();
    row("Original "+s.measure,r.original,detail);
    row("Scenario "+s.measure,r.scenario,detail);
    row("Change",signed(r.delta),detail);
  }
  select.onchange=update;update();
}
function drawChart(t,records){
  const c=t.chart, audit=c.highlight?t.ranking.stability:null;
  const figure=node(result,"figure",undefined,"chart");
  const caption=node(figure,"figcaption",t.source+" / "+records.length+" groups");
  if(!records.length){node(figure,"p","No matching rows. Check the filter.");return;}
  if(audit){
    const message={sensitive:"First place is sensitive",stable:"First place holds",tied:"Tie for first place"};
    const status=node(figure,"p",message[audit.status],"chartStatus "+audit.status);
    if(audit.tested)status.append(" / "+audit.counts.retained+" of "+audit.tested+" deletions retain the lead");
  }
  const bars=node(figure,"div",undefined,"chartBars");
  const scale=node(figure,"div",undefined,"chartScale");
  node(scale,"span",c.minimum);
  node(scale,"span",c.maximum);
  const detail=node(figure,"div",undefined,"chartDetail");
  detail.setAttribute("aria-live","polite");
  const pager=node(figure,"div",undefined,"chartPager");
  let start=0;
  function page(){
    bars.replaceChildren();
    const visible=records.slice(start,start+12);
    function select(button,item){
      for(const el of bars.children)el.setAttribute("aria-pressed",String(el===button));
      detail.replaceChildren();
      const v=item.values;
      node(detail,"strong",v[c.group]+" / "+v[c.measure]);
      if(c.evidence){
        node(detail,"div",t.source+" rows "+item.source_rows);
        if(t.connection)node(detail,"div",t.connection.source+" rows "+item.lookup_rows);
      }
      if(audit && item===records[0] && audit.worst){
        const w=audit.worst;
        node(detail,"div","Without row "+w.source_row+", "+v[c.group]+" scores "+w.leader_value+
          " against "+w.rival+" at "+w.rival_value+".");
      }
    }
    visible.forEach((item,i)=>{
      const v=item.values;
      const button=node(bars,"button",undefined,"chartBar");
      if(audit && audit.status==="sensitive" && start+i===0)button.classList.add("sensitive");
      node(button,"span",v[c.group]);
      const track=node(button,"span",undefined,"chartTrack");
      const fill=node(track,"span");
      fill.style.left=100*(c.zero+Math.min(0,item.bar))+"%";
      fill.style.width=Math.abs(item.bar)*100+"%";
      const zero=node(track,"i");
      zero.style.left=c.zero*100+"%";
      node(button,"b",v[c.measure]);
      button.onclick=()=>select(button,item);
    });
    select(bars.firstChild,visible[0]);
    if(records.length>12){
      back.disabled=start===0;
      next.disabled=start+12>=records.length;
      caption.textContent=t.source+" / groups "+(start+1)+" to "+(start+visible.length)+" of "+records.length;
    }
  }
  const back=node(pager,"button","Previous"), next=node(pager,"button","Next");
  pager.hidden=records.length<=12;
  back.onclick=()=>{start-=12;page();};
  next.onclick=()=>{start+=12;page();};
  page();
}
function render(){
  $("visual").classList.toggle("chosen",!raw);$("json").classList.toggle("chosen",raw);
  if(!report)return;
  result.replaceChildren();result.scrollTop=0;
  if(raw)node(result,"pre",JSON.stringify(report,null,2));
  else if(report.paired)showPaired(report);
  else if(report.pipeline){
    const t=report.pipeline, records=Object.values(t.rows||{});
    if(t.contract){
      const a=t.contract;
      sub("Input quality / "+a.checked+" checked");
      row("Accepted",a.accepted);
      row("Quarantined",a.quarantined);
      row("Rule violations",a.violations);
      for(const item of Object.values(a.impact||{}))
        row("Group "+JSON.stringify(item.group),item.accepted+" accepted / "+item.rejected+" rejected");
      if(a.explain){
        for(const [reason,tip] of Object.entries(a.suggestions||{}))row("Review "+reason,tip);
        for(const rule of Object.values(a.rules))row(rule.rule,rule.failed+" failed");
        if(a.quarantined){
          const details=node(result,"details");
          node(details,"summary","Inspect rejected rows");
          for(const [index,issues] of Object.entries(a.rejected).slice(0,100)){
            const labels=Object.entries(issues).map(([n,why])=>a.rules[n].rule+" ("+why+")");
            node(details,"p","Row "+index+" / "+labels.join(", "));
          }
          if(a.quarantined>100)node(details,"p","Showing 100 rows. Export JSON for all findings.");
        }
      }
    }
    if(t.profile){showProfile(t.profile);return;}
    if(t.learning){showLearning(t.learning);return;}
    if(t.forecast){showForecast(t.forecast);return;}
    if(t.investigation){showInvestigation(t.investigation);return;}
    if(t.goal){showGoal(t);return;}
    if(t.simulation){showSimulation(t);return;}
    if(t.chart){title(t.chart.measure+" by "+t.chart.group);drawChart(t,records);}else title(records.length+" output "+(records.length===1?"row":"rows"));
    note(t.source+" / "+Object.values(t.stages).map(s=>s.step+" "+s.after).join("  >  "));
    for(const step of Object.values(t.stages)){
      if(step.step==="fill")note("Filled "+step.filled+" missing values in "+step.column+
        (step.filled?" / source rows "+step.source_rows:""));
    }
    if(t.ranking){
      const r=t.ranking, a=r.stability, c=r.single_change;
      sub("First place / "+r.operation+"("+r.column+")");
      row(r.first,r.first_value+" from "+r.first_count+" rows");
      row(r.second,r.second_value+" from "+r.second_count+" rows");
      row("Gap",r.gap);
      if(a){
        row("First place",a.status);
        if(a.tested)note("Lead retained in "+a.counts.retained+" of "+a.tested+" single deletions.");
        if(a.affected_rows)note("Rows that change or prevent comparison: "+a.affected_rows);
        if(a.worst)note("Without row "+a.worst.source_row+", "+r.first+" scores "+a.worst.leader_value+
          " against "+a.worst.rival+" at "+a.worst.rival_value+". Smallest comparable margin: "+a.worst.margin+".");
      }
      if(c)note("To tie, change "+c.column+" in row "+c.source_row+" by "+c.delta+
        " with groups and filters fixed.");
    }
    if(t.connection){
      const link=t.connection;
      note(link.source+" / "+link.relationship+" by "+link.key);
      note("Matched source rows: "+link.matched+" / Unused lookup records: "+link.unused);
    }
    if(t.chart)return;
    if(!records.length)note(t.contract?.quarantined && !t.contract.accepted?"All input rows were quarantined.":"No matching rows. Check the filter.");
    else{
      const wrap=node(result,"div",undefined,"pipeline");
      const grid=node(wrap,"table");
      const header=node(node(grid,"thead"),"tr");
      const keys=t.columns.split(", ");
      const counts=records[0]?.source_count!==undefined;
      for(const key of [...keys,counts?"Source count":"Source rows",...(t.connection?["Lookup rows"]:[])])node(header,"th",key);
      const body=node(grid,"tbody");
      for(const item of records.slice(0,100)){
        const tr=node(body,"tr");
        for(const key of keys)node(tr,"td",item.values[key]);
        node(tr,"td",item.source_count??item.source_rows);
        if(t.connection)node(tr,"td",item.lookup_rows);
      }
      note(counts?"Counts include only records that passed every filter. Use reveal for row numbers.":"Source rows start at 1 after the header. Each step shows its output count.");
      if(records.length>100)note("First 100 rows shown. Export JSON for all rows.");
    }
  }
  else if(report.explore)showExplore(report);
  else if(report.within)showWithin(report);
  else if(report.answers){
    const a=report.target,b=report.reference;
    const items=Object.entries(report.answers);
    const yes=items.filter(([,v])=>v.holds).length;
    title(yes+" of "+items.length+" say yes");
    note("Does "+a+" fall "+(report.operator==="<"?"below":"above")+" "+b+" for "+report.field+"?");
    for(const [key,v] of items){
      sub(key+" · "+(v.holds?"Yes":"No"));
      row(a+" vs "+b,fmt(v.values[a])+" vs "+fmt(v.values[b]));
      if(report.trial&&v.holds){
        if(v.minimum!==null)bar("First failure",v.minimum,x=>x+(x===1?" row":" rows"),report.trial.limit);
        else note("Holds within the limit.");
      }
    }
    if(report.trial)note("Add up to "+report.trial.limit+" observations at "+report.trial.value+" to "+a+".");
    if(report.disagreement)node(result,"div","The answer depends on the measure.","box");
  }
  else if(report.effect)showEffect(report);
  else if(report.worlds)showWorlds(report);
  else if(report.results){
    title(report.tables?"Rows":report.decisions?"Decision":report.functions?"Functions":"Uncertainty");
    for(const table of Object.values(report.tables||{})){
      const records=Object.entries(table.rows);
      sub(table.source+" / "+records.length+" rows");
      for(const tally of Object.values(table.counts)){
        row(tally.condition,tally.passed+" true, "+tally.failed+" false");
      }
      for(const [index,record] of records.slice(0,50)){
        const shown=Object.values(record.outputs).map(v=>{
          if(v.type==="text")return v.value;
          const value=v.type==="probability"?pct(v.value):fmt(v.mean)+(v.sd?" +/- "+fmt(v.sd):"");
          return v.label+" "+value;
        });
        row("Row "+index,shown.join("  /  ")||"See JSON");
      }
      if(records.length>50)note("First 50 rows shown. Export JSON for all rows.");
    }
    for(const d of Object.values(report.decisions||{})){
      row(d.condition,d.passed?"Passed":"Failed");
      note("Signed margin "+fmt(d.signed_margin));
    }
    for(const v of Object.values(report.outputs||{})){
      if(v.type==="text")node(result,"div",v.value,"box");
      else row(v.label,v.type==="probability"?pct(v.value):fmt(v.mean)+" ± "+fmt(v.sd));
      if(v.explanation){
        function showTrace(e,depth){
        const prefix="  ".repeat(depth)+(depth?"↳ ":"");
        row(prefix+e.function+" (line "+e.return_line+")",e.formula);
        for(const [key,x] of Object.entries(e.inputs))row(key,fmt(x.mean)+" +/- "+fmt(x.sd));
        for(const check of e.passed)row("Passed",check);
        for(const child of e.calls||[])showTrace(child,depth+1);
        if(e.result)row(e.function+" returned",fmt(e.result.mean)+" +/- "+fmt(e.result.sd));
        }
        showTrace(v.explanation,0);
      }
    }
    for(const [name,h] of Object.entries(report.history||{})){
      sub(name+" history");
      if(h.origin){
        row("Origin",h.origin.series+" on line "+h.origin.line+" (window "+h.origin.width+")");
        h.origin.inputs.forEach((x,i)=>row(h.origin.series+"["+(i+(h.origin.start||1))+"]",fmt(x.mean)+" +/- "+fmt(x.sd)));
      }
      if(h.expressions){
        const t=h.expressions;
        const terms=c=>Object.entries(c).map(([k,v])=>k+"="+v).join(", ")||"none";
        row("Expression provenance",t.source_series+" / line "+t.source_line);
        for(const item of t.inputs){
          row(t.source_series+"["+item.position+"]",item.expression+" = "+item.mean+" | noise: "+terms(item.coefficients));
        }
        for(const s of t.scalars){
          row(s.name+" / line "+s.line,s.expressions.join(" +/- ")+" | noise: "+terms(s.coefficients));
        }
        for(const f of t.functions){
          row(f.name+" / "+f.source+":"+f.return_line,f.expression);
          for(const guard of f.requires)row("Require",guard);
        }
        for(const out of t.output_coefficients)row("Output "+out.position+" noise",terms(out.coefficients));
        note("Dependencies follow expressions, not causal effects. None means all tracked noise coefficients are zero.");
      }
      for(const stage of h.dependencies||[])row("Line "+stage.line,stage.series+
        (stage.function?" = "+stage.function+" across "+stage.input:"")+" ("+stage.count+")");
    }
    if(report.functions){
      sub("Functions");
      for(const [key,args] of Object.entries(report.functions))row(key,"("+args+")");
    }
    if(Object.values(report.results).some(v=>v.type!=="probability"))sub("Mean ± standard deviation");
    for(const [key,v] of Object.entries(report.results))if(v.type!=="probability")row(key,fmt(v.mean)+" ± "+fmt(v.sd));
    if(Object.values(report.results).some(v=>v.type==="probability"))sub("Probabilities");
    for(const [key,v] of Object.entries(report.results))if(v.type==="probability")bar(key,v.value);
  }else showClaim(report);
}
function save(name,text){
  const link=document.createElement("a");link.href=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
async function load(file){
  if(!file||!active)return;
  if(!/^[^"\n\r]+\.csv$/i.test(file.name)||file.size>2000000)return fail("Choose a UTF-8 CSV up to 2 MB.");
  const key=active;
  try{
    const content=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
    if(key!==active)return;
    uploads[key]={name:file.name,content};code.value=code.value.replace(/^(\s*(?:use|from|each|take)\s+)"[^"]+"/m,(_,prefix)=>prefix+'"'+file.name+'"');
    invalidate();paint();statusLine.textContent="CSV loaded · check the column names, then run";
  }catch{fail("Unable to read this CSV as UTF-8.");}
}
$("clear").onclick=()=>{delete uploads[active];invalidate();paint();};
$("load").onclick=()=>$("file").click();
$("file").onchange=e=>{load(e.target.files[0]);e.target.value="";};
document.ondragover=e=>{e.preventDefault();document.body.classList.add("drop");};
document.ondragleave=()=>document.body.classList.remove("drop");
document.ondrop=e=>{e.preventDefault();document.body.classList.remove("drop");load(e.dataTransfer.files[0]);};
$("theme").onclick=()=>{$("theme").textContent=document.body.classList.toggle("light")?"Dark mode":"Light mode";};
$("help").onclick=()=>document.querySelector("dialog").showModal();
$("close").onclick=()=>document.querySelector("dialog").close();
$("format").onclick=async()=>{
  const source=code.value, ticket=revision;
  const button=$("format");
  button.disabled=true;
  try{
    const response=await fetch("/run",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action:"format",source})});
    const data=await response.json();
    if(ticket!==revision||code.value!==source)return;
    if(typeof data.formatted!=="string")throw Error(data.error||"Formatting failed.");
    if(data.formatted===source){statusLine.textContent="Already formatted.";return;}
    code.value=data.formatted; invalidate(); paint();
    statusLine.textContent="Formatted. Run to refresh results.";
  }catch(e){if(ticket===revision)statusLine.textContent=e.message;}
  finally{button.disabled=false;}
};
$("reset").onclick=()=>{if(!active)return;delete uploads[active];code.value=gallery.examples[active];choose(active);};
$("run").onclick=run;$("save").onclick=()=>save(active,sourceText());
$("export").onclick=()=>{if(report)save(active.replace(/\.kvz$/, ".json"),JSON.stringify(report,null,2));};
async function evidenceExchange(action,evidence){
  if(!active)return;
  const ticket=revision,key=active,label=$("evidence-status");
  const buttons=[$("save-evidence"),$("verify-evidence")];
  buttons.forEach(b=>b.disabled=true);
  label.textContent=action==="export-evidence"?"Checking evidence locally…":"Verifying evidence locally…";
  try{
    const response=await fetch("/run",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({action,source:sourceText(),upload:uploads[key],evidence})});
    const data=await response.json();
    if(ticket!==revision||key!==active)return;
    if(data.error)throw Error(data.error);
    if(action==="export-evidence"){
      if(typeof data.evidence!=="string")throw Error("Invalid evidence response.");
      save(key.replace(/\.kvz$/,".evidence.json"),data.evidence);
      label.textContent="Evidence saved. Keep the exact program and input files.";
    }else{
      const a=data.audit;
      if(!a?.verified||!Array.isArray(a.coverage))throw Error("Invalid audit result.");
      label.textContent="Verified "+a.claim_count+" claim(s). "+(a.program_verified?
        "Program and inputs checked.":"CSV comparison checked; program source not attested.");
      label.title=a.coverage.join("; ");
    }
  }catch(e){if(ticket===revision&&key===active)label.textContent=e.message;}
  finally{buttons.forEach(b=>b.disabled=false);}
}
$("save-evidence").onclick=()=>evidenceExchange("export-evidence");
$("verify-evidence").onclick=()=>$("evidence-file").click();
$("evidence-file").onchange=async e=>{
  const file=e.target.files[0],ticket=revision,key=active;
  e.target.value="";
  if(!file)return;
  if(file.size>3500000){$("evidence-status").textContent="Use the CLI for evidence over 3.5 MB.";return;}
  try{
    const content=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
    if(ticket===revision&&key===active)await evidenceExchange("verify-evidence",content);
  }catch{if(ticket===revision&&key===active)$("evidence-status").textContent="Choose a UTF-8 evidence JSON file.";}
};

$("json").onclick=()=>{raw=true;render();};$("visual").onclick=()=>{raw=false;render();};
fetch("/gallery.json").then(r=>r.json()).then(data=>{
  gallery=data;
  for(const [key,name] of Object.entries(names)){
    const b=node(document.querySelector("nav"),"button",name);b.dataset.key=key;b.onclick=()=>choose(key);
  }
  choose("ask.kvz");
}).catch(e=>fail(e.message));
