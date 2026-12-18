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
 const matrix=el("table");const head=matrix.createTHead().insertRow();head.append(el("th","Hourly log returns"));
 for(const symbol of s.correlations.symbols){const th=el("th",symbol);th.scope="col";head.append(th);}
 const body=matrix.createTBody();
 s.correlations.matrix.forEach((values,i)=>{const row=body.insertRow(),th=el("th",s.correlations.symbols[i]);th.scope="row";row.append(th);for(const cell of values){const td=row.insertCell();td.textContent=num(cell.value);td.title=`${cell.observations} aligned hourly returns. ${cell.reason||"Pearson sample correlation"}`;if(cell.value!=null)td.style.backgroundColor=cell.value>=0?`rgba(77,132,224,${.08+Math.abs(cell.value)*.3})`:`rgba(207,155,75,${.08+Math.abs(cell.value)*.3})`;}});
 $("overview-correlation").replaceChildren(matrix);$("overview-correlation-method").textContent=s.correlations.method;
 if(s.derivatives.length)table($("overview-derivatives"),["Symbol","Last funding rate (fraction)","Open interest (exchange units)","Funding observed","OI observed"],s.derivatives.map(row=>[row.symbol,num(row.funding_rate),num(row.open_interest),time(row.timestamps.funding_exchange_time),time(row.timestamps.open_interest_exchange_time)]));
 else $("overview-derivatives").replaceChildren(el("p","This spot scan has no perpetual funding or open-interest observations. Products are never combined silently."));
 $("overview-methods").replaceChildren(...s.methods.map(method=>el("p",method)));
}
async function load(id,timeframe){
 const version=++generation;
 if(!id){$("overview-status").textContent="No completed scan is stored in this browser. Choose a universe in Scanner and run it first.";return;}
 $("overview-status").textContent="Calculating the scoped summary from captured scan evidence…";
 try{
  const response=await fetch(`/api/quant/overview/${encodeURIComponent(id)}?timeframe=${encodeURIComponent(timeframe||"1h")}`,{cache:"no-store",signal:AbortSignal.timeout(20000)});const data=await response.json();if(!response.ok)throw new Error(typeof data.detail==="string"?data.detail:JSON.stringify(data.detail));
  if(version!==generation)return;summary=data;render();
 }catch(error){if(version===generation)$("overview-status").textContent="Overview unavailable: "+error.message;}
}
document.addEventListener("quant-scan-complete",event=>load(event.detail.id,event.detail.timeframe));
$("overview-load").addEventListener("click",()=>{let id;try{id=localStorage.getItem("strategy-lab-last-scan");}catch{}load(id,$("scan-frame").value);});
$("q-timezone").addEventListener("change",render);
