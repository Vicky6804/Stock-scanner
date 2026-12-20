const $=id=>document.getElementById(id), node=(tag,text='')=>{const e=document.createElement(tag);e.textContent=text;return e;};
let contract=null,draft=null,loaded=null,dirty=true,preview=null,generation=0,controller=null,saving=false;
const clone=value=>structuredClone(value), title=key=>key.replaceAll('_',' '), date=value=>value==null?'Unavailable':window.labTime(value);
const stages=['regime_filter','asset_selection','entry','confirmation','exit','invalidation_exit','short_entry','short_exit'];
const SHORT_STAGES=['short_entry','short_exit'];
const STAGE_TITLES={entry:'Entry (long side when direction is both)',exit:'Exit (long side when direction is both)',short_entry:'Short entry',short_exit:'Short exit'};
const operators=['gt','gte','lt','lte','eq','between','exists','crossabove','crossbelow','rising','falling','rollingmax','rollingmin','percentile_gte'];
const noValue=new Set(['exists','rising','falling','rollingmax','rollingmin']);
const predicate=()=>({kind:'condition',timeframe:draft?.timeframe || '1h',field:'close',operator:'gt',value:0,rhs_field:null,periods:5});
function select(values,current,change){const e=node('select');for(const value of values){const o=node('option',title(String(value)));o.value=value;e.append(o);}e.value=current;e.addEventListener('change',()=>change(e.value));return e;}
function label(text,input){const e=node('label',text);e.append(input);return e;}
function button(text,action){const e=node('button',text);e.type='button';e.addEventListener('click',action);return e;}
async function api(path,options={}){const response=await fetch('/api/quant'+path,{...options,headers:{'Content-Type':'application/json',...options.headers},signal:options.signal || AbortSignal.timeout(120000)});const data=await response.json();if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));return data;}
function controls(){ $('builder-save').disabled=saving || !draft;$('builder-preview').disabled=!loaded || dirty || saving;$('builder-export-preview').disabled=!preview; }
function clearPreview(){controller?.abort();generation++;preview=null;$('builder-preview-status').textContent='No current rule replay. Save the draft before previewing it.';for(const id of ['builder-preview-source','builder-preview-table','builder-entry-evidence','builder-exit-evidence'])$(id).replaceChildren();$('builder-decision').replaceChildren();controls();}
function changed(){if(draft&&(draft.direction==='both')!==('short_entry' in draft)){renderRules();$('builder-json').value=JSON.stringify(draft,null,2);}dirty=true;clearPreview();$('builder-identity').textContent=loaded?`Unsaved edits based on ${loaded.strategy_id} version ${loaded.version}. Saving appends a version; it cannot overwrite the original.`:'Unsaved draft. No version or order has been created.';}
function schema(spec){if(spec.$ref)return contract.schema.$defs[spec.$ref.split('/').at(-1)];return spec;}
function properties(container,object,spec,keys=Object.keys(object)){
  container.replaceChildren();
  for(const key of keys){const original=spec.properties[key] || {},effective=schema(original);let input;
    const value=object[key],choices=effective.enum || (effective.const!==undefined?[effective.const]:null);
    if(choices)input=select(choices,value,v=>{object[key]=v;changed();});
    else if(typeof value==='boolean'){input=node('input');input.type='checkbox';input.checked=value;input.addEventListener('change',()=>{object[key]=input.checked;changed();});}
    else{input=node(Array.isArray(value)||['hypothesis'].includes(key)?'textarea':'input');
      const array=Array.isArray(value),types=effective.anyOf || [effective],numeric=types.some(s=>s.type==='number'||s.type==='integer');
      if(input.tagName==='INPUT'){input.type=numeric?'number':'text';if(numeric)input.step=effective.type==='integer'?'1':'any';}
      input.value=array?value.join(key==='symbols'?',':'\n'):value ?? '';
      input.addEventListener('input',()=>{object[key]=array?input.value.split(key==='symbols'?',':'\n').map(s=>s.trim()).filter(Boolean):input.value===''&&types.some(s=>s.type==='null')?null:effective.type==='integer'||effective.type==='number'?Number(input.value):input.value;changed();});
    }
    input.dataset.property=key;input.setAttribute('aria-label',title(key));
    const wrapper=label(title(key)+(value===null?' (blank disables)':''),input);wrapper.title=effective.description || title(key);container.append(wrapper);
  }
}
function ruleEditor(host,rule,replace,depth=0){
  host.replaceChildren();host.className='builder-rule';
  const bar=node('div');bar.className='builder-rule-bar';
  const kind=select(['condition','all','any','not','ref'],rule.kind,value=>{replace(value==='condition'?predicate():value==='ref'?{kind:'ref',name:Object.keys(draft.blocks)[0] || 'new_block'}:{kind:value,children:[predicate()]});changed();});kind.setAttribute('aria-label','Rule type');bar.append(kind);host.append(bar);
  if(rule.kind==='condition'){
    const form=node('div');form.className='risk-form';host.append(form);
    const field=select(contract.fields,rule.field,v=>{rule.field=v;changed();});field.setAttribute('aria-label','Rule feature');form.append(label('Feature',field));
    const frame=select(contract.timeframes,rule.timeframe,v=>{rule.timeframe=v;changed();});frame.setAttribute('aria-label','Rule timeframe');form.append(label('Timeframe',frame));
    const op=select(operators,rule.operator,v=>{rule.operator=v;rule.rhs_field=null;rule.value=v==='between'?[0,1]:noValue.has(v)?null:0;replace(rule);changed();});op.setAttribute('aria-label','Rule operator');form.append(label('Operator',op));
    if(!noValue.has(rule.operator)){
      const supportsField=!['between','percentile_gte'].includes(rule.operator);
      if(supportsField){const rhs=select(['constant',...contract.fields],rule.rhs_field || 'constant',v=>{rule.rhs_field=v==='constant'?null:v;rule.value=v==='constant'?0:null;replace(rule);changed();});rhs.setAttribute('aria-label','Rule comparison source');form.append(label('Compare with',rhs));}
      if(!rule.rhs_field){const value=node('input');value.type=rule.operator==='between'?'text':'number';value.step='any';value.value=Array.isArray(rule.value)?rule.value.join(','):rule.value;value.setAttribute('aria-label','Rule threshold');value.addEventListener('input',()=>{rule.value=rule.operator==='between'?value.value.split(',').map(Number):Number(value.value);changed();});form.append(label(rule.operator==='between'?'Inclusive lower,upper':'Threshold',value));}
    }
    if(['rising','falling','rollingmax','rollingmin','percentile_gte'].includes(rule.operator)){const periods=node('input');periods.type='number';periods.min=1;periods.max=200;periods.value=rule.periods;periods.setAttribute('aria-label','Rule periods');periods.addEventListener('input',()=>{rule.periods=Number(periods.value);changed();});form.append(label('Periods',periods));}
  }else if(rule.kind==='ref'){
    const input=node('input');input.value=rule.name;input.setAttribute('aria-label','Reusable block reference');input.addEventListener('input',()=>{rule.name=input.value;changed();});host.append(label('Reusable block name',input));
  }else{
    rule.children.forEach((child,index)=>{const wrapper=node('div'),editor=node('div');wrapper.append(editor);host.append(wrapper);
      const update=value=>{rule.children[index]=value;ruleEditor(editor,value,update,depth+1);};ruleEditor(editor,child,update,depth+1);
      if(rule.children.length>1)wrapper.append(button('Remove child',()=>{rule.children.splice(index,1);replace(rule);changed();}));
    });
    if(rule.kind!=='not'&&rule.children.length<20&&depth<7)host.append(button('Add condition',()=>{rule.children.push(predicate());replace(rule);changed();}));
  }
}
// Direction 'both' needs a short entry; single-direction strategies must not carry short rules.
function syncDirection(){
  if(draft.direction==='both'){if(draft.short_entry==null)draft.short_entry=predicate();if(draft.short_exit===undefined)draft.short_exit=null;}
  else{delete draft.short_entry;delete draft.short_exit;}
}
function renderRules(){
  syncDirection();$('builder-rules').replaceChildren();
  for(const stage of stages){if(SHORT_STAGES.includes(stage)&&draft.direction!=='both')continue;
    const section=node('section');section.className='builder-stage';const heading=node('h3',draft.direction==='both'&&STAGE_TITLES[stage]?STAGE_TITLES[stage]:title(stage));section.append(heading);$('builder-rules').append(section);
    const holder=node('div');
    const update=value=>{draft[stage]=value;ruleEditor(holder,value,update);};
    if(stage!=='entry'&&stage!=='short_entry'){const enabled=node('input');enabled.type='checkbox';enabled.checked=draft[stage]!==null;enabled.dataset.stage=stage;enabled.addEventListener('change',()=>{draft[stage]=enabled.checked?predicate():null;renderRules();changed();});section.append(label('Enable '+title(stage),enabled));}
    if(draft[stage]!==null){section.append(holder);update(draft[stage]);}
  }
}
function renderBlocks(){
  $('builder-blocks').replaceChildren();
  for(const [name,rule] of Object.entries(draft.blocks)){const section=node('section');section.className='builder-stage';section.append(node('h3',name));const host=node('div');section.append(host);$('builder-blocks').append(section);
    const update=value=>{draft.blocks[name]=value;ruleEditor(host,value,update);};update(rule);
    section.append(button('Remove block '+name,()=>{delete draft.blocks[name];renderBlocks();changed();}));
  }
}
function render(){
  const top=['name','hypothesis','product','symbols','direction','timeframe','allow_reentry','pyramiding_additions','cooldown_bars','required_data','assumptions','failure_scenarios'];
  properties($('builder-general'),draft,contract.schema,top);
  for(const key of ['sizing','risk','execution','parameters'])properties($('builder-'+key),draft[key],schema(contract.schema.properties[key]));
  renderRules();renderBlocks();
  $('builder-preview-symbol').replaceChildren(...draft.symbols.map(symbol=>{const option=node('option',symbol);option.value=symbol;return option;}));
  $('builder-json').value=JSON.stringify(draft,null,2);controls();
}
async function refresh(){const data=await api('/strategies');const selected=$('builder-saved').value;$('builder-saved').replaceChildren(...data.strategies.map(s=>{const option=node('option',`${s.definition.name} · ${s.strategy_id} · v${s.version}`);option.value=s.strategy_id;return option;}));if(data.strategies.some(s=>s.strategy_id===selected))$('builder-saved').value=selected;}
async function versions(){const id=$('builder-saved').value;if(!id)return;const data=await api('/strategies/'+encodeURIComponent(id)+'/versions');if(id!==$('builder-saved').value)return;$('builder-version').replaceChildren(...data.versions.map(v=>{const option=node('option',`Version ${v.version} · ${date(v.created)}`);option.value=v.version;return option;}));$('builder-version').dataset.strategy=id;}
function table(id,headers,rows){const element=node('table'),head=element.createTHead().insertRow(),body=element.createTBody();for(const text of headers){const th=node('th',text);th.scope='col';head.append(th);}for(const values of rows){const row=body.insertRow();for(const value of values)row.append(node('td',String(value)));}$(id).replaceChildren(element);}
function explain(host,evidence){const list=node('ul');for(const [name,item] of Object.entries(evidence)){const li=node('li');li.append(node('p',`${title(name)}: ${item.passed===null?'unknown':item.passed?'passed':'rejected'}`));
    if(item.kind==='condition')li.append(node('p',`${item.field} @ ${item.timeframe} ${item.operator} ${item.rhs_field || JSON.stringify(item.threshold)}; observed ${item.observed ?? 'unavailable'}; RHS ${item.rhs_observed ?? 'unavailable'}; completed ${date(item.bar_end)}${item.reason?' · '+item.reason:''}`));
    if(item.percentile!=null)li.append(node('p',`Prior-reference percentile: ${item.percentile}.`));
    if(item.children)explain(li,Object.fromEntries(item.children.map((child,i)=>[`${item.kind} ${i+1}`,child])));if(item.child)explain(li,{[item.name]:item.child});list.append(li);
  }host.append(list);}
function decision(){if(!preview)return;const value=preview.decisions.find(d=>String(d.decision_time)===$('builder-decision').value);for(const id of ['builder-entry-evidence','builder-exit-evidence'])$(id).replaceChildren();if(value){explain($('builder-entry-evidence'),value.entry_evidence);explain($('builder-exit-evidence'),value.exit_evidence);}}
function renderPreview(){const p=preview;$('builder-preview-status').textContent=`${p.counts.passed} passed, ${p.counts.rejected} rejected, ${p.counts.unknown} unknown entry rules. These are rule decisions, not trades. UTC times.`;
  $('builder-preview-source').replaceChildren(node('p',`Strategy ${p.strategy_id} v${p.version} · ${p.strategy_hash} · Replay ${p.evaluation_hash} · ${p.rule_engine} · ${p.feature_engine}`),...Object.entries(p.datasets).map(([frame,data])=>node('p',`${data.product} ${data.symbol} ${frame} · ${data.source} · ${date(data.start)} to ${date(data.end)} · ${data.quality.missing_count} missing · SHA-256 ${data.dataset_hash}`)),...p.limitations.map(text=>node('p',text)));
  $('builder-decision').replaceChildren(...p.decisions.map(d=>{const option=node('option',date(d.decision_time));option.value=d.decision_time;return option;}));$('builder-decision').value=String(p.decisions.at(-1)?.decision_time || '');
  table('builder-preview-table',['Decision (UTC)','Entry rule','Exit rule'],p.decisions.slice(-300).map(d=>[date(d.decision_time),d.entry_passed??'unknown',d.exit_passed??'unknown']));decision();controls();}
function download(value,name){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));const a=node('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function report(error){$('builder-status').textContent=error.message || String(error);}
$('builder-save').addEventListener('click',async()=>{if(!draft||saving)return;saving=true;clearPreview();controls();const seq=generation,id=$('builder-id').value;try{const saved=await api('/strategies/versions',{method:'POST',body:JSON.stringify({strategy_id:id,expected_parent_hash:loaded?.strategy_id===id?loaded.content_hash:null,definition:draft})});await refresh();if(seq!==generation){$('builder-status').textContent=`Earlier draft saved as ${id} v${saved.version}; current edits remain unsaved.`;return;}loaded=saved;draft=clone(saved.definition);dirty=false;$('builder-status').textContent=`${saved.idempotent?'Existing identical':'Saved immutable'} version ${saved.version}.`;$('builder-identity').textContent=`${saved.strategy_id} v${saved.version} · SHA-256 ${saved.content_hash} · Parent ${saved.parent_hash || 'none'}`;render();}catch(error){report(error);}finally{saving=false;controls();}});
$('builder-template-load').addEventListener('click',()=>{clearPreview();loaded=null;draft=clone(contract.templates[$('builder-template').value]);dirty=true;render();$('builder-identity').textContent='Unsaved editable template. No profitability claim.';});
$('builder-refresh').addEventListener('click',()=>refresh().then(versions).catch(report));$('builder-saved').addEventListener('change',()=>versions().catch(report));
$('builder-load').addEventListener('click',async()=>{const id=$('builder-saved').value,v=$('builder-version').value;if(!id||!v)return;if($('builder-version').dataset.strategy!==id){report(Error('Wait for the selected strategy version history to load.'));return;}clearPreview();const seq=generation;try{const saved=await api('/strategies/'+encodeURIComponent(id)+'/versions/'+v);if(seq!==generation)return;loaded=saved;draft=clone(saved.definition);dirty=false;$('builder-id').value=id;render();$('builder-identity').textContent=`Loaded ${id} v${v} · SHA-256 ${saved.content_hash}. Editing appends a version; stale-head saves are rejected.`;}catch(error){report(error);}});
$('builder-clone').addEventListener('click',()=>{if(!draft)return;clearPreview();loaded=null;dirty=true;$('builder-id').value=($('builder-id').value.slice(0,58)+'-copy');draft.name=draft.name.slice(0,75)+' copy';render();$('builder-identity').textContent='Unsaved clone with a new strategy ID.';});
$('builder-add-block').addEventListener('click',()=>{const name=$('builder-block-name').value.trim();if(!/^[a-z][a-z0-9_]{0,39}$/.test(name)||Object.hasOwn(draft.blocks,name)){report(Error('Use a unique lowercase block name (letters, digits, underscore).'));return;}draft.blocks[name]=predicate();renderBlocks();changed();});
async function importDraft(raw){clearPreview();const seq=generation;const validated=await api('/strategies/validate',{method:'POST',body:JSON.stringify(raw.definition || raw)});if(seq!==generation)return;loaded=null;draft=clone(validated.definition);dirty=true;render();$('builder-identity').textContent='Validated imported draft. Save to create a trusted local version.';}
$('builder-json-current').addEventListener('click',()=>{$('builder-json').value=JSON.stringify(draft,null,2);});
$('builder-json-apply').addEventListener('click',()=>{try{const raw=JSON.parse($('builder-json').value);importDraft(raw).catch(report);}catch(error){report(error);}});
$('builder-import').addEventListener('change',async event=>{const file=event.target.files[0];if(!file)return;try{if(file.size>1000000)throw Error('Definition import exceeds 1 MB');await importDraft(JSON.parse(await file.text()));}catch(error){report(error);}finally{event.target.value='';}});
$('builder-export').addEventListener('click',()=>{if(draft)download(!dirty&&loaded?loaded:{definition:draft},'strategy-definition.json');});
$('builder-preview').addEventListener('click',async()=>{if(!loaded||dirty)return;clearPreview();controller=new AbortController();const seq=generation;const saved=loaded;$('builder-preview').disabled=true;$('builder-preview-status').textContent='Collecting exact completed datasets and explaining saved rules…';try{const result=await api(`/strategies/${encodeURIComponent(saved.strategy_id)}/versions/${saved.version}/preview`,{method:'POST',body:JSON.stringify({dataset:{product:saved.definition.product,symbol:$('builder-preview-symbol').value,interval:saved.definition.timeframe,limit:Number($('builder-preview-limit').value),closed_only:true}}),signal:AbortSignal.any([controller.signal,AbortSignal.timeout(120000)])});if(seq!==generation)return;preview=result;renderPreview();}catch(error){if(seq===generation)$('builder-preview-status').textContent='Rule replay unavailable: '+error.message;}finally{if(seq===generation)controls();}});
$('builder-export-preview').addEventListener('click',()=>{if(preview)download(preview,'strategy-rule-preview.json');});$('builder-decision').addEventListener('change',decision);
for(const id of ['builder-preview-symbol','builder-preview-limit'])$(id).addEventListener('change',clearPreview);
$('builder-id').addEventListener('input',changed);window.addEventListener('hashchange',()=>{if(location.hash!=='#builder')clearPreview();});
api('/strategies/schema').then(async data=>{contract=data;for(const button of $('q-builder-view').querySelectorAll('button'))button.disabled=false;$('builder-import').disabled=false;$('builder-template').replaceChildren(...Object.entries(data.templates).map(([key,value])=>{const o=node('option',value.name);o.value=key;return o;}));$('builder-research-templates').replaceChildren(...Object.values(data.research_templates||{}).map(t=>{const box=node('section'),link=node('a','Open the lab that studies this');link.href=t.lab;
  box.append(node('h3',t.name),node('p','Hypothesis: '+t.hypothesis));
  for(const [label,key] of [['Required data','required_data'],['Entry rules','entry_rules'],['Exit rules','exit_rules'],['Assumptions','assumptions'],['Risk conditions','risk_conditions'],['Known failure scenarios','failure_scenarios']]){const list=node('ul');for(const item of t[key])list.append(node('li',item));box.append(node('p',label),list);}
  box.append(link);return box;}));draft=clone(Object.values(data.templates)[0]);render();await refresh();await versions();$('builder-status').textContent='Ready. Save an immutable version before collecting rule replay data.';}).catch(report);
