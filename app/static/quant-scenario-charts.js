const NS='http://www.w3.org/2000/svg';
function element(tag,attributes={},text=''){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(attributes))e.setAttribute(k,String(v));e.textContent=text;return e;}
const label=value=>Math.abs(value)>1e6||value!==0&&Math.abs(value)<.0001?value.toExponential(2):value.toLocaleString(undefined,{maximumFractionDigits:2});
function frame(container,title){container.replaceChildren();const width=Math.max(280,container.clientWidth||900),svg=element('svg',{viewBox:`0 0 ${width} 300`,role:'img','aria-label':title});svg.append(element('title',{},title));container.append(svg);return {svg,width};}
function axes(svg,width,xLabel,yLabel,yTicks,xTicks,x,y){
  svg.append(element('path',{d:`M65 20V255H${width-20}`,fill:'none',stroke:'var(--muted, #8f9ba8)','stroke-width':1}));
  for(const value of yTicks){svg.append(element('line',{x1:65,x2:width-20,y1:y(value),y2:y(value),stroke:'var(--muted, #8f9ba8)',opacity:.15}));svg.append(element('text',{x:59,y:y(value)+4,'text-anchor':'end',fill:'var(--muted, #8f9ba8)','font-size':12},label(value)));}
  for(const value of xTicks)svg.append(element('text',{x:x(value),y:273,'text-anchor':'middle',fill:'var(--muted, #8f9ba8)','font-size':12},label(value)));
  svg.append(element('text',{x:width/2,y:294,'text-anchor':'middle',fill:'var(--muted, #8f9ba8)','font-size':12},xLabel),element('text',{x:65,y:12,fill:'var(--muted, #8f9ba8)','font-size':12},yLabel));
}
export function drawScenarioFan(container,method,horizon,mass){
  if(!method?.fan?.length){container.replaceChildren();return;}
  const points=method.fan,low=Math.min(...points.map(p=>p.lower)),high=Math.max(...points.map(p=>p.upper));
  const span=Math.max(high-low,Math.abs(high)*.01,1),minimum=Math.max(0,low-span*.05),maximum=high+span*.05;
  const {svg,width}=frame(container,`${Number(mass)*100}% conditional scenario equity range, baseline 100`);
  const x=bar=>65+(width-85)*bar/horizon,y=value=>255-235*(value-minimum)/(maximum-minimum);
  axes(svg,width,'Native bars in scenario horizon','Normalized equity index',[minimum,(minimum+maximum)/2,maximum],[0,horizon/2,horizon],x,y);
  const polygon=[...points.map(p=>`${x(p.bar)},${y(p.upper)}`),...points.slice().reverse().map(p=>`${x(p.bar)},${y(p.lower)}`)].join(' ');
  svg.append(element('polygon',{points:polygon,fill:'#66b5e8',opacity:.18}));
  svg.append(element('polyline',{points:points.map(p=>`${x(p.bar)},${y(p.median)}`).join(' '),fill:'none',stroke:'#66b5e8','stroke-width':2}));
  for(const point of points){const circle=element('circle',{cx:x(point.bar),cy:y(point.median),r:3,fill:'#66b5e8',tabindex:0});circle.append(element('title',{},`Bar ${point.bar}: lower ${label(point.lower)}, median ${label(point.median)}, upper ${label(point.upper)}. Conditional model scenarios.`));svg.append(circle);}
}
export function drawScenarioHistogram(container,method){
  const values=(method?.path_audit||[]).filter(p=>p.available).map(p=>p.total_return_pct);
  if(!values.length||method.status!=='available_conditional'){container.replaceChildren();return;}
  const observedLow=Math.min(...values),observedHigh=Math.max(...values),padding=observedHigh===observedLow?Math.max(1,Math.abs(observedLow)*.01):0;
  const low=observedLow-padding,high=observedHigh+padding,width=(high-low)/20,counts=Array(20).fill(0);
  for(const value of values)counts[Math.min(19,Math.max(0,Math.floor((value-low)/width)))]++;
  const {svg,width:chartWidth}=frame(container,'Conditional simulated net-return histogram');
  const maximum=Math.max(...counts),x=value=>65+(chartWidth-85)*(value-low)/(high-low),y=value=>255-235*value/maximum;
  axes(svg,chartWidth,'Conditional path net return (%)','Simulated paths',[0,maximum/2,maximum],[low,(low+high)/2,high],x,y);
  counts.forEach((count,index)=>{const lower=low+index*width,upper=lower+width,rect=element('rect',{x:x(lower)+1,y:y(count),width:Math.max(1,(chartWidth-85)/20-2),height:255-y(count),fill:'#66b5e8',opacity:.65,tabindex:0});rect.append(element('title',{},`${label(lower)}% to ${label(upper)}%: ${count} conditional paths`));svg.append(rect);});
}

export function drawEquityComparison(container,baseline,selected,labels){
  if(!baseline?.length||!selected?.length||baseline.length!==selected.length||baseline.some((p,i)=>p.time!==selected[i].time)){container.replaceChildren();return;}
  const normalized=points=>points.map(p=>100*Number(p.equity)/Number(points[0].equity)),a=normalized(baseline),b=normalized(selected);
  const low=Math.min(...a,...b),high=Math.max(...a,...b),span=Math.max(high-low,Math.abs(high)*.01,1),minimum=Math.max(0,low-span*.05),maximum=high+span*.05;
  const {svg,width}=frame(container,'Actual simulated equity: baseline versus selected frozen stress execution');
  const horizon=baseline.length-1,x=bar=>65+(width-85)*bar/horizon,y=value=>255-235*(value-minimum)/(maximum-minimum);
  axes(svg,width,'Native execution bars','Normalized marked equity',[minimum,(minimum+maximum)/2,maximum],[0,horizon/2,horizon],x,y);
  for(const[points,values,color,name]of [[baseline,a,'#66b5e8',labels[0]],[selected,b,'#dfb973',labels[1]]]){
    svg.append(element('polyline',{points:values.map((v,i)=>`${x(i)},${y(v)}`).join(' '),fill:'none',stroke:color,'stroke-width':2}));
    const stride=Math.max(1,Math.ceil(horizon/40));points.forEach((point,i)=>{if(i%stride&&i!==horizon)return;const circle=element('circle',{cx:x(i),cy:y(values[i]),r:2.5,fill:color,tabindex:0});circle.append(element('title',{},`${name}: ${new Date(point.time).toISOString()}, exact equity ${point.equity}, index ${label(values[i])}`));svg.append(circle);});
  }
}
