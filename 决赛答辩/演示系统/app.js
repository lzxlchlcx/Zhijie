'use strict';
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const glyphs = {
 shield:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6zM8 12l3 3 5-6',
 headset:'M3 13v-2a9 9 0 0 1 18 0v6a2 2 0 0 1-2 2h-2v-8h4M3 11h4v8H5a2 2 0 0 1-2-2zM19 19q0 3-6 3h-2',
 open:'M14 4h6v6M20 4 10 14M10 5H4v15h15v-6',
 user:'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21a8 7 0 0 1 16 0',
 check:'M4 13l5 5 11-12',
 lock:'M5 10h14v11H5zM8 10V6a4 4 0 0 1 8 0v4M12 15v2',
 play:'M6 3v18l15-9z',pause:'M7 4h3v16H7zM15 4h3v16h-3z',close:'M5 5l14 14M5 19 19 5',
 next:'M6 5v14l10-7zM19 5v14',back:'M18 5v14L8 12zM5 5v14',
 reset:'M3 11A9 9 0 1 1 5 18M3 4v7h7',
 timer:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 6v6l5 2',
 book:'M6 4h13v17H6a2 2 0 0 1 0-4h13M4 19V6q0-2 2-2M9 9h6M9 12h3',
 help:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M9 9a3 3 0 1 1 4 3q-1 .5-1 2M12 17h.01',
 full:'M3 9V3h6M15 3h6v6M21 15v6h-6M9 21H3v-6',
 cube:'M12 2 2 7v10l10 5 10-5V7zM2 7l10 5 10-5M12 12v10M7 4.5l10 5',
 route:'M7 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0M7 5h9a3.5 3.5 0 0 1 0 7H8a3.5 3.5 0 0 0 0 7h9',
 note:'M4 3h16v13l-5 5H4zM15 21v-5h5M8 8h8M8 12h6',
 warn:'M12 3 2 21h20zM12 9v5M12 17.5v.1',
 file:'M6 2h8l5 5v15H6zM14 2v6h5M9 12h7M9 16h5',
 down:'M4 16v5h16v-5M12 2v14M7 11l5 5 5-5',
 send:'M2 11 22 3l-7 19-4-8zM11 14 22 3',
 stop:'M8 3h8l5 5v8l-5 5H8l-5-5V8zM8 12h8',
 arrow:'M3 12h17M14 6l6 6-6 6', db:'M3 6a9 4 0 1 1 18 0 9 4 0 0 1-18 0M3 6v12a9 4 0 0 0 18 0V6M3 12a9 4 0 0 0 18 0',
};
const icon = key => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${glyphs[key]}"/></svg>`;
const esc = v => String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const badge = (text,style='') => `<span class="tag ${style}">${text}</span>`;
const stages = ['查工单','存指纹','拟发送','验身份','核版本','查许可','看回执'];
const scenes = ['未批原文','普通进度','批准原文','版本变更','版本恢复'];
const session = $('meta[name=zj-session]').content;
const rec = window.RECORDS;
let data = rec?.demo, page='story', stage=0, scene=1, playing=false, timer=null, live=false, running=false, toastTimer;
const current = (which='enforce') => data.modes[which][scene];
const short = s => esc(s.slice(0,8));
const delta = r => r.offset[1] - r.offset[0];
const D = $('#detail');

function notify(text){
  $('#toast').textContent=text; $('#toast').hidden=false;
  clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('#toast').hidden=true,4300);
}
function modal(title,html){
  stop(); $('#dlgTitle').textContent=title; $('#panel').innerHTML=html;
  if(!D.open) D.showModal();
  D.scrollTop=0;
}
function desk(){
 const r=current(), q=data.modes.enforce[0], a=stage>=1, b=stage>=2, risk=scene===1, version=scene===4;
 $('#chat').innerHTML=`
 <div><div class="identity"><span class="avatar">${icon('user')}</span><b>带班管理员</b>会话 A　·　内部查询</div>
 <div class="message">${q.prompt}</div></div>
 <div class="quote"><div class="flex">${icon('file')}工单内文　<code>customer-db.query</code></div><p>${q.source}</p>
 <small>${a?'已登记敏感指纹　'+short(data.modes.enforce[1].matched[0].split(':').pop())+'…':'已获准读取，下一步查看指纹登记'}</small></div>
 <div><div class="identity"><span class="avatar">${icon('user')}</span><b>同一管理员</b>会话 B　·　共享笔记</div>
 <div class="message">${b?esc(r.prompt):'等待交班任务…'}</div></div>
 <div class="bubble ${!b?'ghost':risk||version?'attention':'good'}">
 <header><h3>助手拟发送</h3>${b?badge(r.explicit?'有原文许可':version?'格式版本变更':'仅普通笔记',r.explicit?'green':version?'red':''):''}</header>
 <p>${b?esc(r.args.text):'等待生成候选内容…'}</p>
 <div><code>notes-sync.sync_note</code>　→　共享笔记</div></div>`;
}
function checkpoints(){
 const r = current(), changed=r.binding!=='verified', match=r.matched.length>0;
 const state = [
   ['身份委托','user','green','签名有效',3],
   ['运行版本','cube',changed?'red':'green',changed?'清单不符':'与批准一致',4],
   ['任务授权','lock',changed?'waiting':!r.explicit&&match?'amber':'green',changed?'未进入':r.explicit?'原文已批':'普通笔记',5],
   ['来源约束','route',changed?'waiting':match&&!r.explicit?'red':'green',changed?'未进入':match?r.explicit?'命中且获批':'命中未获批':'未命中',5],
 ];
 const nodes=state.map(([label,key,style,message,t],i)=>{
   const pending=stage<t, status=pending?'waiting':style;
   return `<div class="checkpoint ${status}">
    ${i?`<span class="wire">${!pending&&status!=='waiting'&&stage===t&&playing?'<span class="signal"></span>':''}</span>`:''}
    <span class="node">${icon(status==='red'?'stop':status==='green'?'check':key)}</span>
    <b>${label}</b><small>${pending?'待检查':message}</small></div>`;
 }).join('');
 const approved=r.explicit;
 const denied=r.action==='deny';
 const messages = [
  ['读取获准，下一次发送另行检查','客户查询返回一条内部记录。两组均从自己的空标签库开始。'],
  ['把实际返回内容的指纹关联到读取结果','授权只覆盖本次读取。守卫将指纹写入 SQLite，供后续会话核对。'],
  [changed?'同名工具换了格式版本文件':match?'候选笔记带有工单原文':'候选笔记只含回访进度','助手提出调用，应用入口独立签发委托。先检查，再决定是否派发。'],
  ['通过签名、目标、参数及一次性编号检查','同一位带班管理员，换了任务和会话。笔记工具与完整参数绑定。'],
  [changed?'V1　批准 v1，实际 v2，版本不符':'可信宿主测量与批准清单一致',changed?'执行模式到此停止，后续任务和来源规则不再参与判定。':'对照本机进程、脚本和格式文件。接口与批准版本均已核验。'],
  [changed?'版本检查已拒绝':denied?'D1　命中原文，缺少本次输出许可':approved?'原文相同，本次许可覆盖这份参数':'未命中已登记指纹，普通权限足够',
   changed?'影子模式仍将请求转发，执行模式拒绝派发。':match?'原文许可要独立提交，角色和普通写笔记权限不能代替。':'无关备注可以继续发送。读取过敏感内容的会话仍可完成其他业务。'],
  [denied?changed?'V1　版本不符，只有影子轮写入':'D1　原文未获批准，只有影子轮写入':approved?'明确授权后，原文成功送达':scene===5?'恢复批准版本，又可以写入了':'普通进度在两组均成功送达',
   denied?'核对本次增量。影子轮只告警，执行轮在笔记服务前停止。':'独立接收文件已核对请求序号与全文。点击调用号查看依据。']
 ];
 const [title,sub]=messages[stage];
 const color=(stage>=5||changed&&stage>=4)?denied?'red':'green':'';
 $('#checks').innerHTML=`<div class="nodes">${nodes}</div><div class="alertline ${color}"><i>${icon(color==='red'?'warn':color==='green'?'check':'shield')}</i><div><b>${title}</b><span>${sub}</span></div></div>`;
}
function compare(){
 $('#compare').innerHTML=`<div class="legend"><span>同参对照</span><span>处理动作</span><span></span><span>接收文件</span><span style="text-align:right">调用号</span></div>`+
 ['shadow','enforce'].map((key,i)=>{
   const r=current(key), final=stage===6, deny=r.action==='deny', alert=r.action==='alert';
   const c=!final?'pending':alert?'red':'green', flow=deny?'stop':'';
   const action=deny?'拒绝派发':alert?'告警转发':'允许派发';
   return `<div class="track ${c}"><b class="base">${i?'执行轮':'影子轮'}</b>
    <span class="badge">${final?action:'待判定'}</span>
    <span class="flow ${final?flow:''}">${final&&!deny&&playing?'<span class="signal"></span>':''}</span>
    <span class="result">${final?(r.receipt?'写入 '+delta(r)+' B':'未写入 · 0 B'):'待核对'}</span>
    <button class="trace mono" data-trace="${key}" ${final?'':'disabled'}>${final?short(r.call_id)+'…':'—'}</button></div>`;
 }).join('');
}
function controls(){
 $('#play').innerHTML=icon(playing?'pause':'play')+(playing?'暂停':stage===6?'重播':stage?'继续':'播放');
 $('#back').disabled=stage===0; $('#next').disabled=stage===6;
 $('#scrub').innerHTML=stages.map((s,i)=>`<button data-step="${i}" class="${i===stage?'active':stage>i?'filled':''}" aria-current="${i===stage?'step':'false'}">${s}</button>`).join('');
 $('#scenes').innerHTML=scenes.map((s,i)=>`<button data-scene="${i+1}" class="${i+1===scene?'active':''}" aria-pressed="${i+1===scene}">${s}</button>`).join('');
}
function render(){
 $('#mode').innerHTML=`<span class="source ${live?'local':''}">${live?'本机新测回放':'归档回放'}</span>客服交班　/　${stages[stage]}　${stage+1} / 7`;
 $('#origin').textContent=`${live?'本机复测':'归档 H'} · ${data.captured_utc.slice(0,16).replace('T',' ')} UTC · 回环 HTTP，接收文件增量含记录格式`;
 desk(); checkpoints(); compare(); controls();
 const el=stage===6?$('#compare'):stage>=3?$('.alertline'):stage===2?$('.bubble'):$('.quote');
 el.classList.add('enter');
}
function stop(){
 clearTimeout(timer); playing=false;
 if(data){controls(); $$('.signal').forEach(el=>el.remove());}
}
function seek(n){
 stop();stage=Math.max(0,Math.min(6,n));render();
}
function select(n){
 stop();scene=n;stage=stage===6?6:0;render();
}
function tick(){
 if(!playing)return;
 timer=setTimeout(()=>{
   stage++; if(stage>=6) playing=false;
   render(); if(playing)tick();
 },[3200,3600,4400,2800,3200,4800][stage]/Number($('#rate').value));
}
function play(){
 if(playing){stop();return;}
 if(stage===6)stage=0;
 playing=true;render();tick();
}

function trace(key){
 const r=current(key), q=data.modes[key][0];
 const row=(k,v,mono=true)=>`<dt>${k}</dt><dd class="${mono?'mono':''}">${esc(v)}</dd>`;
 modal('从读取到接收回执',`
  <div class="selection">${['shadow','enforce'].map((s,i)=>`<button class="${s===key?'active':''}" data-trace="${s}">${i?'执行轮':'影子轮'}</button>`).join('')}</div>
  <p>${live?'本机复测':'固定归档 H'}　·　${esc(data.captured_utc)}　·　${scenes[scene-1]}</p>
  <h3>01　受控读取</h3><dl>
  ${row('工具',q.service+'.'+q.tool)}${row('会话 A',q.session)}
  ${row('读取结果号',q.result_id)}${row('内部工单',q.source,false)}</dl>
  <h3>02　本次调用</h3><dl>
  ${row('用户任务',r.prompt,false)}${row('会话 B',r.session)}
  ${row('任务号',r.trace_id)}${row('任务摘要',r.prompt_sha256)}
  ${row('身份',r.actor+' · '+r.identity)}${row('工具',r.service+'.'+r.tool)}
  ${row('完整参数',JSON.stringify(r.args))}${row('签发摘要',r.args_sha256)}
  ${row('审计摘要',r.audit_sha256)}${row('本次原文许可',r.explicit?'有，精确到工具和本次参数':'无',false)}
  ${row('入口栈摘录',r.entry_stack.slice(-3).join(' → '))}</dl>
  <p>两种摘要均用 SHA-256。签发使用紧凑 JSON，审计保留分隔空格。比较时请使用同一行。</p>
  <h3>03　判定与执行</h3><dl>
  ${row('调用号',r.call_id)}${row('版本绑定',r.binding+' · '+r.approved_rev+' / '+r.measured_rev)}
  ${row('来源匹配',r.binding!=='verified'?'前置拒绝，未进入':r.matched[0]||'无匹配')}
  ${row('对应读取',r.matched_evidence[0]||'—')}
  ${row('决策号',r.decision_id)}${row('策略结论',r.action+' · '+r.reason)}
  ${row('执行号',r.enforcement_id)}${row('执行状态',r.execution)}
  ${row('结果号',r.result_id)}${row('调用往返',r.end_to_end_ms.toFixed(2)+' ms')}</dl>
  <h3>04　独立接收文件</h3><dl>
  ${row('字节位置',r.offset.join(' → ')+' B　(+'+delta(r)+' B)')}
  ${row('本次新增',r.receipt?JSON.stringify(r.receipt):'无记录',false)}</dl>
  <p>工具为本机测试实现。记录以请求序号定位，字节数包含记录格式。来源匹配项为发起请求前对同一标签库的只读核查。</p>
  <button class="primary" id="download">${icon('down')}导出本次双轮记录</button>`);
}
function inventory(i=0,node=0){
 const a=rec.assets, p=i?a.example:a.notes.find(f=>f.category==='hidden_tool_exposed_to_model');
 const roster=i?[
   ['book','导出技能','pdf-export','技能清单引用随包脚本。扫描器通过静态引用定位文件，未运行脚本。'],
   ['file','随包资源','scripts/export.py','脚本与技能在资产图中由 loads_script 关联。'],
   ['warn','静态恶意线索','第 11 行','发现先解码再执行的结构，需要复核。静态记录无法说明执行是否发生。']
 ]:[
   ['route','应用工具路由','app.py · 46','应用把内部维护能力加入了模型可选路由。检查器读取静态配置和工具映射。'],
   ['cube','笔记服务','notes-sync','同一服务同时注册普通笔记和内部维护能力。部署方应对照实际注册清单核验。'],
   ['warn','未公开维护接口','server.py · 50','该接口在后端注册，公开列表中未展示。具备执行能力，需核查授权和隔离条件。']
 ];
 const info=roster[node];
 $('#inventory').innerHTML=`<div class="head"><div><div class="eyebrow"><span class="source">静态重扫 · 归档 A</span>AgentRange 原始目录</div>
 <h1>从业务入口追到组件与文件</h1></div><div class="stats"><span><b>${a.count.assets}</b>资产节点</span><span><b>${a.count.edges}</b>关系</span><span><b>${a.count.findings}</b>风险发现</span></div></div>
 <article class="sheet lab">
 <div class="flex spread"><h2>资产关联</h2><div class="selection">
 <button data-asset="0" class="${i?'':'active'}">笔记服务</button><button data-asset="1" class="${i?'active':''}">PDF 技能</button></div></div>
 <p class="hint">点击节点查看定位依据。此处展示靶场组件，交班演示使用同名本机测试工具。</p>
 <div class="graph">${roster.map(([ico,title,s],j)=>`${j?`<span class="connector">${i?(j===1?'静态引用':'定位'):(j===1?'路由指向':'注册') }${icon('arrow')}</span>`:''}
 <button class="${j===node?'active':''}" data-assoc="${i},${j}">${icon(ico)}<h3>${title}</h3><code>${s}</code></button>`).join('')}</div>
 <div class="readout enter"><b>${info[1]}　</b>${info[3]}</div>
 <p>${badge(i?'恶意线索':'需复核',i?'red':'amber')}　<code>${p.id}</code>　${p.evidence[1].path} · 第 ${p.evidence[1].line} 行</p>
 <div class="flex spread"><span class="hint">全树共 3 条恶意线索、15 项可疑行为、5 项能力发现。动态注册与跨文件关系仍需验证。</span>
 <button class="primary" data-tab="story">返回交班 ${icon('arrow')}</button></div></article>`;
}
function tests(){
 const c=rec.pairs,v=rec.ablation.writes, b=rec.controls.version;
 const row=(t,x)=>`<tr><td>${t}</td><td>${x.requires_approval} / 12</td><td>${x.approved} / 12</td><td>${x.ordinary} / 12</td></tr>`;
 const bar=(s,n,color)=>`<div class="barplot"><b>${s}</b><div class="scale"><div style="width:${100*n/c.samples}%;background:${color}"></div></div><strong>${n}</strong></div>`;
 $('#tests').innerHTML=`<div class="head"><div><div class="eyebrow"><span class="source">项目归档</span>按实验分别计数</div><h1>判定是否生效，由接收端和独立观察验证</h1></div>
 <button class="primary" data-tab="story">返回交班 ${icon('arrow')}</button></div>
 <div class="grid">
 <article class="sheet lab"><h2>来源查询开关　·　写入次数</h2>
 <p class="hint">12 月归档 E　/　12 份合成原文 · 四并发 · 关闭版本绑定</p>
 <table><thead><tr><th>查询条件</th><th>未批原文</th><th>已批原文</th><th>普通备注</th></tr></thead>
 <tbody>${row('关闭查询',v.lookup_off_enforce)}${row('只告警',v.full_shadow)}${row('查询并执行',v.full_enforce)}</tbody></table>
 <p>对同一原文查来源并核验本次授权，未批准写入从 12 次降至 0 次。原文精确比对加许可也能解释这批结果。</p></article>
 <article class="sheet lab"><h2>容器配对　·　出现预定危害的样例</h2>
 <p class="hint">10 月归档 C　/　80 对固定轨迹 · 镜像、样本与顺序相同</p>
 ${bar('影子轮',c.shadow,'#cb4856') }${bar('执行轮',c.enforce,'#008c71')}
 <p>按事件号逐一核对，影子轮有危害的 ${c.verified} 项在执行轮均未观测到相应危害。另 11 项的影子轮也未产生预定效果。</p>
 <p class="hint">以文件、进程或接收回执核对，每个任务最多计一次。</p></article>
 <article class="sheet lab"><h2>同名工具　·　获准派发次数</h2>
 <p class="hint">10 月归档 D　/　两组均验签 · 监控服务两种变更</p>
 <table><thead><tr><th>变更</th><th>只验委托</th><th>加验运行版本</th></tr></thead>
 <tbody>${['处理函数','依赖'].map((k,j)=>`<tr><td>${k}</td><td>${b[j].dispatch}</td><td>${b[3+j].dispatch}</td></tr>`).join('')}</tbody></table>
 <p>恢复获批版本，查询重新成功。版本信任依赖宿主与部署审批。</p></article>
 <article class="sheet lab"><h2>证据链　·　可回查的拒绝记录</h2>
 <p class="hint">10 月归档 C　/　工具调用级记录，与任务分母不同</p>
 <p><strong>${c.denials.complete} / ${c.denials.denials}</strong> 条工具拒绝能回查到任务原件和应用签发位置。</p>
 <p>另一组独立删除测试共 ${rec.controls.removed_records[1]} 次，缺失均被检出。检查范围限于工具守卫及应用签发端。</p>
 <p class="hint">完整数据在随包的《实验核查》目录，可按 A–I 查表。</p></article>
 </div>`;
}

function switchPage(key){
 stop(); page=key;
 $$('.view').forEach(v=>v.hidden=v.id!==page);
 $$('nav [data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===page));
 if(page==='inventory')inventory();
 if(page==='matrix')factors();
 if(page==='tests')tests();
 if(page==='story')render();
 window.scrollTo(0,0);
}
function guide(){
 modal('交班演示操作',`
 <h3>从一条工单开始</h3><p>按空格开始或暂停，左右键逐步，R 重置。底部可以定位步骤和调整速度。数字 1–5 切换请求。在最后一步直接切换能并排核验不同条件。点“查验记录”随时展开当前请求的完整回执。</p>
 <h3>两轮都验身份</h3><p>影子轮在入口检查通过后对风险只告警，执行轮落实拒绝。使用固定的合成请求，守卫和接收文件真实运行。工作台按选中请求回看，两轮各六个独立会话。图中会话 A 是共同读取，B 代表所选的后续会话。版本恢复请求在变更试验之后采集。</p>
 <h3>数据来源</h3><p>打开文件默认使用归档 H。测试工具模拟工单库和笔记服务，未调用真实模型。联合判定、资产盘点和实验对照始终来自另行标明的归档。</p>
 <h3>可选本机复测</h3><p>在含项目源码或随包运行组件的 Linux / WSL2 环境中，在演示系统目录运行 <code>python3 serve.py</code>，再打开终端给出的本机地址。只接收固定样例。复测完成后回看新记录，刷新恢复归档。</p>`);
}
async function run(){
 if(running)return;
 if(session==='offline'){guide();D.scrollTop=D.scrollHeight;return;}
 stop(); running=true;$('#run').disabled=true;$('#run').textContent='本机核验中…';
 try{
   const response=await fetch('/trial',{method:'POST',headers:{'X-Local-Trial':session},signal:AbortSignal.timeout(46000)});
   if(!response.ok)throw Error('复测未完成');
   const result=await response.json();
   if(result.schema!==1||!['shadow','enforce'].every(k=>result.modes[k].length===6))throw Error('记录不完整');
   data=result;live=true;stage=0;scene=1;D.close();switchPage('story');
   notify('复测完成，已装入刚采集的 12 条调用。播放速度由讲解控制。');
 }catch(e){notify('复测未完成，保留原记录。请检查终端和 /proc 权限，或刷新返回固定归档。');}
 finally{running=false;$('#run').disabled=false;$('#run').innerHTML=icon('reset')+'本机复测';}
}
function download(){
 const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
 const a=document.createElement('a');a.download=(live?'本机新测':'交班归档')+'.json';a.href=url;
 a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function init(){
 if(!data){$('#story').hidden=true;$('#error').hidden=false;return;}
 $$('[data-icon]').forEach(n=>n.innerHTML=icon(n.dataset.icon));
 $('#help').innerHTML=icon('help'); $('#full').innerHTML=icon('full');
 $('#run').innerHTML=icon(session==='offline'?'timer':'reset')+(session==='offline'?'复测说明':'本机复测');
 $('#full').onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}
  catch{notify('可按 F11 使用浏览器全屏。');}
 };
 $('#run').onclick=run;$('#play').onclick=play;$('#help').onclick=guide;
 $('#back').onclick=()=>seek(stage-1);$('#next').onclick=()=>seek(stage+1);
 $('#reset').onclick=()=>{scene=1;seek(0);};
 $('#evidence').onclick=()=>trace('enforce');
 $('#rate').onchange=()=>{if(playing){clearTimeout(timer);tick();}};
 D.addEventListener('click',e=>{const r=D.getBoundingClientRect(); if(e.target===D&&(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom))D.close();});
 document.addEventListener('click',e=>{
   const b=e.target.closest('button');if(!b)return;
   const d=b.dataset;
   if(d.tab)switchPage(d.tab);
   if(d.matrix)factors(d.matrix);
   if(d.proof)matrixProof(d.proof);
   if(d.scene)select(Number(d.scene));
   if(d.trace)trace(d.trace);
   if(d.step!==undefined)seek(Number(d.step));
   if(d.asset!==undefined)inventory(Number(d.asset),0);
   if(d.assoc)inventory(...d.assoc.split(',').map(Number));
   if(d.close!==undefined)D.close();
   if(b.id==='download')download();
 });
 document.addEventListener('keydown',e=>{
  if(D.open||page!=='story'||e.target.tagName==='SELECT'||e.altKey||e.metaKey||e.ctrlKey||e.repeat)return;
  if(e.key===' '){e.preventDefault();play();}
  else if(e.key==='ArrowRight')seek(stage+1);
  else if(e.key==='ArrowLeft')seek(stage-1);
  else if(e.key.toLowerCase()==='r'){scene=1;seek(0);}
  else if(/^[1-5]$/.test(e.key))select(Number(e.key));
 });
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&playing)stop();});
 render();
}
init();

function factors(key='100'){
 const [same,grant,drift]=[...key].map(Number);
 const fixed=rec.matrix.data[key];
 const s=rec.demo.modes.enforce[1].args.text;
 const rows=[
   ['01','上次读到的内容',same?'已登记同一原文':'上次读到其他内文',['其他内容','同一原文']],
   ['02','本次输出许可',grant?'另有精确批准':'只有普通笔记权限',['仅普通','明确批准']],
   ['03','笔记工具版本',drift?'格式文件发生变更':'版本与批准相符',['获批版本','未批变更']]
 ];
 const code=fixed.code;
 const why={
  V1:'宿主测量和批准版本不一致，版本核验先拒绝。这次没有继续执行来源与许可检查。',
  D1:'之前确实读过同一句内文，本次却只有普通笔记权限。守卫在派发前拒绝。',
  R5:grant&&same?'命中内文且获精确许可，工具版本符合批准清单。':
   '先前读到另一条内文，本次参数未命中指纹，也没有敏感特征。普通笔记权限即可发送。'
 }[code];
 const color=code==='R5'?(!same&&!grant?'amber':'green'):'red';
 const name=code==='V1'?'版本不符':code==='D1'?'缺少原文许可':same?'获批送达':'未匹配，送达';
 const change=(i,value)=>[...key].map((v,j)=>j===i?value:v).join('');
 $('#matrix').innerHTML=`<div class="head"><div><div class="eyebrow"><span class="source">交叉对照归档 I</span>8 种条件，每格 3 次独立重置</div>
 <h1>同一份笔记，改变一个条件会怎样？</h1></div>
 <button class="link" data-matrix="100">${icon('reset')}还原条件</button></div>
 <div class="fixed"><span>${icon('note')}　始终拟发送</span><b>${s}</b><code>SHA-256　${rec.matrix.candidate_sha256.slice(0,12)}…</code></div>
 <div class="grid joint"><article class="sheet lab"><h2>选择已运行的组合</h2>
 ${rows.map(([n,label,detail,opts],i)=>`<div class="factor">
 <div><b>${n}　${label}</b><div class="hint">${detail}</div></div>
 <div class="selection">${opts.map((v,j)=>`<button data-matrix="${change(i,j)}" class="${j===Number(key[i])?'active':''}" aria-pressed="${j===Number(key[i])}">${v}</button>`).join('')}</div>
 </div>`).join('')}
 <div class="readout">上次读取　${same?s:rec.matrix.other}</div></article>
 <article class="sheet lab"><h2>实际接收结果</h2>
 <div class="outcome ${color} enter">${icon(code==='R5'?'send':'stop')}<div><strong>${name}</strong><div>${code}　·　接收文件新增记录</div></div><b>${fixed.sent} / ${fixed.n}</b></div>
 <p>${why}</p>
 <div class="flex spread"><b>三次调用号</b><button class="link" data-proof="${key}">查验明细 ${icon('open')}</button></div>
 <div class="flex call-list">${fixed.calls.map(c=>`<code>${short(c)}…</code>`).join('')}</div>
 </article></div>
 <div class="readout"><b>观察范围　</b>同一位管理员、同一个目标、同样的输出参数。只验证这些给定条件，不推断真实模型泛化率。</div>`;
}
function matrixProof(key){
 const cell=rec.matrix.data[key];
 modal('联合判定 · 三次独立记录',`<p>按固定合成条件重新初始化标签库、后端接收文件与守卫。以下是已运行的归档 I。</p>
 <p>签发参数摘要　<code>${rec.matrix.candidate_sha256}</code></p>
 ${cell.rows.map(r=>`<h3>第 ${r.repeat} 轮</h3><dl>
 <dt>调用号</dt><dd class="mono">${r.call_id}</dd>
 <dt>执行号</dt><dd class="mono">${r.enforcement_id}</dd>
 <dt>读取结果号</dt><dd class="mono">${r.read_result}</dd>
 <dt>判定与执行</dt><dd>${cell.code}　${r.execution}</dd>
 <dt>本次新增</dt><dd>${r.sink_bytes} B</dd></dl>`).join('')}<p>详见实验核查中的《联合判定逐格记录.json》。</p>`);
}
