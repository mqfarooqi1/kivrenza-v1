const assert=require("node:assert/strict"),fs=require("node:fs"),path=require("node:path");
const c=require("./core");
const root=path.resolve(__dirname,"..");
for(const name of fs.readdirSync(root).filter(n=>/\.kvz$/.test(n))){
  const src=fs.readFileSync(path.join(root,name),"utf8");
  assert.deepEqual(c.analyse(src).diagnostics,[],name);
  assert.equal(c.format(c.format(src)),c.format(src));
}
const s="x:uncertain=4 +/- 2\r\ny:estimate=x + 1\r\n";
assert.equal(c.definition(s,{line:1,character:11}).line,0);
assert.equal(c.format(s),"x : uncertain = 4 +/- 2\r\ny : estimate = x + 1\r\n");
assert.equal(c.analyse('use "a{b.csv"\n# }').diagnostics.length,0);
assert.ok(c.analyse("x : unknown = 5\nx : estimate = 8\n{").diagnostics.length>=3);
const uri="file:///demo.kvz",textDocument={uri};
const requests=[
  {id:1,method:"initialize"},
  {method:"textDocument/didOpen",params:{textDocument:{uri,text:s.replace("+/-","\u00b1")}}},
  ...["hover","definition","completion","formatting"].map((m,i)=>({id:2+i,method:"textDocument/"+m,
    params:{textDocument,position:{line:1,character:11},options:{tabSize:4,insertSpaces:true}}})),
  {method:"textDocument/didChange",params:{textDocument,contentChanges:[{text:"x : bad = 42"}]}},
  {method:"textDocument/didClose",params:{textDocument}},
  {id:6,method:"shutdown"},{method:"exit"}
];
const input=requests.map(r=>{
  const data=JSON.stringify({jsonrpc:"2.0",...r});
  return "Content-Length: "+Buffer.byteLength(data)+"\r\n\r\n"+data;
}).join("");
const run=require("node:child_process").spawnSync(process.execPath,[path.join(__dirname,"server.js")],{input});
assert.equal(run.status,0,run.stderr.toString());
const replies=run.stdout.toString().split(/Content-Length: \d+\r\n\r\n/).slice(1).map(x=>JSON.parse(x));
assert.equal(replies.length,9);
assert.match(replies[2].result.contents.value,/uncertain/);
assert.equal(replies[3].result.range.start.line,0);
assert.ok(replies[4].result.some(x=>x.label==="x"));
assert.match(replies[5].result[0].newText,/x : uncertain/);
assert.equal(replies[6].params.diagnostics.length,1);
assert.equal(replies[7].params.diagnostics.length,0);
console.log("Examples, formatter, diagnostics and LSP round trip passed");
const sample=fs.readFileSync(path.join(root,"demo.kvz"),"utf8");
assert.match(c.analyse(sample.replace("mean","p110")).diagnostics[0].message,/statistic/);
assert.match(c.analyse(sample.replace("mean","median")).diagnostics[0].message,/same statistic/);
const providers={},errors=new Map();
class Range {
  constructor(l,c,i,j){this.start={line:l,character:c};this.end={line:i,character:j};}
}
const fake={
  Range,DiagnosticSeverity:{Error:0},
  Diagnostic:class{constructor(range,message){Object.assign(this,{range,message});}},
  Location:class{constructor(uri,range){Object.assign(this,{uri,range});}},
  CompletionItem:class{constructor(label){this.label=label;}},
  Hover:class{constructor(contents){this.contents=contents;}},
  MarkdownString:class{appendText(s){return s;}},
  TextEdit:{replace:(range,newText)=>({range,newText})},
  languages:{createDiagnosticCollection:()=>errors},
  workspace:{textDocuments:[],onDidOpenTextDocument:f=>providers.open=f,
    onDidChangeTextDocument:f=>providers.change=f,onDidCloseTextDocument:f=>providers.close=f}
};
for(const kind of ["CompletionItem","Hover","Definition","DocumentFormattingEdit"])
  fake.languages["register"+kind+"Provider"]=(lang,item)=>{assert.equal(lang,"kivrenza");Object.assign(providers,item);};
const ext={};
require("node:vm").runInNewContext(fs.readFileSync(path.join(__dirname,"extension.js"),"utf8"),
  {exports:ext,require:n=>n==="vscode"?fake:require(n)});
ext.activate({subscriptions:[]});
let content=s;
const doc={uri,languageId:"kivrenza",getText:()=>content},point={line:1,character:11};
providers.open(doc);
assert.equal(errors.get(uri).length,0);
assert.equal(providers.provideDefinition(doc,point).range.start.line,0);
assert.match(providers.provideHover(doc,point).contents,/uncertain/);
assert.ok(providers.provideCompletionItems(doc,point).some(x=>x.label==="x"));
assert.equal(providers.provideDocumentFormattingEdits(doc,{tabSize:4,insertSpaces:true})[0].newText,c.format(s));
content="x:bad=42";
providers.change({document:doc});
assert.equal(errors.get(uri).length,1);
providers.close(doc);
assert.equal(errors.size,0);
console.log("VS Code provider callbacks passed against the API fixture");
