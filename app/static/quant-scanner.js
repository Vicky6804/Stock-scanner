const $ = id => document.getElementById(id);
let schema, result, polling, refreshTimer, running = false;
let sort = { field: "return_24h", descending: true };
let saved = [];
const previousMatches = new Map();
const seenRuns = new Set();
function el(tag, text = "", className = "") { const node = document.createElement(tag);node.textContent = text;if(className)node.className=className;return node; }
function label(field) { return field.replaceAll("_", " "); }
function display(value) { return value === null || value === undefined ? "Unavailable" : typeof value === "number" ? value.toLocaleString(undefined,{maximumFractionDigits:5}) : String(value); }
function time(value) { return new Date(value).toLocaleString(undefined,{timeZone:$("q-timezone").value,timeZoneName:"short"}); }
async function api(path, body) {
  const response=await fetch("/api/quant/scanner/"+path,{method:body?"POST":"GET",headers:body?{"Content-Type":"application/json"}:{},body:body?JSON.stringify(body):undefined,cache:"no-store",signal:AbortSignal.timeout(30000)});
  const value=await response.json();if(!response.ok)throw new Error(typeof value.detail==="string"?value.detail:JSON.stringify(value.detail));return value;
}
function select(values, selected, accessible) {
  const control=el("select");control.setAttribute("aria-label",accessible);
  for(const value of values){const option=el("option",label(value));option.value=value;control.append(option);}control.value=selected;return control;
}
function defaultCondition(){return {kind:"condition",timeframe:"1h",field:"volume_ratio",operator:"gt",value:2};}
function condition(rule) {
  const row=el("div","","scan-condition");
  const field=select(schema.metrics,rule.field,"Research metric");
  const frame=select(schema.timeframes,rule.timeframe,"Condition timeframe");
  const operator=select(["gt","gte","lt","lte","eq","between","exists"],rule.operator,"Comparison operator");
  const value=el("input");value.value=Array.isArray(rule.value)?rule.value.join(", "):rule.value??"";value.placeholder="Number or lower, upper";value.setAttribute("aria-label","Comparison value or inclusive between bounds");
  const remove=el("button","×");remove.type="button";remove.setAttribute("aria-label","Remove condition");remove.addEventListener("click",()=>{row.remove();explain();});
  function available(){value.disabled=operator.value==="exists";}operator.addEventListener("change",available);available();
  row.append(field,frame,operator,value,remove);
  row.readRule=()=>{
    const number=operator.value==="between"?value.value.split(",").map(v=>Number(v.trim())):Number(value.value);
    if(operator.value!=="exists" && (!value.value.trim() || (Array.isArray(number)?number.some(v=>!Number.isFinite(v)):!Number.isFinite(number))))throw new Error("Each comparison needs valid numeric values.");
    return {kind:"condition",timeframe:frame.value,field:field.value,operator:operator.value,...(operator.value==="exists"?{}:{value:number})};
  };
  return row;
}
function group(rule, root=false, depth=1) {
  const box=el("fieldset","","scan-group");box.append(el("legend",root?"Research expression":"Nested group"));
  const bar=el("div","","scan-group-bar");
  const operator=select(["all","any","not"],rule.kind,"Group logic");
  const children=el("div");
  const add=el("button","+ Condition");add.type="button";add.addEventListener("click",()=>{children.append(condition(defaultCondition()));explain();});
  const nested=el("button","+ Group");nested.type="button";nested.disabled=depth>=7;nested.addEventListener("click",()=>{children.append(group({kind:"any",children:[defaultCondition()]},false,depth+1));explain();});
  bar.append(operator,add,nested);
  if(!root){const remove=el("button","Remove group");remove.type="button";remove.addEventListener("click",()=>{box.remove();explain();});bar.append(remove);}
  box.append(bar,children);
  for(const child of rule.children)children.append(child.kind==="condition"?condition(child):group(child,false,depth+1));
  box.readRule=()=>({kind:operator.value,children:[...children.children].map(child=>child.readRule())});
  return box;
}
function explain() {
  try {
    const rule=$("scan-rules").firstElementChild.readRule();
    const sentence=node=>node.kind==="condition"?`${node.timeframe} ${label(node.field)} ${node.operator} ${node.value??""}`:`${node.kind.toUpperCase()} (${node.children.map(sentence).join("; ")})`;
    $("scan-explanation").textContent=sentence(rule);
  }catch(error){$("scan-explanation").textContent=error.message;}
}
function columns(){return [...$("scan-columns").querySelectorAll("input:checked")].map(input=>input.value);}
function request() {
  if(!schema)throw new Error("Scanner schema is not available.");
  const symbols=$("scan-symbols").value.split(",").map(v=>v.trim().toUpperCase()).filter(Boolean);
  return {product:$("q-product").value,symbols:symbols.length?symbols:null,universe_size:Number($("scan-universe").value),
    timeframes:$("scan-timeframes").value.split(",").map(v=>v.trim()).filter(Boolean),
    filters:$("scan-rules").firstElementChild.readRule(),columns:columns(),min_price:$("scan-min-price").value,
    min_quote_volume:$("scan-min-volume").value,max_spread_bps:$("scan-max-spread").value,
    min_depth_quote:$("scan-min-depth").value,order_notional:$("scan-notional").value,
    max_execution_cost_bps:$("scan-max-cost").value,max_quote_age_seconds:Number($("scan-max-age").value),benchmark:($("scan-benchmark").value.trim().toUpperCase()||"BTCUSDT")};
}
function populate(config) {
  $("q-product").value=config.product;$("q-product").dispatchEvent(new Event("change"));
  $("scan-symbols").value=config.symbols?.join(",")||"";$("scan-universe").value=config.universe_size;
  $("scan-timeframes").value=config.timeframes.join(",");
  for(const [id,key] of [["min-price","min_price"],["min-volume","min_quote_volume"],["max-spread","max_spread_bps"],
    ["min-depth","min_depth_quote"],["notional","order_notional"],["max-cost","max_execution_cost_bps"],["max-age","max_quote_age_seconds"]])$("scan-"+id).value=config[key];
  $("scan-benchmark").value=config.benchmark||"BTCUSDT";
  $("scan-rules").replaceChildren(group(config.filters,true));
  for(const input of $("scan-columns").querySelectorAll("input"))input.checked=config.columns.includes(input.value);
  explain();
}
function render() {
  if(!result)return;
  const frame=$("scan-frame").value;
  $("scan-provenance").textContent=`${result.product} · ${result.source} · Frozen cutoff ${time(result.as_of)} · Finished ${time(result.finished_at)} · ${result.rows.length} matches / ${result.universe.requested_symbols.length} requested · ${result.excluded.length} excluded. ${result.universe.method}. Current universe, not a survivorship-free historical universe.`;
  const fields=columns();
  const table=el("table");const head=table.createTHead().insertRow();
  for(const field of ["symbol",...fields,"quote_time"]){const th=el("th");th.scope="col";const button=el("button",label(field)+(sort.field===field?(sort.descending?" ↓":" ↑"):""));button.type="button";button.addEventListener("click",()=>{sort={field,descending:sort.field===field?!sort.descending:true};render();});th.append(button);if(sort.field===field)th.setAttribute("aria-sort",sort.descending?"descending":"ascending");head.append(th);}
  const rows=[...result.rows].sort((a,b)=>{
    const av=sort.field==="symbol"?a.symbol:sort.field==="quote_time"?a.quote_time:a.metrics[frame]?.[sort.field];
    const bv=sort.field==="symbol"?b.symbol:sort.field==="quote_time"?b.quote_time:b.metrics[frame]?.[sort.field];
    if(av==null)return bv==null?0:1;if(bv==null)return -1;
    return (typeof av==="string"?av.localeCompare(bv):av-bv)*(sort.descending?-1:1);
  });
  const body=table.createTBody();
  for(const item of rows){const row=body.insertRow();const cell=row.insertCell();const button=el("button",item.symbol,"symbol-button");button.type="button";button.addEventListener("click",()=>document.dispatchEvent(new CustomEvent("quant-open-dataset",{detail:{product:result.product,symbol:item.symbol,interval:frame}})));cell.append(button);for(const field of fields)row.insertCell().textContent=display(item.metrics[frame]?.[field]);row.insertCell().textContent=time(item.quote_time);}
  $("scan-results").replaceChildren(rows.length?table:el("p","No instruments passed both the mandatory gates and the research expression.","empty"));
  $("scan-excluded").replaceChildren();
  for(const item of result.excluded){const details=el("details");details.append(el("summary",item.symbol+" · "+item.reasons.join("; ")));details.append(el("pre",JSON.stringify({mandatory:item.mandatory_failures,evidence:item.filter_evidence,datasets:item.datasets},null,2)));$("scan-excluded").append(details);}
  $("scan-excluded").append(el("p",Object.entries(result.methods).map(([key,value])=>key+": "+value).join("\n")));
}
function alertMatches(id) {
  if(seenRuns.has(id))return;seenRuns.add(id);
  const previous=previousMatches.get(result.config_hash)||new Set();
  const current=new Set(result.rows.map(row=>row.symbol));
  const added=[...current].filter(symbol=>!previous.has(symbol));
  previousMatches.set(result.config_hash,current);
  if(added.length)$("scan-alerts").prepend(el("p",`${time(result.finished_at)} · ${result.product} · New research matches: ${added.join(", ")} · Run ${id.slice(0,10)}`));
  while($("scan-alerts").children.length>50)$("scan-alerts").lastElementChild.remove();
}
async function poll(id, restore=false) {
  try {
    const data=await api("runs/"+id);
    $("scan-status").textContent=`Run ${id.slice(0,10)} · ${data.status} · Requested ${time(data.created)}`;
    if(data.status==="complete"){
      if(restore)populate(data.config);
      result=data.result;$("scan-frame").replaceChildren(...result.config.timeframes.map(frame=>{const option=el("option",frame);option.value=frame;return option;}));
      render();alertMatches(id);document.dispatchEvent(new CustomEvent("quant-scan-complete",{detail:{id,timeframe:result.config.timeframes[0]}}));running=false;$("scan-run").disabled=false;return;
    }
    if(["failed","interrupted"].includes(data.status))throw new Error(data.error||data.status);
    polling=setTimeout(()=>poll(id,restore),1000);
  }catch(error){$("scan-status").textContent="Scan unavailable: "+error.message;running=false;$("scan-run").disabled=false;}
}
async function start() {
  if(running)return;
  try {
    const config=request();running=true;$("scan-run").disabled=true;
    $("scan-status").textContent="Submitting a bounded research scan. Historical collection may take time; no scores can override missing or invalid data.";
    const data=await api("runs",config);try{localStorage.setItem("strategy-lab-last-scan",data.id);}catch{}poll(data.id);
  }catch(error){$("scan-status").textContent=error.message;running=false;$("scan-run").disabled=false;}
}
async function loadSaved() {
  const data=await api("configs");saved=data.configurations;
  $("scan-saved").replaceChildren(el("option","Load a saved configuration"));$("scan-saved").firstElementChild.value="";
  for(const entry of saved){const option=el("option",entry.name);option.value=entry.id;$("scan-saved").append(option);}
}
$("scan-form").addEventListener("submit",event=>{event.preventDefault();start();});
$("scan-rules").addEventListener("input",explain);$("scan-rules").addEventListener("change",explain);
$("scan-columns").addEventListener("change",render);$("scan-frame").addEventListener("change",render);$("q-timezone").addEventListener("change",render);
$("scan-save").addEventListener("click",async()=>{try{const data=await api("configs",{name:$("scan-config-name").value.trim(),config:request()});await loadSaved();$("scan-status").textContent="Saved configuration: "+data.name;}catch(error){$("scan-status").textContent=error.message;}});
$("scan-saved").addEventListener("change",()=>{const entry=saved.find(row=>row.id===$("scan-saved").value);if(entry){populate(entry.config);$("scan-config-name").value=entry.name;}});
$("scan-refresh").addEventListener("change",()=>{clearInterval(refreshTimer);const interval=Number($("scan-refresh").value);if(interval)refreshTimer=setInterval(()=>{if(!document.hidden&&!$("q-scanner-view").hidden&&!running)start();},interval);});
window.addEventListener("pagehide",()=>{clearTimeout(polling);clearInterval(refreshTimer);});
try {
  schema=await api("schema");
  for(const field of schema.metrics){const wrapper=el("label");const input=el("input");input.type="checkbox";input.value=field;input.checked=schema.defaults.columns.includes(field);wrapper.append(input,document.createTextNode(label(field)));$("scan-columns").append(wrapper);}
  $("scan-rules").replaceChildren(group(schema.defaults.filters,true));explain();
  $("scan-status").textContent="Ready. Default conditions are unvalidated research hypotheses. Current product is selected in the shared market control.";
  await loadSaved();
  try {const id=localStorage.getItem("strategy-lab-last-scan");if(id){running=true;$("scan-run").disabled=true;poll(id,true);}}catch{}
}catch(error){$("scan-status").textContent="Scanner contract unavailable: "+error.message;}
