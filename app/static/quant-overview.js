const $=id=>document.getElementById(id);
let summary=null,generation=0;
function el(tag,text=""){const node=document.createElement(tag);node.textContent=text;return node;}
function num(value){return value==null?"Unavailable":Number(value).toLocaleString(undefined,{maximumFractionDigits:3});}
function time(value){return value==null?"Unavailable":new Date(value).toLocaleString(undefined,{timeZone:$("q-timezone").value,timeZoneName:"short"});}
function metrics(container,rows){const list=el("dl");list.className="trade-metrics";for(const [label,value] of rows){const item=el("div");item.className="trade-metric";item.append(el("dt",label),el("dd",String(value)));list.append(item);}container.replaceChildren(list);}
function table(container,headers,rows){const element=el("table"),head=element.createTHead().insertRow();for(const title of headers){const cell=el("th",title);cell.scope="col";head.append(cell);}const body=element.createTBody();for(const values of rows){const row=body.insertRow();for(const value of values)row.insertCell().textContent=String(value);}container.replaceChildren(element);}
function render(){
 if(!summary)return;
 const s=summary;
 $("overview-status").textContent=`${s.status.toUpperCase()} · ${s.scoped_symbols} selected instruments; ${s.valid_data_symbols} with valid ${s.timeframe} history; ${s.missing_data_symbols} unavailable. This is a scoped sample, not the global market.`;
 $("overview-source").textContent=`${s.product} · ${s.source} · Frozen cutoff ${time(s.as_of)} · Collection finished ${time(s.finished_at)} · Run ${s.scan_id}`;
 metrics($("overview-metrics"),[["Trailing sample direction",s.direction||"Unavailable"],["Equal-weight 24h return (%)",num(s.equal_weight_return_24h)],["Advances",s.advances],["Declines",s.declines],["Unchanged",s.unchanged],["Advance / decline ratio",num(s.advance_decline_ratio)],["Rolling quote volume (selected product)",num(s.rolling_quote_volume)],["Mean bar relative volume",num(s.volume_distribution.mean)],["Median relative volume",num(s.volume_distribution.median)],["Mean annualized realized volatility (%)",num(s.volatility_distribution.mean)]]);
 const breadth=Object.entries(s.breadth).flatMap(([period,row])=>[[`Above EMA ${period} (%)`,num(row.percent)],[`EMA ${period} observations`,`${row.above} above / ${row.valid} valid; ${row.missing} unavailable`]]);
 breadth.push(["New 20-bar closing highs",`${num(s.new_highs_20.count)} / ${s.new_highs_20.valid} valid; ${s.new_highs_20.missing} unavailable`],["New 20-bar closing lows",`${num(s.new_lows_20.count)} / ${s.new_lows_20.valid} valid; ${s.new_lows_20.missing} unavailable`]);
 metrics($("overview-breadth"),breadth);
 table($("overview-ranks"),["Strongest asset","24h return (%)","Weakest asset","24h return (%)"],Array.from({length:Math.max(s.strongest.length,s.weakest.length)},(_,i)=>[s.strongest[i]?.symbol||"Unavailable",num(s.strongest[i]?.return_24h),s.weakest[i]?.symbol||"Unavailable",num(s.weakest[i]?.return_24h)]));
 heat(s.heatmap||[]);
 const mr=s.market_regime;if(mr)table($("overview-regime"),["Dimension","Market label","Agreement","Counts","Valid / unavailable"],Object.entries(mr).map(([k,v])=>[k,v.dominant||"Unavailable",v.dominant_share==null?"Unavailable":num(100*v.dominant_share)+"%",Object.entries(v.counts).map(([a,b])=>`${a}: ${b}`).join(", ")||"None",`${v.valid} / ${v.missing}`]));
 table($("overview-benchmarks"),["Symbol","Direction","Trend","Volatility","24h return (%)","RSI","ADX","Volatility percentile"],(s.benchmark_conditions||[]).map(b=>[b.symbol,b.regime?.direction||"Unavailable",b.regime?.trend||"Unavailable",b.regime?.volatility||"Unavailable",num(b.metrics.return_24h),num(b.metrics.rsi),num(b.metrics.adx),num(b.metrics.volatility_percentile)]));
 if(!(s.benchmark_conditions||[]).length)$("overview-benchmarks").replaceChildren(el("p","BTCUSDT and ETHUSDT are not in this scan's valid data; include them to see benchmark conditions."));
 table($("overview-symbol-regimes"),["Symbol","Direction","Trend","Volatility"],(s.symbol_regimes||[]).map(r=>[r.symbol,r.direction||"Unavailable",r.trend||"Unavailable",r.volatility||"Unavailable"]));
 const m=s.momentum;if(m)metrics($("overview-momentum"),[...["1h","4h","24h","7d"].map(h=>[`Positive ${h} return`,m["positive_"+h].percent==null?"Unavailable":`${num(m["positive_"+h].percent)}% (${m["positive_"+h].count}/${m["positive_"+h].valid}; ${m["positive_"+h].missing} unavailable)`]),
  ["Median RSI",num(m.median_rsi)],["Median ROC 10 (%)",num(m.median_roc_10_pct)],["Median momentum score (within scan)",num(m.median_momentum_score)],["Median volatility percentile",num(m.median_volatility_percentile)],
  ["Median realized volatility 20 (%)",num(s.volatility_distribution?.median)],["Median relative volume",num(s.volume_distribution?.median)]]);
 const der=s.derivatives||[];
 tiles("overview-funding-heat",der.map(d=>({symbol:d.symbol,value:d.funding_rate==null?null:d.funding_rate*100})),"funding rate","%",4);
 tiles("overview-oi-heat",der.map(d=>({symbol:d.symbol,value:d.open_interest_change_24h_pct})),"24h open interest change","%",2);
 $("overview-funding-note").textContent=der.length?"Last funding rate per symbol (% per settlement). Blue = longs pay shorts, orange = shorts pay longs; venue-specific.":"Funding and open interest exist only for perpetual scans; run a perpetual scan to see them. Products are never combined.";
 $("overview-oi-note").textContent=der.length?"24h open interest value change (%). Blue = rising, orange = falling. Rising OI is not a direction signal on its own.":"";
 const matrix=el("table");const head=matrix.createTHead().insertRow();head.append(el("th","Hourly log returns"));
 for(const symbol of s.correlations.symbols){const th=el("th",symbol);th.scope="col";head.append(th);}
 const body=matrix.createTBody();
 s.correlations.matrix.forEach((values,i)=>{const row=body.insertRow(),th=el("th",s.correlations.symbols[i]);th.scope="row";row.append(th);for(const cell of values){const td=row.insertCell();td.textContent=num(cell.value);td.title=`${cell.observations} aligned hourly returns. ${cell.reason||"Pearson sample correlation"}`;if(cell.value!=null)td.style.backgroundColor=cell.value>=0?`rgba(77,132,224,${.08+Math.abs(cell.value)*.3})`:`rgba(207,155,75,${.08+Math.abs(cell.value)*.3})`;}});
 $("overview-correlation").replaceChildren(matrix);$("overview-correlation-method").textContent=s.correlations.method;
 if(s.derivatives.length)table($("overview-derivatives"),["Symbol","Last funding rate (fraction)","Open interest (exchange units)","Funding observed","OI observed"],s.derivatives.map(row=>[row.symbol,row.funding_rate==null?"Unavailable":Number(row.funding_rate).toPrecision(4),num(row.open_interest),time(row.timestamps.funding_exchange_time),time(row.timestamps.open_interest_exchange_time)]));
 else $("overview-derivatives").replaceChildren(el("p","This spot scan has no perpetual funding or open-interest observations. Products are never combined silently."));
 $("overview-methods").replaceChildren(...s.methods.map(method=>el("p",method)));
 const c=s.category_performance;$("overview-categories-table").replaceChildren();
 if(!c||c.status!=="ok"){$("overview-category-status").textContent="Category performance unavailable: "+(c?.reason||"not computed");}
 else{$("overview-category-status").textContent=`Source: ${c.source}. ${c.method}${c.unassigned.length?` Unassigned symbols: ${c.unassigned.join(", ")}.`:""}`;
  table($("overview-categories-table"),["Category","Members","Valid","Missing","Equal-weight 24h return (%)","Advances","Declines","Best","Worst"],
   c.categories.map(r=>[r.category,r.members,r.valid,r.missing,num(r.equal_weight_return_24h),r.advances,r.declines,r.best?`${r.best[0]} ${num(r.best[1])}`:"Unavailable",r.worst?`${r.worst[0]} ${num(r.worst[1])}`:"Unavailable"]));}
}
function tiles(id,items,what,unit,digits){const box=$(id);box.replaceChildren();if(!items.length)return;
 const valid=items.filter(i=>i.value!=null),scale=Math.max(...valid.map(i=>Math.abs(i.value)),1e-12);
 for(const item of [...valid].sort((a,b)=>b.value-a.value).concat(items.filter(i=>i.value==null))){const tile=el("div");tile.className="q-heat-tile";tile.setAttribute("role","listitem");
  tile.append(el("strong",item.symbol),el("span",item.value==null?"n/a":(item.value>0?"+":"")+Number(item.value).toFixed(digits)+unit));
  if(item.value==null){tile.classList.add("q-heat-missing");tile.title=`${item.symbol}: ${what} unavailable`;}
  else{const a=(0.12+0.6*Math.abs(item.value)/scale).toFixed(3);tile.style.background=item.value>=0?`rgba(64,128,255,${a})`:`rgba(230,140,40,${a})`;tile.title=`${item.symbol}: ${what} ${item.value}${unit}`;}
  box.append(tile);}}
function heat(items){const box=$("overview-heatmap");box.replaceChildren();if(!items.length){box.append(el("p","Heatmap unavailable: no symbols in this scan."));return;}
 const valid=items.filter(i=>i.return_24h!=null),scale=Math.max(...valid.map(i=>Math.abs(i.return_24h)),1e-9);
 const sorted=[...valid].sort((a,b)=>b.return_24h-a.return_24h).concat(items.filter(i=>i.return_24h==null));
 for(const item of sorted){const tile=el("div");tile.className="q-heat-tile";tile.setAttribute("role","listitem");
  const value=item.return_24h;tile.append(el("strong",item.symbol),el("span",value==null?"n/a":(value>0?"+":"")+num(value)+"%"));
  if(value==null){tile.classList.add("q-heat-missing");tile.title=`${item.symbol}: 24h return unavailable (missing or rejected history)`;}
  else{const a=(0.12+0.6*Math.abs(value)/scale).toFixed(3);tile.style.background=value>=0?`rgba(64,128,255,${a})`:`rgba(230,140,40,${a})`;tile.title=`${item.symbol}: 24h return ${num(value)}% (shade relative to largest absolute move ${num(scale)}%)`;}
  box.append(tile);}
 $("overview-heatmap-note").textContent=`${valid.length} of ${items.length} symbols with a valid 24h return. Blue = up, orange = down; shade scales with |return| relative to the largest move (${num(scale)}%). Colour is descriptive, not a signal.`;}
let lastScan=null;
async function load(id,timeframe){
 const version=++generation;lastScan=[id,timeframe];
 if(!id){$("overview-status").textContent="No completed scan is stored in this browser. Choose a universe in Scanner and run it first.";return;}
 $("overview-status").textContent="Calculating the scoped summary from captured scan evidence…";
 try{
  const response=await fetch(`/api/quant/overview/${encodeURIComponent(id)}?timeframe=${encodeURIComponent(timeframe||"1h")}${categoryQuery()}`,{cache:"no-store",signal:AbortSignal.timeout(20000)});const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==="string"?data.detail:JSON.stringify(data.detail));
  if(version!==generation)return;summary=data;render();
 }catch(error){if(version===generation)$("overview-status").textContent="Overview unavailable: "+error.message;}
}
document.addEventListener("quant-scan-complete",event=>load(event.detail.id,event.detail.timeframe));
$("overview-load").addEventListener("click",()=>{let id;try{id=localStorage.getItem("strategy-lab-last-scan");}catch{}load(id,$("scan-frame").value);});
$("q-timezone").addEventListener("change",render);
function categoryQuery(){const text=$("overview-categories").value.trim();if(!text)return "";return `&categories=${encodeURIComponent(text)}&category_source=${encodeURIComponent($("overview-category-source").value.trim())}`;}
$("overview-categories-apply").addEventListener("click",()=>{if(lastScan)load(...lastScan);else $("overview-category-status").textContent="Load an overview first.";});
