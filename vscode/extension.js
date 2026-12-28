"use strict";
const api=require("vscode"), core=require("./core");
const range=r=>new api.Range(r.start.line,r.start.character,r.end.line,r.end.character);
exports.activate=context=>{
  const l=api.languages, lang="kivrenza", w=api.workspace;
  const problems=l.createDiagnosticCollection(lang);
  function update(doc){
    if(doc.languageId!==lang){problems.delete(doc.uri);return;}
    const ds=core.analyse(doc.getText()).diagnostics;
    problems.set(doc.uri,ds.map(d=>{
      const diagnostic=new api.Diagnostic(range(d.range),d.message,api.DiagnosticSeverity.Error);
      if(d.code)diagnostic.code=d.code;
      diagnostic.source="Kivrenza";
      return diagnostic;
    }));
  }
  if(l.registerCodeActionsProvider){
    context.subscriptions.push(l.registerCodeActionsProvider(lang,{
      provideCodeActions(doc,selection){
        return core.analyse(doc.getText()).diagnostics.filter(d=>d.fix&&range(d.range).intersection(selection))
          .map(d=>{
            const action=new api.CodeAction("Use "+d.fix,api.CodeActionKind.QuickFix);
            action.edit=new api.WorkspaceEdit();
            action.edit.replace(doc.uri,range(d.range),d.fix);
            return action;
          });
      }
    }));
  }
  context.subscriptions.push(problems,
    w.onDidOpenTextDocument(update),w.onDidChangeTextDocument(e=>update(e.document)),
    w.onDidCloseTextDocument(d=>problems.delete(d.uri)),
    l.registerCompletionItemProvider(lang,{
      provideCompletionItems(doc,p){
        return core.complete(doc.getText(),p).map(({label,detail})=>{
          const item=new api.CompletionItem(label);
          item.detail=detail;return item;
        });
      }
    },":"),
    l.registerHoverProvider(lang,{
      provideHover(doc,p){
        const text=core.hover(doc.getText(),p);
        if(text)return new api.Hover(new api.MarkdownString().appendText(text));
      }
    }),
    l.registerDefinitionProvider(lang,{
      provideDefinition(doc,p){
        const def=core.definition(doc.getText(),p);
        if(def)return new api.Location(doc.uri,range(def.range));
      }
    }),
    l.registerDocumentFormattingEditProvider(lang,{
      provideDocumentFormattingEdits(doc,o){
        const s=doc.getText(),formatted=core.format(s,o.tabSize,o.insertSpaces);
        return s===formatted?[]:[api.TextEdit.replace(range(core.fullRange(s)),formatted)];
      }
    }));
  w.textDocuments.forEach(update);
};
