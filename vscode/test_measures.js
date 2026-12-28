const assert=require("node:assert/strict");
const core=require("./core");
for(const [names,code,fix] of require("../measure_cases.json")){
  const src='# title\nfrom "reversal.csv"\n   ask '+names+' of days by year # note\nis 2026 below 2025?';
  const errors=core.analyse(src).diagnostics;
  assert.equal(errors.length,code?1:0,names);
  if(!code)continue;
  const d=errors[0];
  assert.equal(d.code,code,names);
  assert.equal(d.fix??null,fix,names);
  assert.equal(d.range.start.line,2);
  if(fix){
    const lines=src.split("\n"),row=lines[2];
    lines[2]=row.slice(0,d.range.start.character)+fix+row.slice(d.range.end.character);
    assert.equal(core.analyse(lines.join("\n")).diagnostics.length,0);
    assert.ok(lines[2].endsWith(" # note"));
  }
}
console.log("Measure cases passed");

let provider;
const noop=()=>{};
class Range{
  constructor(a,b,c,d){this.start={line:a,character:b};this.end={line:c,character:d};}
  intersection(s){return this.start.line===s.start.line?this:undefined;}
}
const api={Range,CodeActionKind:{QuickFix:"quickfix"},
  CodeAction:class{constructor(title){this.title=title;}},
  WorkspaceEdit:class{replace(uri,range,text){this.change={uri,range,text};}},
  workspace:{textDocuments:[],onDidOpenTextDocument:noop,onDidChangeTextDocument:noop,onDidCloseTextDocument:noop},
  languages:{createDiagnosticCollection:noop,registerCodeActionsProvider:(_,p)=>provider=p,
    registerCompletionItemProvider:noop,registerHoverProvider:noop,registerDefinitionProvider:noop,
    registerDocumentFormattingEditProvider:noop}};
const ext={};
require("node:vm").runInNewContext(require("node:fs").readFileSync(__dirname+"/extension.js","utf8"),
  {exports:ext,require:n=>n==="vscode"?api:require(n)});
ext.activate({subscriptions:[]});
const doc={uri:"sample",getText:()=> 'from "a.csv"\nask avrage of x by y\nis A below B?'};
const actions=provider.provideCodeActions(doc,new Range(1,5,1,5));
assert.equal(actions.length,1);
assert.equal(actions[0].edit.change.text,"mean");
assert.equal(actions[0].edit.change.range.start.character,4);
assert.equal(actions[0].edit.change.range.end.character,10);
assert.equal(provider.provideCodeActions(doc,new Range(0,0,0,0)).length,0);
console.log("Quick fix provider fixture passed");
