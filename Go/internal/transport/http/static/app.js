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
const tableFiles = ["performance","profiles","averages","conversion","reaction_rates","surface_fluxes",
  "average_sources","balance_residuals","effective_diffusivities","solver_statistics","thiele_diagnostic"];
const filmFiles=["surface_concentrations","film_drop","external_transfer","overall_effectiveness"];
const compare=byID("compare"), summary=byID("metric-values"), skipInitial=byID("skip-initial");
const metrics=new Map([
  ["consumption",{column:"c16_consumption_mol_m3_s",unit:"моль/(м³·с)",note:"Чистая скорость потребления н-C₁₆, усреднённая по объёму гранулы. В начальный момент возможен резкий пик."}],
  ["consumed",{column:"c16_consumed_mol_m3",unit:"моль/м³",note:"Суммарный чистый расход с начала расчёта на единицу объёма гранулы. Учитывается непрерывная подача сырья."}],
  ["isomers",{column:"isomer_flux_mol_m2_s",unit:"моль/(м²·с)",note:"Сумма потоков моно- и мультиразветвлённых изомеров C₁₆ через единицу внешней площади. Положительное направление — из гранулы."}]
]);
const model=form.elements.ModelVersion, film=byID("film"), km=byID("km");
const overrides=Array.from(film.querySelectorAll(".km-value"));
function filmMode(){
  film.hidden=film.disabled=model.value!=="V2.1";
}
model.onchange=filmMode;
filmMode();
const states={queued:"В очереди",running:"Идёт расчёт",failed:"Ошибка",cancelled:"Отменён",done:"Готово"};
const running = j => ["queued","running"].includes(j.Status);
let jobs=[], timer, last="", controller, lastRunID;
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
  for(const [key,val] of Object.entries(p)) if(key!=="Km"&&form.elements[key]&&!(key==="Points"&&!val))form.elements[key].value=val;
  model.value=p.ModelVersion||"V1";
  const ks=p.Km||[1e-5];
  const count=k=>ks.filter(x=>x===k).length;
  const common=ks.reduce((best,k)=>count(k)>count(best)?k:best);
  km.value=common;
  overrides.forEach((field,i)=>field.value=ks.length>1&&ks[i]!==common?ks[i]:"");
  film.querySelector("details").open=p.Km?.length>1;
  filmMode();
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
  for(const key of Object.keys(values)) if(!["Name","Diffusion","ModelVersion"].includes(key)) values[key]=Number(values[key]);
  if(!film.disabled){
    const value=km.valueAsNumber;
    values.Km=overrides.some(f=>f.value!=="")?overrides.map(f=>f.value===""?value:f.valueAsNumber):[value];
    if(values.Km.some(k=>!(k>0)))return report(Error("Все коэффициенты kₘ должны быть больше нуля."));
  }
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
    runs.replaceChildren(...jobs.map(j=>new Option((j.Params.ModelVersion||"V1")+" · "+j.Params.Name+" · "+states[j.Status]+" · "+j.ID,j.ID)));
    if(jobs.some(j=>j.ID===previous))runs.value=previous;
    if(jobs.some(running))timer=setTimeout(reload,1000);
    updateComparison(compare.value);
    show();
  }catch(err){report(err)}
}
function updateComparison(oldCompare){
  const choices=jobs.filter(j=>j.Status==="done"&&j.ID!==runs.value);
  compare.replaceChildren(new Option("Без сравнения",""),...choices.map(j=>new Option(
    [j.Params.ModelVersion,j.Params.Name,j.Params.Cells?j.Params.TemperatureC+" °C · "+j.Params.RadiusMM+" мм":"",j.ID].filter(Boolean).join(" · "),j.ID)));
  if(choices.some(j=>j.ID===oldCompare))compare.value=oldCompare;
}
function show(){
  const job=current();
  lastRunID=job?.ID;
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
  const filmLabel=p.Km?.length===1?"kₘ = "+p.Km[0]+" м/с":p.Km?.length?"kₘ по компонентам":"";
  statusLine.textContent=[states[job.Status],p.ModelVersion||"V1",filmLabel,p.Cells?p.TemperatureC+" °C · "+p.RadiusMM+" мм · "+p.Cells+" ячеек":"",job.Error].filter(Boolean).join(" · ");
  if(job.Status==="failed"){
    const link=document.createElement("a");link.href=url("solver.log");link.textContent="Лог";statusLine.append(link);
  }
  if(job.Status==="done"){
    const isFilm=p.ModelVersion==="V2.1";
    for(const o of view.querySelectorAll("[data-film]"))o.hidden=o.disabled=!isFilm;
    if(view.selectedOptions[0]?.disabled)view.value="center";
    view.querySelector('[value="center"]').textContent=isFilm?"Поток, поверхность и центр":"Центр и поверхность";
    view.querySelector('[value="eta"]').textContent=isFilm?"Внутренняя эффективность":"Фактор эффективности";
    options(files,(isFilm?tableFiles.concat(filmFiles):tableFiles).map(name=>name+".csv"));
    plot();
  }
}
runs.onchange=()=>{
  const swap=compare.value===runs.value;
  updateComparison(swap?lastRunID:compare.value);
  show();
};
compare.onchange=()=>plot();
skipInitial.onchange=()=>plot();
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
function formatMetric(value){
  if(value!==0 && (Math.abs(value)<0.001||Math.abs(value)>1e5))return value.toExponential(4).replace(".",",");
  return value.toLocaleString("ru-RU",{maximumSignificantDigits:6});
}
function metricValue(label,value,unit){
  const cell=document.createElement("div"),title=document.createElement("small"),number=document.createElement("strong"),suffix=document.createElement("span");
  title.textContent=label;
  number.textContent=value;
  suffix.textContent=" "+unit;
  cell.append(title,number,suffix);
  summary.append(cell);
}
async function metricPlot(kind,metric,signal,host,note){
  const selected=[current(),jobs.find(j=>j.ID===compare.value)].filter(Boolean);
  const omit=kind==="consumption"&&skipInitial.checked;
  const series=await Promise.all(selected.map(async(job,i)=>{
    const x=[],y=[];
    let index,method;
    const res=await request("/api/runs/"+encodeURIComponent(job.ID)+"/performance.csv",{signal});
    await rows(res,row=>{
      if(index===undefined){
        index=row.indexOf(metric.column);
        if(index<1)throw Error("Неизвестный формат performance.csv");
        return;
      }
      const t=numeric(row[0]),v=numeric(row[index]);
      if(t===null||v===null)throw Error("Повреждённая таблица показателей");
      x.push(t);y.push(v);method=row[4];
    });
    if(!x.length)throw Error("Пустая таблица показателей");
    const label=(i?"Б":"А")+" · "+job.Params.ModelVersion;
    return {x,y,label,method};
  }));
  if(signal.aborted)return;
  summary.replaceChildren();
  note.textContent=metric.note;
  const traces=series.map(({x,y,label,method},i)=>{
    const approx=kind==="consumed"&&method!=="cvode";
    metricValue(label+" · "+formatMetric(x.at(-1))+" с",(approx?"≈ ":"")+formatMetric(y.at(-1)),metric.unit);
    if(approx)note.textContent+=" "+label+" — оценка по сохранённым точкам "+(method==="rate_trapezoid"?"скорости реакции":"материального баланса")+". Точность зависит от шага записи.";
    const skip=omit&&x.length>1?1:0;
    return {name:label,x:x.slice(skip),y:y.slice(skip),type:"scatter",mode:x.length-skip<3?"lines+markers":"lines",
      line:{color:i?"#b65a19":"#086963",width:2.6,dash:i?"dash":"solid"}};
  });
  const [a,b]=series;
  if(b){
    if(a.x.at(-1)===b.x.at(-1)&&(kind!=="consumed"||a.x[0]===b.x[0])){
      const delta=b.y.at(-1)-a.y.at(-1);
      const pct=a.y.at(-1)>0?" ("+formatMetric(delta/a.y.at(-1)*100)+" %)":"";
      const estimated=kind==="consumed"&&series.some(s=>s.method!=="cvode");
    metricValue("Разница Б − А"+pct,(estimated?"≈ ":"")+(delta>0?"+":"")+formatMetric(delta),metric.unit);
    }else note.textContent+=" Периоды различаются. Для каждого расчёта указан свой конечный момент.";
  }
  summary.hidden=false;
  await Plotly.react(host,traces,{width:host.clientWidth,margin:{t:16,r:20,b:52,l:80},
    showlegend:!!b,legend:{orientation:"h",y:1.13},hovermode:"x unified",
    font:{family:"Segoe UI, sans-serif",color:"#365269"},
    xaxis:{title:{text:"Время, с"},gridcolor:"#edf1f5",automargin:true},
    yaxis:{title:{text:metric.unit},gridcolor:"#e5edf2",automargin:true,exponentformat:"e",showexponent:"all"}
  },{responsive:true,displaylogo:false,scrollZoom:true});
}

async function plot(){
  controller?.abort();controller=new AbortController();
  const signal=controller.signal;
  const kind=view.value, radial=kind==="profile", profile=radial||kind==="center";
  const metric=metrics.get(kind);
  byID("metric-controls").hidden=!metric;
  byID("skip-start").hidden=kind!=="consumption";
  summary.hidden=true;
  const table=metric?"performance":profile?"profiles":kind==="eta"?"reaction_rates":kind;
  const isFilm=current()?.Params.ModelVersion==="V2.1";
  const test=kind==="thiele_diagnostic", bi=kind==="external_transfer", diffusivity=bi||kind==="effective_diffusivities";
  const note=byID("plot-note");
  note.textContent=({
    center:isFilm?"Поток — состав вдали от гранулы. Поверхность — граница пор. Центр — первая ячейка.":"Показаны первая и последняя ячейки внутри гранулы.",
    film_drop:"Концентрация в потоке минус концентрация на поверхности. Положительный перепад соответствует поступлению в гранулу.",
    surface_fluxes:"Положительный поток направлен из гранулы, отрицательный — внутрь.",
    external_transfer:"Чем выше Biₘ, тем меньше внешнее сопротивление относительно внутреннего.",
    overall_effectiveness:"Средняя скорость стадии, делённая на скорость при составе в основном потоке.",
    eta:"Средняя скорость стадии, делённая на скорость при составе на поверхности."
  })[kind]||"";
  species.hidden=!!metric||test||diffusivity||kind==="conversion";
  moment.hidden=!radial;
  const host=byID("chart");
  files.value=table+".csv";updateLink();
  const traces=[];
  function line(name,color,dash){
    const data={name,x:[],y:[],type:"scatter",mode:"lines",line:{width:2.6,color,dash}};
    traces.push(data);return (x,y)=>{data.x.push(x);data.y.push(y)};
  }
  const first=metric?null:line(view.selectedOptions[0].text,"#087f78");
  let second,bulkLine;
  if(kind==="center"||test){
    traces[0].name=test?"Аналитика":"Центр";
    second=line(test?"МКO, 200 ячеек":isFilm?"Поверхность":"Внешняя ячейка","#de772b","dash");
    if(!test&&isFilm)bulkLine=line("Поток","#6552ac","dot");
  }
  if(diffusivity)traces[0].type="bar";
  let index,previous=null,cellValue,times=[],chosen=moment.value;
  try{
    if(metric)return await metricPlot(kind,metric,signal,host,note);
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
          else {if(!isFilm&&previous!==null)second(previous,cellValue);first(t,y)}
          previous=t;
        }
        if(radial&&String(t)===(chosen||times[0]))first(Number(row[2])*1000,y);
        cellValue=y;
      }else if(diffusivity)first(row[0],bi?numeric(row[2]):y);
      else if(test){first(t,y);second(t,numeric(row[2]))}
      else first(t,kind==="conversion"&&y!==null?y*100:y);
    });
    if(signal.aborted)return;
    if(kind==="center"&&!isFilm&&previous!==null)second(previous,cellValue);
    if(isFilm&&profile){
      const name=species.value;
      let surfaceIndex,bulk;
      if(!radial){
        await rows(await request(url("external_transfer.csv"),{signal}),row=>{
          if(row[0]===name)bulk=numeric(row[3]);
        });
      }
      await rows(await request(url("surface_concentrations.csv"),{signal}),row=>{
        if(surfaceIndex===undefined){surfaceIndex=row.indexOf(name);return}
        const t=Number(row[0]),cs=numeric(row[surfaceIndex]);
        if(radial){
          if(String(t)===chosen)first(current().Params.RadiusMM,cs);
        }else{second(t,cs);bulkLine(t,bulk)}
      });
      if(signal.aborted)return;
    }
    if((kind==="overall_effectiveness"||kind==="eta") && traces[0].y.every(v=>v===null)){
      note.textContent+=" Эффективность не определена для этой стадии из-за нулевой или пренебрежимо малой опорной скорости.";
    }
    if(radial){
      options(moment,times);
      if(!chosen||!times.includes(chosen))moment.value=times.at(-1);
      for(const o of moment.options)o.textContent=Number(Number(o.value).toPrecision(8))+" с";
      if(moment.value!==chosen && times.length)return plot();
    }
    const units={film_drop:"Перепад, моль/м³",external_transfer:"Biₘ",overall_effectiveness:"η общ.",conversion:"Истощение, %",eta:"η",surface_fluxes:"моль/(м²·с)",effective_diffusivities:"м²/с",thiele_diagnostic:"η",center:"моль/м³",profile:"моль/м³",averages:"моль/м³"};
    const xTitle=radial?"Радиус, мм":test?"Модуль Тиле φ":diffusivity?"Компонент":"Время, с";
    const layout={width:host.clientWidth,margin:{t:16,r:16,b:68,l:72},showlegend:traces.length>1,legend:{orientation:"h",y:1.13},
      font:{family:"Segoe UI, sans-serif",color:"#365269"},hovermode:"x unified",
      xaxis:{title:{text:xTitle},type:test?"log":diffusivity?"category":"linear",gridcolor:"#edf1f5",automargin:true},
      yaxis:{title:{text:units[kind]||"моль/(м³·с)"},gridcolor:"#e5edf2",automargin:true}};
    await Plotly.react(host,traces,layout,{responsive:true,displaylogo:false,scrollZoom:true});
  }catch(err){
    if(signal.aborted)return;
    if(window.Plotly)Plotly.purge(host);
    note.textContent="Не удалось построить график. "+err.message;
  }
}
reload();
