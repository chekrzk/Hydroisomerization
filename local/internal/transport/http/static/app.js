"use strict";
const byID = id => document.getElementById(id);
const form = byID("simulation"), runs = byID("runs"), view = byID("view");
const species = byID("species"), moment = byID("time"), files = byID("file");
const statusLine = byID("status"), sampling = byID("sampling");
const chart = byID("chart");
new ResizeObserver(()=>{
  if(chart.data && chart.clientWidth && chart._fullLayout?.width!==chart.clientWidth){
    Plotly.relayout(chart,{width:chart.clientWidth});
  }
}).observe(chart);
const tableFiles = ["profiles","averages","conversion","reaction_rates","surface_fluxes",
  "average_sources","balance_residuals","effective_diffusivities","solver_statistics","thiele_diagnostic"];
for(const name of tableFiles) files.add(new Option(name+".csv"));
const states={queued:"В очереди",running:"Идёт расчёт",failed:"Ошибка",cancelled:"Отменён",done:"Готово"};
const running = j => ["queued","running"].includes(j.Status);
let jobs=[], timer, last="", controller;
const current=()=>jobs.find(j=>j.ID===runs.value);
const url=name=>"/api/runs/"+encodeURIComponent(runs.value)+"/"+name;
const updateLink=()=>byID("download").href=url(files.value)+"?download";
files.onchange=updateLink;
function samplingMode(){
  for(const name of ["Points","Interval"]){
    const field=form.elements[name];
    field.parentElement.hidden=field.disabled=name!==sampling.value;
  }
}
sampling.onchange=samplingMode;
samplingMode();
for(const name of ["H2","C16"]) form.elements[name].oninput=e=>{
  if(e.target.value!=="") form.elements[name==="H2"?"C16":"H2"].value=+(1-e.target.valueAsNumber).toFixed(12);
};
byID("reuse").onclick=()=>{
  const p=current().Params;
  for(const [key,val] of Object.entries(p)) if(form.elements[key]&&!(key==="Points"&&!val))form.elements[key].value=val;
  sampling.value=p.Points?"Points":"Interval";samplingMode();
};
async function request(path,options){
  const res=await fetch(path,options);
  if(!res.ok)throw Error((await res.text()).trim()||"Ошибка HTTP "+res.status);
  return res;
}
function report(err){byID("message").textContent=err.message}
form.onsubmit=async e=>{
  e.preventDefault();
  const submit=form.querySelector("button");
  const values=Object.fromEntries(new FormData(form));
  for(const key of Object.keys(values)) if(!["Name","Diffusion"].includes(key)) values[key]=Number(values[key]);
  submit.disabled=true;
  byID("message").textContent="";
  try{
    const res=await request("/api/runs",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(values)});
    const job=await res.json();
    await reload(job.ID);
  }catch(err){report(err)}finally{submit.disabled=false}
};
byID("cancel").onclick=async()=>{
  try{await request("/api/runs/"+encodeURIComponent(runs.value),{method:"DELETE"});await reload()}
  catch(err){report(err)}
};
let refreshID=0;
async function reload(select){
  clearTimeout(timer);
  const id=++refreshID;
  try{
    const next=await (await request("/api/runs")).json();
    if(id!==refreshID)return;
    const previous=select||runs.value;
    jobs=next;
    runs.replaceChildren(...jobs.map(j=>new Option(j.Params.Name+" · "+states[j.Status]+" · "+j.ID,j.ID)));
    if(jobs.some(j=>j.ID===previous))runs.value=previous;
    if(jobs.some(running))timer=setTimeout(reload,1000);
    show();
  }catch(err){report(err)}
}
function show(){
  const job=current();
  const key=job?job.ID+job.Status:"empty";
  if(key===last)return;
  last=key;
  controller?.abort();
  byID("cancel").hidden=!job||!running(job);
  byID("reuse").hidden=!job?.Params.Cells;
  byID("results").hidden=job?.Status!=="done";
  byID("empty").hidden=!!job;
  runs.disabled=!job;
  statusLine.dataset.error=String(job?.Status==="failed");
  statusLine.textContent="";
  if(!job)return;
  const p=job.Params;
  statusLine.textContent=[states[job.Status],p.Cells?p.TemperatureC+" °C · "+p.RadiusMM+" мм · "+p.Cells+" ячеек":"",job.Error].filter(Boolean).join(" · ");
  if(job.Status==="failed"){
    const link=document.createElement("a");link.href=url("solver.log");link.textContent="Лог";statusLine.append(link);
  }
  if(job.Status==="done"){updateLink();plot()}
}
runs.onchange=show;
view.onchange=()=>{species.replaceChildren();plot()};
species.onchange=()=>plot();
moment.onchange=()=>plot();

// Process profiles line by line. Keep only the selected component and radial slice.
async function rows(response,consume){
  const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest="";
  for(;;){
    const {value,done}=await reader.read();
    const lines=(rest+(value||"")).split("\n");
    rest=done?"":lines.pop();
    for(const line of lines)if(line.trim())consume(line.replaceAll('"',"").trim().split(","));
    if(done)break;
  }
}
const numeric=x=>x?.trim()!==""&&Number.isFinite(Number(x))?Number(x):null;
function options(select,values){
  const old=select.value;
  select.replaceChildren(...values.map(v=>new Option(v,v)));
  if(values.includes(old))select.value=old;
}
async function plot(){
  controller?.abort();controller=new AbortController();
  const signal=controller.signal;
  const kind=view.value, radial=kind==="profile", profile=radial||kind==="center";
  const table=profile?"profiles":kind==="eta"?"reaction_rates":kind;
  const test=kind==="thiele_diagnostic", diffusivity=kind==="effective_diffusivities";
  species.hidden=test||diffusivity||kind==="conversion";
  moment.hidden=!radial;
  const host=byID("chart");
  files.value=table+".csv";updateLink();
  const traces=[];
  function line(name,color,dash){
    const data={name,x:[],y:[],type:"scatter",mode:"lines",line:{width:2.6,color,dash}};
    traces.push(data);return (x,y)=>{data.x.push(x);data.y.push(y)};
  }
  const first=line(view.selectedOptions[0].text,"#087f78");
  let second;
  if(kind==="center"||test){
    traces[0].name=test?"Аналитика":"Центр";
    second=line(test?"МКO, 200 ячеек":"Внешняя ячейка","#de772b","dash");
  }
  if(diffusivity)traces[0].type="bar";
  let index,previous=null,cellValue,times=[],chosen=moment.value;
  try{
    const res=await request(url(table+".csv"),{signal});
    await rows(res,row=>{
      if(index===undefined){
        if(!species.hidden){
          let names=row.slice(profile?3:1);
          if(table==="reaction_rates")names=names.filter(name=>name.startsWith(kind==="eta"?"eta_":"R"));
          options(species,names);
        }
        index=species.hidden?1:row.indexOf(species.value);
        return;
      }
      const t=Number(row[0]),y=numeric(row[index]);
      if(profile){
        if(t!==previous){
          if(radial)times.push(String(t));
          else {if(previous!==null)second(previous,cellValue);first(t,y)}
          previous=t;
        }
        if(radial&&String(t)===(chosen||times[0]))first(Number(row[2])*1000,y);
        cellValue=y;
      }else if(diffusivity)first(row[0],y);
      else if(test){first(t,y);second(t,numeric(row[2]))}
      else first(t,kind==="conversion"&&y!==null?y*100:y);
    });
    if(signal.aborted)return;
    if(kind==="center"&&previous!==null)second(previous,cellValue);
    if(radial){
      options(moment,times);
      if(!chosen||!times.includes(chosen))moment.value=times.at(-1);
      for(const o of moment.options)o.textContent=Number(Number(o.value).toPrecision(8))+" с";
      if(moment.value!==chosen && times.length)return plot();
    }
    const units={conversion:"Истощение, %",eta:"η",surface_fluxes:"моль/(м²·с)",effective_diffusivities:"м²/с",thiele_diagnostic:"η",center:"моль/м³",profile:"моль/м³",averages:"моль/м³"};
    const xTitle=radial?"Радиус, мм":test?"Модуль Тиле φ":diffusivity?"Компонент":"Время, с";
    const layout={width:host.clientWidth,margin:{t:16,r:16,b:68,l:72},showlegend:traces.length>1,legend:{orientation:"h",y:1.13},
      font:{family:"Segoe UI, sans-serif",color:"#365269"},hovermode:"x unified",
      xaxis:{title:{text:xTitle},type:test?"log":diffusivity?"category":"linear",gridcolor:"#edf1f5",automargin:true},
      yaxis:{title:{text:units[kind]||"моль/(м³·с)"},gridcolor:"#e5edf2",automargin:true}};
    await Plotly.react(host,traces,layout,{responsive:true,displaylogo:false,scrollZoom:true});
  }catch(err){
    if(signal.aborted)return;
    if(window.Plotly)Plotly.purge(host);
    statusLine.textContent="Не удалось построить график: "+err.message;
  }
}
reload();
