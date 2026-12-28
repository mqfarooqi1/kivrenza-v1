const assert=require("node:assert/strict");
const {analyse}=require("./core");
for(const [src,line] of require("../short_cases.json")){
  const issues=analyse(src).diagnostics;
  assert.deepEqual(issues.map(d=>d.range.start.line+1),line?[line]:[],src);
}
console.log("Shared short challenge cases passed");
