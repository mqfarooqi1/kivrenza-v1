"use strict";
// LSP 3.x, full-document sync over standard input/output.
const core=require("./core"),docs=new Map();
let buffer=Buffer.alloc(0),shutdown=false;
function send(message){
  const body=Buffer.from(JSON.stringify({jsonrpc:"2.0",...message}));
  process.stdout.write("Content-Length: "+body.length+"\r\n\r\n");
  process.stdout.write(body);
}
function handle({id,method,params:p={}}){
  const uri=p.textDocument?.uri, source=docs.get(uri)??"";
  const reply=result=>send({id,result});
  const error=(code,message)=>{if(id!==undefined)send({id,error:{code,message}});};
  if(method==="exit")process.exit(shutdown?0:1);
  if(shutdown)return error(-32600,"Server shut down");
  switch(method){
    case "initialize":return reply({capabilities:{textDocumentSync:1,hoverProvider:true,
      definitionProvider:true,documentFormattingProvider:true,completionProvider:{triggerCharacters:[":"]}}});
    case "shutdown":shutdown=true;return reply(null);
    case "textDocument/didOpen":
    case "textDocument/didChange":
    case "textDocument/didClose":{
      if(method.endsWith("Close"))docs.delete(uri);
      else docs.set(uri,p.textDocument.text??p.contentChanges.at(-1).text);
      return send({method:"textDocument/publishDiagnostics",params:{uri,
        diagnostics:docs.has(uri)?core.analyse(docs.get(uri)).diagnostics:[]}});
    }
    case "textDocument/completion":return reply(core.complete(source,p.position));
    case "textDocument/hover":{
      const text=core.hover(source,p.position);
      return reply(text?{contents:{kind:"plaintext",value:text}}:null);
    }
    case "textDocument/definition":{
      const d=core.definition(source,p.position);
      return reply(d?{uri,range:d.range}:null);
    }
    case "textDocument/formatting":{
      const formatted=core.format(source,p.options.tabSize,p.options.insertSpaces);
      return reply(formatted===source?[]:[{range:core.fullRange(source),newText:formatted}]);
    }
    default:return error(-32601,"Unknown request");
  }
}
process.stdin.on("data",chunk=>{
  buffer=Buffer.concat([buffer,chunk]);
  while(true){
    const at=buffer.indexOf("\r\n\r\n");
    if(at<0)return;
    const size=Number(buffer.subarray(0,at).toString().match(/Content-Length:\s*(\d+)/i)?.[1]);
    if(!Number.isSafeInteger(size)||size>16000000)process.exit(1);
    if(buffer.length<at+4+size)return;
    const payload=buffer.subarray(at+4,at+4+size);
    buffer=buffer.subarray(at+4+size);
    let request;
    try{request=JSON.parse(payload);handle(request);}
    catch(e){send({id:request?.id??null,error:{code:request?-32602:-32700,message:e.message}});}
  }
});
