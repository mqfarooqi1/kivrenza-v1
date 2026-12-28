"use strict";
const docs = {
  each:"Run a block for each numeric CSV row, or specify minimum subgroup coverage.",
  connect:"Match a second CSV by a shared key immediately after take.",
  expect:"Validate input columns or require a many-to-one connection.",
  unique:"Require a nonblank identifier that occurs exactly once.",
  money:"Require signed or unsigned digits with up to two decimal places.",
  repair:"Suggest a source check without modifying any record.",
  quarantine:"Exclude every invalid input row and record its rule failures.",
  failure:"Specify how to handle contract violations.",
  explain:"Explain the first two groups after ranking a summary measure.",
  ranking:"Compare the first two scores and their gap.",
  test:"Test first place by removing each retained row in turn.",
  stability:"Check first place under every single deletion.",
  visualise:"Draw a summary measure by its group column.",
  highlight:"Mark a sensitive leader after ranking the displayed measure.",
  unstable:"Test whether first place survives every single deletion.",
  show:"Display evidence, a series, or one value using show SERIES at POSITION.",
  trace:"Trace dependencies or expressions after displaying a series.",
  expressions:"Show the source expression closure and exact uncertainty coefficients.",
  evidence:"Source row numbers and linked lookup rows.",
  simulate:"Change numeric input columns, then recompute the last derived total.",
  rises:"Multiply by one plus the percentage rate.",
  falls:"Reduce by a percentage up to 100%.",
  original:"Compare the same retained rows before and after changes.",
  difference:"Separate individual effects and their interaction.",
  impact:"Show original and scenario totals on a common scale.",
  achieve:"Set a lower or upper bound on the last derived total.",
  adjust:"Permit a common percentage adjustment to this numeric input.",
  limit:"Bound the absolute percentage change of each adjustable input.",
  find:"Minimise the largest absolute percentage adjustment.",
  alternatives:"Compare combined changes with each input alone.",
  confidence:"Required one-sided success probability from 50% to below 100%.",
  uncertainty:"Fixed normal standard deviation of the total.",
  safest:"Maximise success probability under the percentage cap.",
  risks:"Explain success and failure probabilities and the one-sided bound.",
  investigate:"Compare binary outcomes across two exposure levels.",
  consider:"Specify pre-exposure grouping fields.",
  affects:"State a question. Association alone cannot establish cause.",
  assumptions:"Review conditions for causal interpretation.",
  sensitivity:"Check single deletions and hypothetical additive bias.",
  observe:"Model a numeric series over consecutive YYYY-MM months.",
  detect:"Report trend or compare annual models.",
  identify:"Flag unusual year-on-year changes.",
  forecast:"Predict 1 to 24 monthly values with empirical bands.",
  future:"Show history and projected months.",
  learn:"Compare binary classifiers with a separate test sample.",
  using:"List numeric predictors available before the outcome.",
  validate:"Use automatically, by group_id, or over an ISO date column.",
  gap:"Exclude complete observed periods before validation and test.",
  predictions:"Inspect held-out probability estimates.",
  reliability:"Compare predicted and observed rates.",
  performance:"Display accuracy and validation scores.",
  understand:"Profile retained data without modifying rows.",
  discover:"Inspect inferred structure or numeric correlations.",
  assess:"Measure the fraction of nonblank cells.",
  suggest:"Recommend checks based on profile findings.",
  profile:"Explore quality findings and flagged source rows.",
  take:"Read a sibling UTF-8 CSV into a pipeline.",
  keep:"Filter by numeric comparison, text equality or missing values.",
  fill:"Replace blanks in one column and trace the changed rows.",
  present:"Keep cells containing a non-whitespace value.",
  trim:"Remove surrounding whitespace.",
  lower:"Convert text to lowercase.",
  upper:"Convert text to uppercase.",
  days_between:"Signed calendar days from the first ISO date to the second.",
  derive:"Create a text or numeric column from earlier columns.",
  summarise:"Group by one column and compute named measures.",
  rank:"Sort by one numeric column.",
  ascending:"Smallest value first.",
  descending:"Largest value first.",
  define:"Define a numeric function with optional requirements and one final return.",
  require:"Check a certain parameter against a decimal limit before evaluating the return.",
  let:"Bind a numeric expression to a new name.",
  import:"Load definitions from a sibling .kvz file.",
  when:"Compare exact values or a probability against a threshold.",
  otherwise:"Run this branch when the comparison fails.",
  totals:"Use reveal totals for per-group counts in a streaming summary.",
  reveal:"Display a pipeline table, quoted message or result.",
  return:"Give the numeric result of a function.",
  explore:"Compare separate categorical splits, ranked by absolute mix contribution. Include mean.",
  within:"Compare within each stratum. Add at least N each to require coverage.",
  from:"Choose a CSV or Parquet file for a question.",
  ask:"List measures once, followed by of COLUMN by GROUP.",
  is:"Compare two group labels with below or above.",
  try:"Optional: try up to 10 more at 40.",
  use:"Select a CSV relative to the program file.",
  group:"Group observations by exact column labels.",
  claim:"Compare the same statistic across two groups. A tie fails.",
  breakpoint:"Find the first failure after adding fixed-value observations.",
  reversal:"Cross the reference strictly. A tie is insufficient.",
  replay:"Check the selected source records on a copy of the target.",
  retain:"Keep at least this many target records after hypothetical removals.",
  removing:"Remove records from the first group only. A strict reversal must cross the reference.",
  challenge:"Find a minimum edit witness, or test the target population mix.",
  missing:"Inclusive bounds for newly inserted observations.",
  measurement:"Maximum absolute correction per original observation.",
  budget:"Maximum number of edits. One original observation must remain.",
  world:"Define a scenario. The first world is the baseline.",
  extends:"Inherit an earlier world. Override existing inputs without changing type.",
  compare:"Evaluate outputs in every world relative to the baseline.",
  uncertain:"Independent normal input: mean +/- standard deviation.",
  estimate:"Linear expression preserving dependencies on shared sources.",
  probability:"Probability of a strict comparison. Output only.",
  effect:"Standardise a binary comparison. Causal assumptions remain unverified.",
  exposure:"Binary column. Contrast is level 1 minus level 0.",
  outcome:"Binary event column, coded 0 or 1.",
  adjust:"Stratify by one or more categorical columns.",
  standardize:"Weight both arms by the pooled sample distribution.",
  mean:"Arithmetic mean.", median:"Interpolated 50th percentile.",
  sum:"Sum of observations.", min:"Smallest observation.", max:"Largest observation."
};
const tokens = ["least","each","of","below","above","more",...Object.keys(docs), "by","add","up","to","records","at","between","and","error","allow","removal","sample","mix", "p10","p90","p95","p99"];
const pos=(line,character)=>({line,character});
const range=(line,start,end)=>({start:pos(line,start),end:pos(line,end)});
const lines=s=>s.split(/\r?\n/);
function mask(line) {
  return line.replace(/"[^"]*"?|#.*/g, m=>" ".repeat(m.length));
}
const measures=new Map([
  ["mean","Mean adds the values and divides by their count."],
  ["median","Median gives the middle value, averaging the middle pair for an even count."],
  ["min","Min selects the smallest value."],["max","Max selects the largest value."],
  ["sum","Sum adds all values."]
]);
const aliases=new Map([["avg","mean"],["average","mean"],["avrage","mean"],
  ["minimum","min"],["maximum","max"],["total","sum"]]);
function near(word,name){
  if(Math.abs(word.length-name.length)>1)return false;
  if(word.length<name.length)return near(name,word);
  if(word.length>name.length)return [...word].some((_,i)=>word.slice(0,i)+word.slice(i+1)===name);
  const diffs=[...word].map((c,i)=>c===name[i]?-1:i).filter(i=>i>=0);
  const [i,j]=diffs;
  return diffs.length<=1||(diffs.length===2&&j===i+1&&word[i]===name[j]&&word[j]===name[i]);
}
function suggestion(token){
  const word=token.toLowerCase();
  if(measures.has(word))return word;
  if(aliases.has(word))return aliases.get(word);
  if(!/^[a-z]{3,7}$/.test(word))return null;
  const choices=[...measures.keys()].filter(name=>near(word,name));
  return choices.length===1?choices[0]:null;
}
function checkMeasures(line,i,diagnostics){
  const match=/^(\s*ask\s+)(.+?)\s+of\s+\w+\s+by\s+\w+\s*$/.exec(line);
  if(!match)return false;
  const parts=match[2].split(","), stats=parts.map(x=>x.trim());
  let offset=match[1].length;
  for(const [n,part] of parts.entries()){
    const token=stats[n],start=offset+part.length-part.trimStart().length;
    offset+=part.length+1;
    let code,message,fix;
    if(!token){code="AX103";message="Missing measure. Put one measure between commas.";}
    else if(stats.indexOf(token)<n){code="AX102";message="List each measure only once.";}
    else if(measures.has(token)||/^p(?:[0-9]{1,2}|100)$/.test(token))continue;
    else if(/^[pP][+-]?[0-9.]+$/.test(token)){code="AX104";message="Use p0 through p100, for example p90.";}
    else{
      code="AX101";
      const choice=suggestion(token);
      message="Unknown measure. Choose a distinct measure from mean, median, min, max, sum or p0 through p100.";
      if(choice&&!stats.includes(choice)){
        fix=choice;
        message="Did you mean "+fix+"? "+measures.get(fix);
      }
    }
    diagnostics.push({range:range(i,start,start+Math.max(1,token.length)),code,message,fix,severity:1,source:"Kivrenza"});
    return true;
  }
  return false;
}
function analyse(source) {
  const definitions=[], diagnostics=[], stack=[], worlds=new Map();
  let scope="", claim="", form="";
  const add=(line,start,length,message)=>diagnostics.push({
    range:range(line,start,start+length),message,severity:1,source:"Kivrenza"
  });
  lines(source).forEach((original,i)=>{
    const line=mask(original), text=line.trim();
    if (!text) return;
    if (!form) form=/^take\s+/.test(original.trim())?"pipeline":/^(?:use|from)\s+"/.test(original.trim())?"csv":/^world\s/.test(text)?"world":"model";
    const problem=(name,msg)=>add(i,Math.max(0,line.indexOf(name)),name.length,msg);
    const def=(name,kind,at,owner)=>definitions.push({name,kind,scope:owner,line:i,
      range:range(i,at,at+name.length),detail:original.trim()});
    for(const m of line.matchAll(/[{}()[\]]/g)){
      const ch=m[0];
      if ("{([".includes(ch)) stack.push([ch,i,m.index]);
      else if (stack.length && "})]"["{([".indexOf(stack.at(-1)[0])]===ch) stack.pop();
      else add(i,m.index,1,"Unmatched closing delimiter.");
    }
    const header=/^(world|claim|effect)\s+(\w+)(?:\s+extends\s+(\w+))?/.exec(text);
    if(header){
      const [,kind,name,parent]=header;
      def(name,kind,line.indexOf(name,line.indexOf(kind)+kind.length),"");
      if(kind==="claim")claim=name;
      if(kind==="world"){
        if(worlds.has(name))problem(name,"Duplicate world.");
        if(parent&&!worlds.has(parent))problem(parent,"Extend an earlier world.");
        if(!parent&&worlds.size)problem(name,"A child world must extend an earlier world.");
        scope=name;worlds.set(name,parent);
      }
    }
    if(/^compare\s*\{/.test(text))scope="@compare";
    const ref=/^(?:breakpoint|challenge)\s+(\w+)/.exec(text);
    if(ref&&claim&&ref[1]!==claim)problem(ref[1],"Expected claim "+claim+".");
    if(form==="pipeline"){
      if(/^\w+\s+(?:rises|falls)\s+\d+(?:\.\d+)?%$/.test(text))return;
      if(/^\w+\s+(?:(?:is\s+)?(?:present|unique|money|date|integer|email)$|between\s+|(?:>=|<=|==|!=|>|<)\s*)/.test(text))return;
      const col=/^(?:derive\s+)?(\w+)\s*=\s*(.*)$/.exec(text);
      if(col){
        if(!col[2])problem(col[1],"Missing expression.");
        def(col[1],"column",line.indexOf(col[1],text.startsWith("derive ")?line.indexOf("derive")+6:0),"");
      }else if(!/^(?:take|understand|discover|assess|suggest|learn|gap|using|validate|observe|detect|identify|forecast|investigate|consider|confidence|uncertainty|achieve|adjust|limit|find|simulate|compare|on|quarantine|visualise|highlight|show|explain|test|connect|expect|keep|fill|rank|summarise|reveal)\b|^}$/.test(text)){
        problem(text,"Expected keep, fill, derive, summarise by, rank or reveal.");
      }
      return;
    }
    if(form==="csv")return;
    if(form==="model"){
      const fn=/^define\s+(\w+)\s*\(([^()]*)\)\s*\{/.exec(text) ||
               /^define\s+(\w+)\s+from\s+\w+\s+to\s+\w+$/.exec(text);
      const series=/^(\w+)\s*=\s*(?:\[|\w+\s+across\s+\w+$)/.exec(text);
      if(series){def(series[1],"series",line.indexOf(series[1]),"");return;}
      const binding=/^let\s+(\w+)\s*=\s*(.*)$/.exec(text);
      if(fn){def(fn[1],"function",line.indexOf(fn[1],line.indexOf("define")+6),"");return;}
      if(binding){if(!binding[2])problem(binding[1],"Missing expression.");def(binding[1],"estimate",line.indexOf(binding[1],line.indexOf("let")+3),"");return;}
      if(/^(?:each|import|reveal|show|explain|trace|return|require|when|otherwise)\b|^}\s*otherwise\b/.test(text))return;
    }
    if(text==="}"){scope="";return;}
    if(header||/^compare\s*\{/.test(text))return;
    const decl=/^([a-zA-Z_]\w*)\s*:\s*(\w+)\s*=\s*(.*)$/.exec(text);
    if(!decl){problem(text,"Expected name : type = expression or a block header.");return;}
    const [,name,type,rhs]=decl;
    if(!["uncertain","estimate","probability"].includes(type))problem(type,"Unknown type. Use uncertain, estimate or probability.");
    if(!rhs)problem(name,"Missing expression.");
    if(type==="probability"&&!/^[^<>=]+[<>][^<>=]+$/.test(rhs))problem(name,"Use one strict comparison (< or >).");
    if(type==="uncertain"&&!/(\+\/-|\u00b1)/.test(rhs))problem(name,"Expected mean +/- standard deviation.");
    const local=definitions.filter(d=>d.scope===scope&&d.name===name&&!["world","claim","effect"].includes(d.kind));
    if(local.length)problem(name,"Duplicate declaration in this scope.");
    const baseline=worlds.keys().next().value;
    if(scope && scope!=="@compare" && scope!==baseline &&
       !definitions.some(d=>d.scope===baseline&&d.name===name&&d.kind===type))
      problem(name,"Override a baseline input with the same type.");
    def(name,type,line.indexOf(name),scope);
  });
  for(const [ch,i,start] of stack)add(i,start,1,"Unclosed "+ch);
  if(form==="csv"){
    const masked=lines(source).map(mask).join("\n");
    const code=masked.split("\n").map((line,i)=>({text:line.trim(),i})).filter(x=>x.text);
    if(code[0]?.text==="from"){
      const invalid=code[1]&&checkMeasures(masked.split("\n")[code[1].i],code[1].i,diagnostics);
      const k=code.findIndex(x=>/^challenge\b/.test(x.text));
      if(k>=0&&!invalid){
        const mark=(x,msg)=>add(x.i,0,lines(source)[x.i].length,msg);
        const paired=/^follow\s+people\s+by\b/.test(code[1]?.text);
        const people=/\s(?:person|people)$/.test(code[k].text);
        if(paired||people){
          const next=k+(paired?1:2);
          const valid=paired
            ? /^challenge\s+the\s+conclusion\s+by\s+removing\s+up\s+to\s+\d+\s+(people|person)$/
            : /^challenge\s+[A-Za-z_]\w*\s+by\s+removing\s+up\s+to\s+\d+\s+(people|person)$/;
          if(!valid.test(code[k].text))mark(code[k],"Use a person removal budget.");
          else if(paired && k!==( /^show\s+who\s+improved$/.test(code[4]?.text)?5:4))
            mark(code[k],"Put the challenge after the direction and optional show statement.");
          else if(!paired && (k!==3||!/^ask\s+mean\s+of\s+\w+\s+by\s+\w+$/.test(code[1].text)))
            mark(code[k],"Use an ask mean comparison before the challenge.");
          else if(!paired && !/^identify\s+people\s+by\s+[A-Za-z_]\w*$/.test(code[k+1]?.text))
            mark(code[k+1]||code[k],"Identify people by a distinct ID column.");
          else if(code[next]&&!/^retain\s+at\s+least\s+[1-9]\d*\s+(person|people)$/.test(code[next].text))
            mark(code[next],"Use retain at least 2 people.");
          else if(code[next+1])mark(code[next+1],"Retain must be the final statement.");
        }else if(k!==3)mark(code[k],"Put challenge directly after the comparison.");
        else if(!/^ask\s+mean\s+of\s+\w+\s+by\s+\w+$/.test(code[1].text))
          mark(code[1],"Use ask mean alone for a removal challenge.");
        else if(!/^challenge\s+[A-Za-z_]\w*\s+by\s+removing\s+up\s+to\s+\d+\s+records?$/.test(code[k].text))
          mark(code[k],"Try challenge faster by removing up to 2 records.");
        else if(code.length>4&&!/^retain\s+at\s+least\s+[1-9]\d*\s+records?$/.test(code[4].text))
          mark(code[4],"Use retain at least 2 records with a positive count.");
        else if(code.length>5)mark(code[5],"Retain must be the final statement.");
      }
    }
    const calls=[...masked.matchAll(/\b([a-zA-Z_]\w*)\s*\(\s*([a-zA-Z_]\w*)\s*\[/g)];
    function issue(call,message){
      const prefix=masked.slice(0,call.index).split("\n");
      add(prefix.length-1,prefix.at(-1).length,call[1].length,message);
    }
    for(const call of calls){
      if(!/^(mean|median|sum|min|max|p\d\d?|p100)$/.test(call[1]))
        issue(call,"Unknown statistic. Use mean, median, sum, min, max or p0 to p100.");
    }
    if(calls.length===2){
      if(calls[0][1]!==calls[1][1]||calls[0][2]!==calls[1][2])
        issue(calls[1],"Both comparisons need the same statistic and column.");
      if(/\bchallenge\s+\w+\s*\{/.test(masked)&&calls[0][1]!=="mean")
        issue(calls[0],"Mixed-edit challenges require mean.");
    }
  }
  return {definitions,diagnostics,worlds};
}
function wordAt(source,p){
  const line=mask(lines(source)[p.line]||"");
  return [...line.matchAll(/[A-Za-z_]\w*/g)].find(m=>m.index<=p.character&&m.index+m[0].length>=p.character)?.[0];
}
function definition(source,p){
  const name=wordAt(source,p);
  const {definitions,worlds}=analyse(source);
  const candidates=definitions.filter(d=>d.name===name&&d.line<=p.line);
  const here=lines(source)[p.line]||"";
  if(/\bextends\s+/.test(here))return candidates.find(d=>d.kind==="world");
  if(/^\s*(challenge|breakpoint)\s+/.test(here))return candidates.find(d=>d.kind==="claim");
  const header=lines(source).slice(0,p.line+1).reverse().find(l=>/^\s*(world\s|compare\s*\{)/.test(l))||"";
  const scope=header.match(/^\s*world\s+(\w+)/)?.[1]||"@compare";
  return candidates.find(d=>d.scope===scope)||candidates.find(d=>d.scope===worlds.keys().next().value)||candidates[0];
}
function hover(source,p){
  const name=wordAt(source,p), d=definition(source,p);
  return d?.detail||docs[name]||(/^p(\d{1,2}|100)$/.test(name)?"Linearly interpolated percentile.":null);
}
function complete(source,p){
  const left=lines(source)[p.line]?.slice(0,p.character)||"";
  const defs=analyse(source).definitions.filter(d=>d.line<p.line);
  const labels=/:\s*\w*$/.test(left)?["uncertain","estimate","probability"]:
    /\bextends\s+\w*$/.test(left)?defs.filter(d=>d.kind==="world").map(d=>d.name):
    /^\s*(challenge|breakpoint)\s+\w*$/.test(left)?defs.filter(d=>d.kind==="claim").map(d=>d.name):
    [...tokens,...defs.filter(d=>["estimate","uncertain","function","column"].includes(d.kind)).map(d=>d.name)];
  return [...new Set(labels)].map(label=>({label,detail:docs[label]||defs.find(d=>d.name===label)?.detail||"Kivrenza"}));
}
function format(source,width=4,spaces=true){
  let level=0,inRange=false;
  return lines(source).map(line=>{
    const t=line.trim(),clean=mask(t).trim();
    const indent=Math.max(0,level-Number(clean.startsWith("}")))+Number(inRange);
    if(/^define\s+\w+\s+from\s+\w+\s+to\s+\w+$/.test(clean))inRange=true;
    if(/^return\s/.test(clean))inRange=false;
    level=Math.max(0,level+(clean.match(/{/g)||[]).length-(clean.match(/}/g)||[]).length);
    const body=t.replace(/^([a-zA-Z_]\w*)\s*:\s*(\w+)\s*=\s*/,"$1 : $2 = ");
    return body? (spaces?" ".repeat(Math.min(width,16)):"\t").repeat(indent)+body:"";
  }).join(source.includes("\r\n")?"\r\n":"\n");
}
function fullRange(s){const a=lines(s);return {start:pos(0,0),end:pos(a.length-1,a.at(-1).length)};}
module.exports={analyse,complete,hover,definition,format,fullRange};
