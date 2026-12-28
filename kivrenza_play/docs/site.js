"use strict";
const get=id=>document.getElementById(id);
function measure(values,q){
  const xs=[...values].sort((a,b)=>a-b);
  if(q===null)return xs.reduce((a,b)=>a+b,0)/xs.length;
  const scaled=(xs.length-1)*q, i=Math.floor(scaled/100), f=scaled%100;
  return (xs[i]*(100-f)+(xs[i+1]??xs[i])*f)/100;
}
function firstFailure(q,value){
  const rows=[8,10,12,10], ref=measure([18,22],q);
  for(let i=1;i<=10;i++){
    rows.push(value);
    if(measure(rows,q)>=ref)return i;
  }
  return null;
}
function update(){
  const x=Number(get("wait").value);
  get("days").textContent=x+" days";get("value").textContent=x;
  get("bars").replaceChildren();
  for(const [name,q] of [["Mean",null],["Median",50],["p90",90]]){
    const n=firstFailure(q,x);
    const bar=document.createElement("div");bar.className="bar";
    const label=document.createElement("span");label.textContent=name;
    const track=document.createElement("div");track.className="track";
    const fill=document.createElement("div");fill.style.width=(n??0)*10+"%";
    track.append(fill);
    const count=document.createElement("b");count.textContent=n===null?"Holds":n+(n===1?" row":" rows");
    bar.append(label,track,count);get("bars").append(bar);
  }
}
get("wait").oninput=update;update();
get("copy").onclick=async()=>{
  try{
    await navigator.clipboard.writeText(get("sample").textContent);
    get("copy").textContent="Copied";
  }catch{
    const range=document.createRange();range.selectNodeContents(get("sample"));
    getSelection().removeAllRanges();getSelection().addRange(range);
    get("copy").textContent="Select & copy";
  }
};
if(location.hostname==="127.0.0.1" && location.pathname==="/docs/"){
  get("play").href="/";get("play").textContent="Open playground →";
}
