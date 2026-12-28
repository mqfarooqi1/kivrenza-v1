const v=require("vscode"),assert=require("node:assert/strict");
exports.run=async()=>{
  const doc=await v.workspace.openTextDocument(v.Uri.file(require("node:path").resolve(__dirname,"../uncertainty.kvz")));
  await v.window.showTextDocument(doc);
  assert.equal(doc.languageId,"kivrenza");
  await v.extensions.getExtension("mqfarooqi1.kivrenza-language").activate();
  const query=(name,pos)=>v.commands.executeCommand("vscode.execute"+name+"Provider",doc.uri,pos);
  const target=new v.Position(6,20);
  const locations=await query("Definition",target);
  assert.equal(locations[0].range.start.line,4);
  assert.ok((await query("Hover",target)).length);
  const list=await query("CompletionItem",new v.Position(1,8));
  assert.ok(list.items.some(i=>i.label==="uncertain"));
  const tmp=await v.workspace.openTextDocument({language:"kivrenza",content:"x:bad=4"});
  await v.window.showTextDocument(tmp);
  const edits=await v.commands.executeCommand("vscode.executeFormatDocumentProvider",tmp.uri,{insertSpaces:true,tabSize:4});
  assert.equal(edits[0].newText,"x : bad = 4");
  await new Promise(resolve=>setTimeout(resolve,300));
  assert.ok(v.languages.getDiagnostics(tmp.uri).some(d=>d.message.includes("Unknown type")));
  console.log("KIVRENZA_HOST_PASS");
};

