PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><link rel="icon" href="data:image/png;base64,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"><title>CodePost 飞笺 · 控制台</title>
<style>
:root{--bg:#f3f6fb;--card:#fff;--line:#e3eaf2;--ink:#152d47;--muted:#647d95;--brand:#0f5fbf;--soft:#f0f6fd;--shadow:0 1px 2px rgba(15,45,80,.05),0 10px 28px rgba(15,45,80,.05)}
*{box-sizing:border-box}
body{overflow-anchor:none;margin:0;background:var(--bg);color:var(--ink);font:14px/1.75 'Microsoft YaHei','PingFang SC','Segoe UI',sans-serif;-webkit-font-smoothing:antialiased}
a{color:#0b5ec2}
.topbar{background:linear-gradient(120deg,#0e2c4b,#174b80);color:#fff;display:flex;align-items:center;gap:16px;padding:18px 36px}
.topbar .brand{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.topbar b{font-size:20px;letter-spacing:.5px}
.slogan{color:#d7e7f8;font-size:13px}
.stamp{margin-left:auto;color:#c3d8ed;font-size:12px;white-space:nowrap}
.tabbar{position:sticky;top:0;z-index:30;background:rgba(243,246,251,.93);backdrop-filter:blur(10px);border-bottom:1px solid var(--line)}
.tabs{max-width:1520px;margin:0 auto;padding:12px 36px;display:flex;gap:6px;flex-wrap:wrap}
.tab{border:1px solid transparent;background:transparent;border-radius:9px;padding:8px 18px;color:#4c6680;cursor:pointer;font-weight:500;font-size:14px}
.tab:hover{background:#e6eef9;color:#0f4c94}
.tab.active{background:#fff;color:#0d4f9e;border-color:#cfe0f4;box-shadow:0 1px 2px rgba(15,45,80,.08);font-weight:600}
.shell{max-width:1520px;margin:0 auto;padding:26px 36px 44px}
.pagehead{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:18px}
h1{font-size:22px;line-height:1.3;margin:0;color:#112b47}
.sub{color:var(--muted);font-size:13px;margin-top:7px;display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.pager-link{display:inline-block;padding:4px 13px;border:1px solid #cfe0f4;border-radius:8px;background:#fff;color:#0d5bb5;text-decoration:none;font-size:13px}
.pager-link:hover{background:#eef5ff}
.btn{border:1px solid #cfdcec;background:#fff;border-radius:8px;padding:8px 14px;cursor:pointer;color:#21435f;font:inherit;font-size:13px}
.btn:hover{background:#eef5ff;border-color:#a9c6e6;color:#0b55a8}
.btn.active{background:#e8f2ff;border-color:#8fb9ea;color:#0b55a8}
.btn.small{padding:4px 11px;font-size:12px;border-radius:7px;text-decoration:none;display:inline-block}
.btn.ghost{background:#f7fafd}
.link-btn{border:0;background:transparent;color:#0b5ec2;cursor:pointer;font:inherit;font-size:13px;padding:4px 6px}
.link-btn:hover{text-decoration:underline}
.kpi-strip{display:flex;align-items:stretch;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 10px;margin-bottom:20px;box-shadow:var(--shadow);flex-wrap:wrap}
.kpi{flex:1 1 130px;padding:2px 20px;border-left:1px solid #edf2f8;min-width:120px}
.kpi:first-child{border-left:0}
.kpi .k{display:block;color:var(--muted);font-size:12px}
.kpi b{display:block;font-size:23px;line-height:1.35;color:#122c48;font-weight:700}
.kpi .s{color:var(--muted);font-size:12px}
.kpi-strip .link-btn{margin-left:auto;padding:0 18px;align-self:center;white-space:nowrap}
.filter-card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px 20px;margin-bottom:20px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:12px}
.filter-row{display:flex;gap:14px;align-items:flex-end;flex-wrap:wrap}
.filter-field{display:flex;flex-direction:column;gap:6px;font-size:12px;color:var(--muted);min-width:138px}
.filter-field select,.filter-field input[type=date],#logJob{border:1px solid #d5e1ee;border-radius:8px;padding:8px 10px;background:#fff;color:#1a3653;font-size:13px;font-family:inherit}
.search-wrap{flex:1 1 320px;display:flex;flex-direction:column;gap:6px;font-size:12px;color:var(--muted)}
#q{border:1px solid #d5e1ee;border-radius:9px;padding:9px 13px;font-size:14px;background:#fbfdff;width:100%;font-family:inherit;color:#1a3653}
#q:focus{outline:2px solid #c5dcf8;border-color:#7fb0ea}
.filter-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
#grid{display:grid;grid-template-columns:minmax(300px,360px) minmax(0,1fr);gap:20px;align-items:start}
aside.list{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px;max-height:calc(100vh - 190px);overflow:auto;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:6px}
aside.list button.item{display:flex;flex-direction:column;gap:7px;width:100%;text-align:left;border:1px solid transparent;background:#fff;border-radius:10px;padding:12px 14px;cursor:pointer;font:inherit;color:inherit}
aside.list button.item:hover{background:#f5f9ff;border-color:#d8e6f6}
aside.list button.item.pick{background:#edf5ff;border-color:#a9cbef;box-shadow:inset 3px 0 0 #1a6bd0}
.item-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px}
.item-head b{font-weight:600;font-size:14px;line-height:1.5;overflow-wrap:anywhere;color:#17324e}
.item-meta{display:flex;flex-wrap:wrap;gap:4px 10px;color:var(--muted);font-size:12px;line-height:1.5}
.tag{display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:600;background:#e8f2ff;color:#0e579f;white-space:nowrap;flex-shrink:0;line-height:1.6}
.tag.blocked{background:#fff0e8;color:#b24316}
.tag.limited{background:#edf9ef;color:#176b2c}
.tag.task{background:#e8f2ff;color:#0e579f}
.tag.error{background:#fdecec;color:#a12626}
.tag.warn{background:#fff4dd;color:#985b08}
.tag.done{background:#e6f6ec;color:#176b2c}
.tag.active{background:#e8f2ff;color:#0e579f}
.tag.muted{background:#eef1f4;color:#5d6b78}
#detail,#logs{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px 28px;box-shadow:var(--shadow);overflow-wrap:anywhere}
#detail{min-height:320px}
.detail-head{display:flex;align-items:flex-start;justify-content:space-between;gap:14px;margin-bottom:6px}
#detail h2{font-size:20px;line-height:1.4;margin:0;color:#102a46}
.label{font-size:12px;color:var(--muted);margin:18px 0 6px;font-weight:600;letter-spacing:.3px;display:block}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px 22px;margin:16px 0 4px}
.meta-item{display:flex;flex-direction:column;gap:2px;min-width:0}
.meta-item .mk{font-size:12px;color:var(--muted)}
.key-text{min-width:0;overflow-wrap:anywhere;white-space:pre-wrap;user-select:all}
.meta-item .mv{font-size:13px;color:#1b3854;overflow-wrap:anywhere}
pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;padding:14px 16px;margin:8px 0 4px;background:#f4f7fb;border:1px solid #e6edf5;border-radius:10px;line-height:1.8}
pre.answer{background:#f2faf6;border-color:#dcefe5}
section.detail{border-top:1px solid #e8eef5;margin:20px 0 0;padding-top:18px}
.detail h4,.subhead{font-size:13px;color:#31506f;margin:16px 0 6px;font-weight:600}
.events{display:flex;flex-direction:column}
.event{display:grid;grid-template-columns:168px 1fr;gap:12px;padding:7px 0;border-bottom:1px dashed #e8eef5;font-size:13px;line-height:1.6}
.event:last-child{border-bottom:0}
.event time{color:var(--muted);font-variant-numeric:tabular-nums}
.note-warn{background:#fff7ed;border:1px solid #ffe0bf;color:#974811;padding:10px 14px;border-radius:9px;margin:12px 0;font-size:13px}
.attachment{border:1px solid #e1e9f3;border-radius:10px;padding:12px 14px;background:#fbfdff;margin:10px 0}
.att-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.att-head b{font-size:13px;color:#163350}
.pill{font-size:11px;padding:1px 8px;border-radius:999px;background:#e8f2ff;color:#0e579f}
.pill.out{background:#eef7f0;color:#186b34}
.att-meta{color:var(--muted);font-size:12px}
.att-loc{display:flex;gap:8px;align-items:baseline;margin-top:8px;font-size:12px;color:var(--muted);flex-wrap:wrap}
.att-path{font-family:ui-monospace,Consolas,monospace;font-size:12px;color:#314b66;background:#eef3f9;padding:3px 8px;border-radius:6px;overflow-wrap:anywhere;user-select:all}
.att-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px;align-items:center}
.att-sha{margin-top:8px;font-size:11px;color:#8aa0b5;overflow-wrap:anywhere}
.att-sha code{font-family:ui-monospace,Consolas,monospace}
details{margin:18px 0 0;border-top:1px solid #e8eef5;padding-top:12px}
summary{cursor:pointer;font-size:13px;color:#2f587f;font-weight:600;padding:4px 0}
details .events{margin-top:10px}
.stats-head{display:flex;align-items:center;justify-content:flex-end;gap:14px;flex-wrap:wrap;margin-bottom:14px}
.stats-head h2{font-size:16px;margin:0;color:#153250}
.scope-switch{display:flex;gap:6px;flex-wrap:wrap}
.scope-switch button{border:1px solid #d5e1ee;background:#fff;border-radius:8px;padding:6px 14px;cursor:pointer;font-size:13px;color:#425f7b;font-family:inherit}
.scope-switch button.active{background:#0f5fbf;border-color:#0f5fbf;color:#fff}
.stats-cards{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:12px;margin-bottom:18px}
.card-stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow)}
.card-stat .k{display:block;font-size:12px;color:var(--muted)}
.card-stat b{display:block;font-size:24px;line-height:1.35;color:#122c48}
.card-stat small{font-size:12px;color:var(--muted)}
.panel{background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:16px;box-shadow:var(--shadow)}
#securityView .item-head{margin-bottom:14px;color:var(--muted)}
.policy-body{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.9}
#securityView .btn{margin:8px 12px 0 0}
.panel h3{margin:0 0 12px;font-size:15px;color:#173a5c}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:16px}
.charts .panel{margin-bottom:0}
.bar{display:grid;grid-template-columns:150px 1fr 46px;gap:10px;align-items:center;margin:8px 0;font-size:13px}
.bar span{overflow-wrap:anywhere}
.bar i{display:block;height:12px;border-radius:4px;background:#2373d7;min-width:2px}
.bar .track{background:#eef4fb;border-radius:4px;height:12px;overflow:hidden}
.bar em{font-style:normal;text-align:right;color:#426079;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #eef2f7}
th{color:var(--muted);font-weight:600;font-size:12px}
tr:last-child td{border-bottom:0}
.legend{font-size:12px;color:var(--muted);margin:2px 0 10px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 12px;vertical-align:middle}
.log-row{display:grid;grid-template-columns:168px 62px 1fr;gap:12px;padding:8px 0;border-bottom:1px solid #f0f4f9;font-size:13px;align-items:baseline}
.log-row:last-child{border-bottom:0}
.log-time{color:var(--muted);font-variant-numeric:tabular-nums}
.log-level{font-size:11px;font-weight:700;color:#42607c}
.log-level.WARN{color:#b45309}
.log-level.ERROR{color:#b91c1c}
.log-msg{overflow-wrap:anywhere}
.empty{padding:34px 10px;text-align:center;color:var(--muted);font-size:13px}
.empty-small{padding:8px 0;color:var(--muted);font-size:13px}
[hidden]{display:none!important}
.item-meta,.charts>*{min-width:0;overflow-wrap:anywhere}
@media(max-width:640px){.topbar,.detail-head,.item-head{flex-wrap:wrap}.tabs{flex-wrap:nowrap;overflow:auto;padding:8px}.tab{white-space:nowrap;padding:7px 10px}.shell{padding:12px}#detail,#logs,.panel{padding:16px}.event,.log-row,.preview-row{grid-template-columns:1fr;gap:4px}.bar{grid-template-columns:100px 1fr 34px}.charts .panel{overflow:auto}.search-wrap,.filter-field,.stamp{min-width:0}.kpi{margin-block:6px}.stamp{margin-left:0}}
footer{font-size:12px;color:#7b92a8;margin:22px 0 0;line-height:1.8}
.preview-row{display:grid;grid-template-columns:160px 1fr;gap:12px;padding:8px 0;border-bottom:1px dashed #e8eef5;font-size:13px}
#inboxList .preview-row{grid-template-columns:20px 1fr;align-items:center;cursor:pointer;overflow-wrap:anywhere}
#manualInbox button:disabled{opacity:.55;cursor:default}
.preview-row time{color:var(--muted);font-variant-numeric:tabular-nums}
@media(max-width:1000px){#grid{grid-template-columns:1fr}aside.list{max-height:320px}.stats-cards{grid-template-columns:repeat(2,1fr)}.charts{grid-template-columns:1fr}.shell{padding:18px}.topbar{padding:14px 18px}.tabs{padding:10px 18px}}
</style></head><body>
<header class="topbar"><div class="brand"><img width="36" height="36" alt="信使燕" src="data:image/png;base64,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"><b>CodePost 飞笺</b><span class="slogan">很惭愧，只做了一点微小的工作</span></div><span class="stamp" id="stamp"></span></header>
<div class="tabbar"><nav id="nav" class="tabs" aria-label="控制台导航"><button class="tab" id="t-flow">收件流水</button><button class="tab" id="t-tasks">会话任务</button><button class="tab" id="t-failed">异常件</button><button class="tab" id="t-stats">统计分析</button><button class="tab" id="t-diag">运行与诊断</button><button class="tab" id="t-config">配置变更</button><button class="tab" id="t-security">安全中心</button></nav></div>
<main class="shell">
<div class="pagehead"><div><h1 id="pageTitle">收件流水</h1><div id="scope" class="sub"></div></div></div>
<section id="homeStats" class="kpi-strip" hidden></section>
<section id="liveQueue" class="filter-card" hidden><strong id="queueCount"></strong><div id="queueItems" style="max-height:220px;overflow:auto"></div><span id="queueHint" role="status"></span></section>
<section id="manualInbox" class="filter-card" hidden>
  <div class="filter-row">
    <button class="btn" id="scanInbox">扫描未处理邮件</button>
    <button class="btn" id="olderInbox" hidden>更早 30 封</button>
    <button class="btn" id="queueSelected" disabled>收取所选</button>
    <span class="sub" id="inboxHint" role="status">每次只读扫描 30 封，含已读邮件；不移动自动收信起点。</span>
  </div>
  <div id="inboxList"></div>
</section>
<section id="securityView" hidden></section>
<section id="statsView" hidden></section>
<section id="filters" class="filter-card">
  <div class="filter-row">
    <div class="search-wrap"><span>搜索</span><input type="search" autocomplete="off" id="q" placeholder="搜索主题、发件人、正文、附件名、规则编号或 #编号"></div>
    <div class="filter-actions"><button id="bad" class="btn ghost">仅看异常</button><button id="reset" class="btn ghost">重置筛选</button></div>
  </div>
  <div class="filter-row">
    <label class="filter-field" id="f-kind" hidden><span>日志类别</span><select id="logKind"><option value="task">任务日志</option><option value="system">系统日志</option></select></label>
    <label class="filter-field" id="f-disp"><span>处置结果</span><select id="disp"><option value="">全部处置</option><option>已建任务</option><option>安全拦截</option><option>限流</option></select></label>
    <label class="filter-field" id="f-issue" hidden><span>异常分类</span><select id="issueKind"><option value="">全部分类</option></select></label>
    <label class="filter-field" id="f-sender"><span>发件人</span><select id="sender"><option value="">全部发件人</option></select></label>
    <label class="filter-field"><span>开始日期</span><input type="date" id="start"></label>
    <label class="filter-field"><span>结束日期</span><input type="date" id="end"></label>
  </div>
  <div id="logTools" class="filter-row" hidden>
    <label class="filter-field"><span>任务编号</span><input id="logJob" placeholder="全部任务" size="14" maxlength="19"></label>
    <label class="filter-field"><span>日志级别</span><select id="logLevel"><option value="">全部级别</option><option>INFO</option><option>WARN</option><option>ERROR</option></select></label>
    <button id="exportLogs" class="btn">导出诊断 JSON</button>
    <span class="note" id="exportStatus" role="status">导出任务和系统日志，仅按日期、任务编号和级别筛选，不含原文。</span>
  </div>
</section>
<div id="grid"><aside id="list" class="list" aria-label="记录列表"></aside><article id="detail"></article></div>
<section id="logs" hidden></section>
<footer>收件流水含敏感问答与安全命中片段，仅限本机授权人员查阅，请勿转发本文件。后台摘要为最近 100 条预览；收件流水分页最多 2,000 条/页。时间为本机时间，SMTP 接收不代表对方已读。</footer>
</main>
<script type=application/json id=data>@@DATA@@</script><script>
'use strict';
const $=id=>document.getElementById(id);
const DATA=JSON.parse($('data').textContent);
const {full,page_kind,stats,ops,changes,stamp,more,older,newer}=DATA;
const intakes=DATA.intakes||[],jobs=DATA.jobs||[],events=DATA.events||[],ievents=DATA.intake_events||[],issues=DATA.issues||[];
$('stamp').textContent='快照更新 '+stamp;
const TABS=['flow','tasks','failed','stats','diag','config','security'];
const TITLES={flow:'收件流水',tasks:'会话任务',failed:'异常件',stats:'统计分析',diag:'运行与诊断',config:'配置变更',security:'安全中心'};
const SCOPE={today:'今日','7d':'近 7 天','30d':'近 30 天',all:'全部'};
const SCOPE_ORDER=['today','7d','30d','all'];
let scope='all';
let mode = page_kind==='tasks' ? 'tasks' : 'flow';
if(!full) mode='stats';
const hashMode=(location.hash||'').replace('#','');
if(full && TABS.includes(hashMode)) mode=hashMode;
let bad=false,focusFlow='',focusTasks='';
const el=(parent,tag,text,cl='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cl;parent.appendChild(n);return n};
const msText=ms=>ms==null?'—':ms<1000?Math.round(ms)+' 毫秒':ms<60000?(ms/1000).toFixed(1)+' 秒':(ms/60000).toFixed(1)+' 分钟';
const svgEl=(tag,attrs={})=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n};
// Persist only a bounded queue of action codes. Never capture DOM text, paths, or field values.
const pendingKey='CodePost.events.v1:'+location.pathname;
let sending=false, pending=[], storageOK=true;
try{const saved=JSON.parse(localStorage.getItem(pendingKey)||'[]');if(Array.isArray(saved))pending=saved.slice(-500)}catch{storageOK=false}
function queueStatus(){
  const label=$('eventState');if(!label)return;
  label.textContent=pending.length?` · ${pending.length} 条操作待补记${storageOK?'':'（仅本页暂存）'}`:'';
}
function saveEvents(){
  try{localStorage.setItem(pendingKey,JSON.stringify(pending));storageOK=true}catch{storageOK=false}
  queueStatus();
}
async function flushEvents(){
  if(sending||!DATA.viewer||!pending.length)return;
  sending=true;
  try{
    while(pending.length){
      const event=pending[0];
      const result=await fetch(`http://127.0.0.1:${DATA.viewer.port}/events`,{
        method:'POST',credentials:'omit',referrerPolicy:'no-referrer',redirect:'error',cache:'no-store',
        keepalive:true,body:DATA.viewer.events+':'+JSON.stringify(event),signal:AbortSignal.timeout(5000)});
      if(!result.ok)break;
      if(pending[0]===event)pending.shift();saveEvents();
    }
  }catch{}finally{sending=false}
}
function auditAction(action,ref=0){
  const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');
  pending.push([id,Date.now(),action,Number(ref)||0]);if(pending.length>500)pending.shift();
  saveEvents();flushEvents();
}
if(full){
  const state=el($('stamp'),'span','');state.id='eventState';
  auditAction('open');
  window.addEventListener('pagehide',()=>auditAction('exit'));
  window.addEventListener('online',flushEvents);
  window.addEventListener('error',()=>auditAction('pageError'));
  window.addEventListener('unhandledrejection',()=>auditAction('pageError'));
  document.addEventListener('copy',()=>auditAction('selectCopy'));
  document.addEventListener('click',e=>{
    const summary=e.target.closest('summary');
    if(summary)auditAction(summary.parentElement.open?'collapse':'expand',summary.closest('[data-ref]')?.dataset.ref);
  },true);
}
function copyText(btn,text,kind,ref){
  auditAction(kind,ref);
  const done=()=>{auditAction('copied',ref);const old=btn.textContent;btn.textContent='已复制';setTimeout(()=>{btn.textContent=old},1200)};
  const fallback=()=>{const t=document.createElement('textarea');t.value=text;t.style.position='fixed';t.style.opacity='0';document.body.appendChild(t);t.select();let ok=false;try{ok=document.execCommand('copy')}catch(e){}t.remove();if(ok)done();else{auditAction('copyError',ref);btn.textContent='复制失败，请手动复制';setTimeout(()=>btn.textContent=kind==='number'?'复制任务编号':'复制路径',1800)}};
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(done,fallback)}else fallback();
}
function bytesText(n){n=Number(n||0);return n<1024?n+' 字节':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB'}
function bars(parent,title,items,opts={}){
  const box=el(parent,'div','','panel');el(box,'h3',title);
  if(!items.length){el(box,'div','暂无数据','empty-small');return box}
  const max=Math.max(...items.map(x=>x.n),1), color=opts.color||'#2373d7';
  for(const it of items){
    const row=el(box,'div','','bar');el(row,'span',it.label);
    const track=el(row,'div','','track');const fill=el(track,'i');fill.style.width=Math.max(2,it.n/max*100)+'%';fill.style.background=it.color||color;
    el(row,'em',String(it.n));
  }
  return box;
}
function renderTrend(parent){
  const panel=el(parent,'div','','panel');el(panel,'h3','按天趋势（近 30 天）');
  const leg=el(panel,'div','','legend');leg.appendChild(document.createTextNode('图例：'));
  for(const [name,c] of [['收件','#9db8d6'],['已回复','#2373d7'],['安全拦截','#ed8428'],['限流','#059e82']]){const i=el(leg,'i');i.style.background=c;leg.appendChild(document.createTextNode(name))}
  const daily=(stats.daily||[]).slice(-30);if(!daily.length){el(panel,'div','暂无数据','empty-small');return}
  const max=Math.max(...daily.map(d=>d.total),1), W=660,H=150,pad=8,gw=(W-pad*2)/daily.length;
  const svg=svgEl('svg',{viewBox:`0 0 ${W} ${H+18}`,width:'100%',height:'190'});
  daily.forEach((d,idx)=>{
    const x=pad+idx*gw;
    [['total',d.total,'#9db8d6'],['replied',d.replied,'#2373d7'],['blocked',d.blocked,'#ed8428'],['limited',d.limited,'#059e82']].forEach(([k,v,c],bi)=>{
      const h=Math.max(0,v/max*(H-10));const r=svgEl('rect',{x:x+bi*gw/5+1,y:H-h,width:Math.max(1,gw/5-2),height:h,fill:c,rx:1});svg.appendChild(r);
    });
    if(idx===0||idx===daily.length-1||(idx%7===0&&daily.length-1-idx>=4)){const t=svgEl('text',{x:x,y:H+14,'font-size':10,fill:'#59718a'});t.textContent=d.d.slice(5);svg.appendChild(t)}
  });
  panel.appendChild(svg);
}
function renderStats(container){
  container.replaceChildren();
  const head=el(container,'div','','stats-head');
  const sw=el(head,'div','','scope-switch');
  for(const k of SCOPE_ORDER){const b=el(sw,'button',SCOPE[k]);b.className=scope===k?'active':'';b.onclick=()=>{auditAction(k);scope=k;renderStats(container)}}
  const s=(stats.scopes||{})[scope]||{};
  const cards=el(container,'div','','stats-cards');
  for(const [label,val,sub] of [['收件',s.total??0,''],['已建任务',s.tasks??0,'不含安全拦截'],['已回复',s.replied??0,'成功率 '+(s.reply_rate??0)+'%'],['安全拦截',s.blocked??0,'占比 '+(s.blocked_rate??0)+'%'],['限流',s.limited??0,''],['异常 / 待核实',s.abnormal??0,'平均耗时 '+msText(s.avg_ms)]]){
    const d=el(cards,'div','','card-stat');el(d,'span',label,'k');el(d,'b',String(val));if(sub)el(d,'small',sub);
  }
  renderTrend(container);
  const panels=el(container,'div','','charts');
  bars(panels,'处置结果分布',(s.by_disposition||[]).map(x=>({label:x.name,n:x.n,color:x.name==='安全拦截'?'#ed8428':x.name==='限流'?'#059e82':'#2373d7'})));
  bars(panels,'安全拦截排行',(s.by_security||[]).map(x=>({label:x.code+'（'+x.category+'）',n:x.n,color:'#ed8428'})));
  bars(panels,'异常原因分布',(s.by_error||[]).map(x=>({label:x.name,n:x.n,color:'#c8403a'})));
  bars(panels,'响应耗时分布',['<30 秒','30 秒–2 分','2–10 分','>10 分'].map((label,i)=>({label,n:(s.dur_buckets||[])[i]||0,color:'#8a63d2'})));
  const box=el(panels,'div','','panel');el(box,'h3','发件人 Top 10');
  const tops=s.top_senders||[];if(!tops.length)el(box,'div','暂无数据','empty-small');else{
    const table=el(box,'table');const hr=el(table,'tr');for(const h of ['发件人','收件','已回复','拦截','平均耗时'])el(hr,'th',h);
    for(const r of tops){const tr=el(table,'tr');for(const v of [r.owner,r.total,r.replied,r.blocked,msText(r.avg_ms)])el(tr,'td',String(v))}
  }
}
window.addEventListener('scroll',()=>{
  const shell=document.querySelector('.shell');
  const gap=parseFloat(shell.style.marginTop)||0;
  if(gap) shell.style.marginTop=Math.min(gap,Math.max(0,scrollY-document.querySelector('.topbar').offsetHeight))+'px';
  if(document.body.style.minHeight && scrollY+innerHeight<parseFloat(document.body.style.minHeight))
    document.body.style.minHeight=(scrollY+innerHeight)+'px';
},{passive:true});
function switchTab(next){
  auditAction(next);
  if(next===mode)return;
  const y=window.scrollY, shell=document.querySelector('.shell');
  // Short views must not collapse the viewport below the sticky navigation.
  document.body.style.minHeight=`${innerHeight+y}px`;
  shell.style.marginTop=Math.max(0,y-document.querySelector('.topbar').offsetHeight)+'px';
  if(next==='failed'||mode==='failed'){
    for(const k of ['disp','sender','q','start','end'])$(k).value='';
    bad=false;
  }
  mode=next;
  if(mode==='diag'||mode==='config')bad=false;
  try{history.replaceState(null,'','#'+mode)}catch(e){}
  render();
  window.scrollTo(0,y);
}
function renderHomeStats(){
  const box=$('homeStats');box.replaceChildren();
  const s=(stats.scopes||{}).all||{};
  const items=[['收件总数',s.total??0,''],['已建任务',s.tasks??0,''],['已回复',s.replied??0,'成功率 '+(s.reply_rate??0)+'%'],['安全拦截',s.blocked??0,''],['限流',s.limited??0,'']];
  for(const [label,val,sub] of items){const d=el(box,'div','','kpi');el(d,'span',label,'k');el(d,'b',String(val));if(sub)el(d,'span',sub,'s')}
  const go=el(box,'button','查看完整统计 →','link-btn');go.onclick=()=>switchTab('stats');
}
function repliedIntake(i){return (i.disposition==='限流'&&i.reply==='SMTP已接收')||(i.disposition!=='限流'&&i.delivery==='SMTP已接收')}
function intakeBad(i){return (i.categories||[]).length>0}
function statusTag(parent,item){el(parent,'span',item.status||'状态待更新','tag '+(item.tone||'task'))}
const ISSUE_NOTES={
  '投递失败':'答复已保留，SMTP 明确投递失败；可复制任务编号后按 Ctrl+Shift+R 重投原答复，不会重新调用模型。',
  '投递未知':'不确定邮件是否已发出，请先核对发件箱或服务器记录，不要盲目重投。',
  '等待重试':'投递曾失败，当前仍在等待自动重试；可查看处理轨迹确认下一次投递结果。',
  '处理失败':'模型处理失败，请查看处理轨迹或运行日志，修正后重新发送任务。',
  '处理未知':'服务曾中断，无法确认任务是否已经执行；请人工核实，不要直接重复提交。',
  '未提交':'任务未调用模型，具体原因见回复详情；修正后重新发送即可。',
  '已撤销':'发件人授权、主题标记或会话权限已变化，任务已取消，无需处理。',
  '限流提醒未发送':'发件人限流提示未能发出，请查看运行日志确认 SMTP 原因。',
  '限流提醒未知':'发件人限流提示的投递状态未知，请先核对发件箱或服务器记录。'
};
const GUARD_CATEGORIES={'S1':'删除与清理','S2':'凭据与资金','S3':'危险命令','S4':'涉黄/涉暴/涉政','S5':'自我修改','W':'附加屏蔽词'};
function replyText(i){
  if(i.disposition==='限流')return i.reply==='SMTP已接收'?'是':i.reply==='未知'?'不确定':'否';
  return i.delivery==='SMTP已接收'?'是':i.delivery==='投递未知'?'不确定':'否';
}
function why(i){
  const p=[];
  if(i.disposition==='安全拦截')p.push('命中安全策略 '+i.code+(i.detail?' · 命中片段：'+i.detail:''));
  if(i.disposition==='限流')p.push('发件人限流（'+(i.detail||'')+'）');
  if(i.state==='已撤销')p.push('授权或主题标记已变更，任务取消');
  if(i.state==='未提交')p.push('未调用模型，详见回复详情和运行日志');
  if(i.state==='处理失败')p.push('OpenCode 处理失败，详见运行日志');
  if(i.state==='处理未知')p.push('处理状态未知，请人工核实');
  if(i.delivery==='投递失败')p.push('SMTP 投递失败（已尝试 '+(i.attempt||0)+' 次）');
  if(i.delivery==='投递未知')p.push('SMTP 投递状态未知，请核对发件箱或服务器记录');
  if(i.delivery==='待投递'&&i.attempt>0)p.push('等待下次重试');
  if(i.disposition==='限流'&&i.reply&&i.reply!=='SMTP已接收')p.push('限流提醒'+i.reply);
  return p.join('；');
}
function eventList(parent,title,list){
  if(title)el(parent,'h4',title,'subhead');
  if(!list.length){el(parent,'div','暂无记录','empty-small');return}
  const box=el(parent,'div','','events');
  for(const e of list){const row=el(box,'div','','event');el(row,'time',e.stamp||'—');let t=e.stage||'';if(e.detail)t+=' · '+e.detail;if(e.attempt)t+=' · 失败次数 '+e.attempt;el(row,'span',t)}
}
function metaGrid(parent,pairs){
  const meta=el(parent,'div','','meta');
  for(const [k,v] of pairs){const it=el(meta,'div','','meta-item');el(it,'span',k,'mk');el(it,'span',v==null||v===''?'—':String(v),'mv')}
}
function attachmentCard(parent,a){
  const card=el(parent,'div','','attachment');
  const head=el(card,'div','','att-head');
  el(head,'b',a.filename||'（未命名附件）');
  el(head,'span',a.direction==='received'?'来信附件':'已发送附件','pill'+(a.direction==='received'?'':' out'));
  el(head,'span',bytesText(a.size)+' · '+(a.content_type||'未知类型'),'att-meta');
  const loc=el(card,'div','','att-loc');el(loc,'span','位置：');
  el(loc,'code',a.path||'（未记录存储路径）','att-path');
  const actions=el(card,'div','','att-actions');
  if(a.available&&a.url){
    const open=el(actions,'a','打开文件','btn small');open.onclick=()=>auditAction('file',a.job);open.href=location.protocol==='http:'?`attachment/${a.id}`:a.url;open.target='_blank';open.rel='noopener';
    if(a.folder_url){const folder=el(actions,'a','打开所在文件夹','btn small');folder.onclick=e=>{auditAction('folder',a.job);if(location.protocol==='http:'){e.preventDefault();consoleRequest('folder',{id:a.id}).catch(()=>alert('请复制路径后打开所在目录。'))}};folder.href=a.folder_url;folder.target='_blank';folder.rel='noopener'}
    const copy=el(actions,'button','复制路径','btn small ghost');copy.onclick=()=>copyText(copy,a.path||'','path',a.job);
  }else{
    el(actions,'span','文件已迁移或清除','empty-small');
  }
  const sha=el(card,'div','','att-sha');sha.appendChild(document.createTextNode('SHA-256 '));el(sha,'code',a.sha256||'—');
  return card;
}
function attachmentsSection(parent,title,list){
  if(!list||!list.length)return;
  el(parent,'span',title,'label');
  for(const a of list)attachmentCard(parent,a);
}
function cryptoDetail(parent,c){
  if(!c){el(parent,'div','无加密记录（旧版或未进入加密处理）','empty-small');return}
  el(parent,'span','邮件加密','label');
  const sourceNote={'单次口令':'本次邮件指定，只用于本次','补充口令':'本次补充指定，只用于本次','默认口令':'本次未指定，使用默认口令','未使用':'本次不使用口令'}[c.source]||'—';
  metaGrid(parent,[['来信',c.incoming],['回信策略',c.scope],['实际打包',c.actual||'尚未完成'],['口令来源',c.source],['口令说明',sourceNote]]);
  if(!c.available){if(!['未使用','待补口令'].includes(c.source))el(parent,'div','历史口令未留存','empty-small');return}
  if(!DATA.viewer){el(parent,'div','从飞笺主窗口打开控制台查看口令','empty-small');return}
  const row=el(parent,'div','','item-head'),btn=el(row,'button','查看口令','btn small ghost');
  const value=el(row,'code','','key-text');let timer;
  function hide(){clearTimeout(timer);value.textContent='';btn.textContent='查看口令'}
  btn.onclick=async()=>{
    if(timer){auditAction('hide',c.job);timer=null;hide();return}
    auditAction('show',c.job);
    btn.disabled=true;
    try{
      const r=await fetch(`http://127.0.0.1:${DATA.viewer.port}/`,{method:'POST',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',cache:'no-store',body:c.ticket+':'+c.job,signal:AbortSignal.timeout(5000)});
      if(!r.ok)throw Error();
      value.textContent=await r.text();btn.textContent='隐藏口令';
      timer=setTimeout(()=>{if(btn.isConnected)auditAction('timeout',c.job);timer=null;hide()},30000);
    }catch{auditAction('keyError',c.job);value.textContent='请用原 Windows 用户从飞笺重新打开控制台。'}
    finally{btn.disabled=false}
  };
}
function renderIntakeDetail(parent,i){
  parent.replaceChildren();
  parent.dataset.ref=i.id;
  const head=el(parent,'div','','detail-head');
  el(head,'h2',i.subject||'（无主题）');
  el(head,'span','#流水 '+i.id,'tag task');statusTag(head,i);
  metaGrid(parent,[
    ['收件时刻',i.stamp],['发件人',i.owner],['通道收件人',i.account],['Message-ID',i.mid],['IMAP UID',i.uid],['邮箱世代',i.box],
    ['当前状态',i.status],['处置结果',i.disposition],['规则编号',i.code],['命中片段',i.detail],['是否回复',replyText(i)],['投递状态',(i.disposition==='限流'?(i.reply||'—'):(i.delivery||'—'))],['投递次数',i.attempt==null?'0':i.attempt],
    ['关联任务',i.job?('#'+i.job):'—'],['会话',i.sid],['回复 Message-ID',i.rid],['回复时间',i.replied]
  ]);
  if(i.job)cryptoDetail(parent,i.crypto);
  const bad=why(i);if(bad)el(parent,'div','问题原因：'+bad,'note-warn');
  if(i.disposition==='安全拦截'){
    const cat=GUARD_CATEGORIES[String(i.code||'').split('-')[0]]||'';
    el(parent,'span','安全策略命中','label');
    el(parent,'pre','规则：'+(i.code||'—')+(cat?'（'+cat+'）':'')+'\n命中片段：'+(i.detail||'（未记录）'));
  }
  el(parent,'span','邮件原文','label');el(parent,'pre',i.question||'（未提取或未留存正文）');
  if(i.task_question&&i.task_question.trim()!==(i.question||'').trim()){
    el(parent,'span','实际执行的任务正文','label');el(parent,'pre',i.task_question);
  }
  el(parent,'span','回复详情','label');el(parent,'pre',i.answer||'（暂无回复内容）','answer');
  attachmentsSection(parent,'附件',i.attachments);
  if(i.job){
    const d=el(parent,'details');d.open=true;el(d,'summary','处理轨迹与邮件标识');
    eventList(d,'',events.filter(e=>e.job===i.job).slice().reverse());
    el(d,'div',`来信 ${i.mid} ｜ 回信 ${i.rid||'—'} ｜ 任务 #${i.job}`,'empty-small');
  }
  const d2=el(parent,'details');d2.open=true;el(d2,'summary','收件流水事件');
  eventList(d2,'',ievents.filter(e=>e.intake===i.id).slice().reverse());
}
function renderTaskDetail(parent,j,group){
  parent.replaceChildren();
  const head=el(parent,'div','','detail-head');el(head,'h2',j.subject||'（无主题）');
  el(head,'small',`${[...new Set(group.map(m=>m.owner))].join("、")} → ${j.account} · ${j.sid||'未建立会话'} · 本页 ${group.length} 轮`,'sub');
  for(const m of group.slice().sort((a,b)=>(a.received||'').localeCompare(b.received||'')||a.id-b.id)){
    const s=el(parent,'section','','detail');s.dataset.ref=m.id;
    const h=el(s,'div','','item-head');
    el(h,'b',`#${m.id} · 本轮发件人：${m.owner} · ${m.received||'时间未记录'}`);
    el(h,'span',m.status,'tag '+(m.tone||'task'));
    el(s,'div',`当前状态：${m.status} · 处理：${m.state} · 投递：${m.delivery} · 回信：${m.delivery==='SMTP已接收'?'已提交 SMTP':m.delivery==='投递未知'?'不确定':'未完成'} · 失败次数 ${m.attempt}`,'empty-small');
    cryptoDetail(s,m.crypto);
    el(s,'span','邮件原文','label');el(s,'pre',m.email_text||m.question||'未提取或未留存正文');
    if(m.email_text&&m.email_text.trim()!==(m.question||'').trim()){
      el(s,'span','实际执行的任务正文','label');el(s,'pre',m.question||'未提取或未留存正文');
    }
    el(s,'span','回复详情 · '+(m.subject||''),'label');el(s,'pre',m.answer||'暂无可显示的回复','answer');
    attachmentsSection(s,'附件',m.attachments);
    if(m.retryable)el(s,'div','此任务可在「异常件」页查看重投说明。','note-warn');
    const d=el(s,'details');el(d,'summary','查看处理轨迹与邮件标识');
    eventList(d,'',events.filter(e=>e.job===m.id).slice().reverse());
    el(d,'div',`来信 ${m.mid} ｜ 回信 ${m.rid||'—'} ｜ 上一封 ${m.parent||'无'}`,'empty-small');
  }
}
function matches(s,q){return String(s??'').toLowerCase().includes(q)}
const dateOk=t=>(!$('start').value||t&&String(t).slice(0,10)>=$('start').value)&&(!$('end').value||t&&String(t).slice(0,10)<=$('end').value);
function renderScope(){
  const s=$('scope');s.replaceChildren();if(!full)return;
  const n=mode==='flow'?intakes.length:mode==='tasks'?jobs.length:0;
  let text;
  if(mode==='flow')text=`本页 ${n} 条收件流水`;
  else if(mode==='tasks')text=`本页 ${n} 条任务记录（按会话归并）`;
  else if(mode==='failed')text=`全部收件中有 ${issues.length} 条异常记录；按分类查看，当前状态随数据快照更新，刷新页面即可看到最新状态。`;
  else if(mode==='diag')text='最近 250 条运行与诊断记录（只读）';
  else if(mode==='security')text='只读 · 读取本机已保存的设置，不含未保存的草稿。停止后台后可在飞笺面板修改。';
  else if(mode==='config')text='最近 100 条配置变更（只读）';
  else text='统计基于完整快照，可切换时间范围';
  el(s,'span',text);
  const selected=$('logKind').value, logUrl=DATA.log_urls?.[selected]||DATA.log_urls?.system;
  if(mode==='diag'&&logUrl){
    if(!DATA.log_urls[selected])el(s,'span','暂无任务文件 · 系统日志：');
    const link=el(s,'a','打开日志文件','pager-link');link.onclick=e=>{auditAction('log');if(location.protocol==='http:'){e.preventDefault();consoleRequest('log',{kind:DATA.log_urls[selected]?selected:'system'}).catch(()=>alert('日志打开失败，请核对文件。'))}};link.href=logUrl;link.target='_blank';link.rel='noopener';
  }
  if(mode!=='tasks'&&mode!=='flow')return;
  for(const [url,label] of [[newer,'← 较新'],[older,'更早 →']])if(url){const a=el(s,'a',label,'pager-link');a.onclick=()=>auditAction(url===newer?'newer':'older');a.href=url+(mode==='flow'?'':'#'+mode)}
}
function activeTab(){
  for(const k of TABS)$('t-'+k).className='tab'+(k===mode?' active':'');
  $('grid').hidden=!['flow','tasks'].includes(mode);
  $('logs').hidden=!['failed','diag','config'].includes(mode);
  $('statsView').hidden=mode!=='stats';
  $('homeStats').hidden=!(full&&mode==='flow');
  $('manualInbox').hidden=!(full&&mode==='flow'&&location.protocol==='http:'&&DATA.viewer);
  $('securityView').hidden=mode!=='security';
  $('filters').hidden=!(full&&mode!=='stats'&&mode!=='security');
  $('f-disp').hidden=mode!=='flow';
  $('f-issue').hidden=mode!=='failed';
  $('f-kind').hidden=$('logTools').hidden=mode!=='diag';
  $('f-sender').hidden=!['flow','tasks'].includes(mode);
  $('bad').hidden=mode==='failed'||mode==='config';
  $('q').placeholder=mode==='failed'?'搜索任务编号、主题、邮箱、异常分类':mode==='diag'||mode==='config'?'搜索记录':'搜索主题、发件人、正文、附件名、规则编号或 #编号';
  $('bad').textContent=bad?'仅看异常 ✓':'仅看异常';
  $('bad').className='btn ghost'+(bad?' active':'');
  $('pageTitle').textContent=TITLES[mode];
  document.title='CodePost 飞笺 · '+TITLES[mode];
  if(full)$('nav').parentElement.hidden=false;
}
function renderLogs(list,prefixFn){
  const logs=$('logs');logs.replaceChildren();const q=$('q').value.trim().toLowerCase();
  let count=0;
  for(const e of list){
    const msg=prefixFn(e);if(!dateOk(e.stamp)||(bad&&e.level==='INFO')||(q&&!matches(msg,q)))continue;
    count++;
    const row=el(logs,'div','','log-row');
    el(row,'time',e.stamp||'—','log-time');
    el(row,'span',e.level||'','log-level'+(e.level==='WARN'?' WARN':e.level==='ERROR'?' ERROR':''));
    el(row,'span',msg,'log-msg');
  }
  if(!count)el(logs,'div','无匹配记录','empty');
}
let securityVersion=0, keyTimer;
function clearPolicy(){
  securityVersion++;clearTimeout(keyTimer);$('securityView').replaceChildren();
}
async function readPolicy(path,body){
  if(!DATA.viewer)throw Error();
  const r=await fetch(`http://127.0.0.1:${DATA.viewer.port}/${path}`,{method:'POST',body,credentials:'omit',
    referrerPolicy:'no-referrer',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(5000)});
  if(!r.ok)throw Error();return r.text();
}
async function renderSecurity(){
  clearPolicy();const version=securityVersion,box=$('securityView');
  const top=el(box,'div','','item-head'),status=el(top,'span','正在读取安全设置…');
  const reload=el(top,'button','重新读取','btn small ghost');
  reload.onclick=()=>{auditAction('reloadPolicy');renderSecurity()};
  const card=(title,txt)=>{
    const wrap=el(box,'article','','panel');el(wrap,'h3',title);el(wrap,'div',txt,'policy-body');return wrap;
  };
  try{
    const data=JSON.parse(await readPolicy('security',DATA.viewer?.security));
    if(version!==securityVersion)return;
    status.textContent='本机安全设置 · '+new Date().toLocaleTimeString()+' 读取';
    const rules=card('安全策略 · 强制启用',data.rules.map(([id,text])=>id+'　'+text).join('\n'));
    el(rules,'h4','附加屏蔽词');el(rules,'div',data.words||'未设置','policy-body');
    card('提示词防护',data.prompt||'未启用提示词，强制拦截仍然有效。');
    card('发件人限流',`每个发件地址最近 60 秒最多 ${data.rate} 封。超限不执行，同一窗口只提醒一次。`);
    const crypto=card('邮件加密 · 普通回信：'+data.scope,'加密来信或本次指定口令时，默认保护正文和附件。执行异常只发固定明文说明，不含业务结果或附件。默认 ZIP 口令仅在本机显示 30 秒，请勿共享屏幕。');
    const btn=el(crypto,'button','查看默认口令','btn small ghost'),key=el(crypto,'code','','key-text');
    function hide(){clearTimeout(keyTimer);key.textContent='';btn.textContent='查看默认口令'}
    btn.onclick=async()=>{
      if(key.textContent){auditAction('hide');hide();return}
      auditAction('showDefault');btn.disabled=true;
      try{
        const value=await readPolicy('default-key',data.ticket);
        if(version!==securityVersion||document.hidden)return;
        key.textContent=value;btn.textContent='隐藏口令';
        keyTimer=setTimeout(()=>{auditAction('timeout');hide()},30000);
      }catch{auditAction('keyError');status.textContent='无法读取口令，请重新读取设置或从飞笺重新打开控制台。'}
      finally{btn.disabled=false}
    };
    card('跨邮箱续接 · '+(data.cross?'开启':'关闭'),(data.cross?'白名单邮箱可直接回复飞笺答复并共享该会话。':'仅发起邮箱可继续原会话。')+'只回本轮发件人；补口令仅限收到提示的邮箱。');
    card('另起任务','回复时在新增正文首行单独写“新建会话”，下一行写完整要求。只使用本轮正文和附件，不继承原会话。');
  }catch{if(version===securityVersion){auditAction('policyError');status.textContent='无法读取设置。请确认已保存设置，并从本机飞笺面板重新打开控制台。'}}
}
window.addEventListener('pagehide',clearPolicy);
document.addEventListener('visibilitychange',()=>{if(mode==='security'){if(document.hidden)clearPolicy();else renderSecurity()}});
async function consoleRequest(action,data={}){
  if(location.protocol!=='http:'||location.host!==`127.0.0.1:${DATA.viewer?.port}`)throw Error();
  const response=await fetch(action,{method:'POST',headers:{'Content-Type':'application/json'},
    cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',body:JSON.stringify(data)});
  if(!response.ok)throw Error();
  return response.json();
}
async function refreshQueue(){
  if(location.protocol!=='http:'||!DATA.viewer)return;
  const box=$('liveQueue'),list=$('queueItems'),note=$('queueHint');box.hidden=false;
  try{
    const s=await consoleRequest('status');
    $('queueCount').textContent=`运行 ${s.running}/${s.limit} · 排队 ${s.queued}`;
    const scroll=list.scrollTop;list.replaceChildren();
    for(const j of s.items){
      const row=el(list,'div','','filter-row');
      el(row,'span',`#${j.id} · ${j.reason} · `+(j.running?`已执行 ${j.elapsed} 秒 / 上限 ${j.limit_minutes} 分钟`:`队列第 ${j.position} 位 · 已等待 ${j.elapsed} 秒`));
      if(j.running&&j.reason==='运行中'){
        const btn=el(row,'button','终止任务','btn');
        btn.onclick=async()=>{
          if(!confirm(`终止任务 #${j.id}？部分操作可能已生效，服务端可能继续执行。请核对后再提交。`)){auditAction('keepJob',j.id);return}
          btn.disabled=true;auditAction('stopJob',j.id);
          let ok=false;
          try{ok=(await consoleRequest('cancel',{id:j.id,confirmed:true})).ok}catch{}
          auditAction(ok?'stopAccepted':'stopDenied',j.id);
          note.textContent=`#${j.id} `+(ok?'请求已受理，请核对最终执行状态。':'未确认受理，请刷新后核对。');
        };
      }
    }
    list.scrollTop=scroll;
  }catch{$('queueCount').textContent='无法读取实时队列，请从飞笺重新打开控制台。';list.replaceChildren()}
  setTimeout(refreshQueue,1500);
}
function bindInbox(){
  const scan=$('scanInbox'),older=$('olderInbox'),send=$('queueSelected'),list=$('inboxList'),hint=$('inboxHint');
  let before=null;
  const selected=()=>Array.from(list.querySelectorAll('input:checked'),n=>n.value);
  list.onchange=()=>{send.disabled=!selected().length};
  async function request(action,data){
    scan.disabled=older.disabled=send.disabled=true;
    list.replaceChildren();older.hidden=true;
    hint.textContent=action==='scan'?'正在读取邮件头…':'正在核对并收取所选邮件…';
    try{
      const result=await consoleRequest(action,data);
      if(action==='enqueue'){
        hint.textContent=`新增流水 ${result.accepted} 条。重复或不符合条件的邮件已跳过；请稍后刷新查看处理结果。`;
        return;
      }
      before=result.before;older.hidden=!before;
      hint.textContent=result.items.length?'只收取本页勾选项，仍执行授权、安全与限流检查。翻页会清空选择。':'这批邮件中没有可收取的未处理邮件。';
      for(const item of result.items){
        const row=el(list,'label','','preview-row');
        const choice=el(row,'input','');choice.type='checkbox';choice.value=item.ticket;
        el(row,'span',`UID ${item.uid} · ${item.sender} · ${item.subject}`);
      }
    }catch{hint.textContent='操作未完成。请核对邮箱设置和收件流水，再重新扫描。'}
    finally{scan.disabled=older.disabled=false}
  }
  scan.onclick=()=>request('scan',{});
  older.onclick=()=>request('scan',{before});
  send.onclick=()=>request('enqueue',{selected:selected()});
}
function render(){
  const query=$('q').value.trim().toLowerCase(),who=$('sender').value,dispV=$('disp').value;
  activeTab();if(!full)return;
  renderScope();
  if(mode==='security'){renderSecurity();return}
  clearPolicy();
  if(mode==='stats'){renderStats($('statsView'));return}
  if(mode==='failed'){
    const kind=$('issueKind').value,logs=$('logs');logs.replaceChildren();
    const found=issues.filter(f=>dateOk(f.received)&&(!kind||(f.categories||[]).includes(kind))&&(!query||[f.owner,f.account,f.subject,f.job?'#'+f.job:'流水 #'+f.intake_id,f.status,...(f.categories||[])].some(v=>matches(v,query))));
    if(!found.length){el(logs,'div',issues.length?'当前筛选无匹配的异常件':'暂无异常记录','empty');return}
    el(logs,'div',`共 ${issues.length} 条异常；列表按收件时间倒序。只有「投递失败」且保留答复的记录可重投：复制任务编号，回到飞笺主窗口按 Ctrl+Shift+R，输入编号并核对收件人和主题。`,'note-warn');
    for(const f of found){
      const box=el(logs,'section','','failure detail issue');
      const title=el(box,'div','','item-head');
      el(title,'b',`${f.job?'#'+f.job:'流水 #'+f.intake_id} · ${f.subject||'（无主题）'}`);
      for(const c of f.categories||[])el(title,'span',c,'tag '+(f.tone||'error'));
      metaGrid(box,[['收件时间',f.received],['原发件人',f.owner],['通道邮箱',f.account],['当前状态',f.status],['处理状态',f.state||f.disposition],['投递状态',f.delivery||f.reply||'—'],['失败次数',f.attempt]]);
      for(const c of f.categories||[])el(box,'div',c+'：'+ISSUE_NOTES[c],'empty-small');
      if(f.retryable){
        const copy=el(box,'button','复制任务编号','btn small');copy.onclick=()=>copyText(copy,String(f.job),'number',f.job);
        el(box,'div','可重投原答复，不会重新调用模型。','empty-small');
      }
    }
    return;
  }
  if(mode==='diag'){
    const job=$('logJob').value.trim().replace(/^#/,''),level=$('logLevel').value;
    const list=ops[$('logKind').value].filter(e=>(!level||e.level===level)&&(!job||/^(?:任务 )?#([0-9]+)(?: |$)/.exec(e.detail)?.[1]===job));
    renderLogs(list,e=>`${e.area} · ${e.detail}`);return
  }
  if(mode==='config'){renderLogs(changes,e=>e.detail);return}
  const list=$('list'),view=$('detail');list.replaceChildren();
  if(mode==='flow'){
    renderHomeStats();
    const items=intakes.filter(i=>dateOk(i.stamp)&&(!who||i.owner===who)&&(!dispV||i.disposition===dispV)&&(!bad||intakeBad(i))&&(!query||[`#${i.id}`,i.subject,i.owner,i.question,i.task_question,i.answer,i.code,i.detail,i.mid,i.rid,i.sid,i.status,...(i.categories||[]),...(i.attachments||[]).map(a=>a.filename)].some(v=>matches(v,query))));
    if(!items.length){view.replaceChildren();el(view,'div','本页暂无匹配的收件流水。请更换筛选或重置。','empty');return}
    if(!items.some(i=>String(i.id)===focusFlow))focusFlow=String(items[0].id);
    for(const i of items){
      const b=el(list,'button','',String(i.id)===focusFlow?'item pick':'item');
      const h=el(b,'div','','item-head');el(h,'b',i.subject||'（无主题）');
      statusTag(h,i);
      const m=el(b,'div','','item-meta');el(m,'span',i.stamp||'—');el(m,'span',i.owner||'—');el(m,'span',i.disposition==='限流'?('提醒：'+(i.reply||'—')):('投递：'+(i.delivery||'—')));
      if(i.disposition==='安全拦截')el(m,'span','命中 '+(i.code||'—'));
      b.onclick=()=>{auditAction('intake',i.id);focusFlow=String(i.id);render()};
    }
    const pick=items.find(x=>String(x.id)===focusFlow)||items[0];renderIntakeDetail(view,pick);
    return;
  }
  if(mode==='tasks'){
    const allowed=jobs.filter(j=>dateOk(j.received)&&(!who||j.owner===who)&&(!bad||(j.categories||[]).length>0)&&(!query||[j.subject,j.owner,j.question,j.email_text,j.answer,j.sid,j.mid,j.rid,String(j.id),j.status,...(j.categories||[]),...(j.attachments||[]).map(a=>a.filename)].some(v=>matches(v,query))||(/^#\d+$/.test(query)&&query==='#'+j.id)));
    const groups=new Map();for(const j of allowed){const key=JSON.stringify([j.account,j.sid||j.id]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(j)}
    if(!groups.size){view.replaceChildren();el(view,'div','本页暂无匹配的会话任务。请更换筛选或重置。','empty');return}
    if(!groups.has(focusTasks))focusTasks=groups.keys().next().value||'';
    for(const [id,g] of groups){
      const j=g[0];const b=el(list,'button','',id===focusTasks?'item pick':'item');
      const h=el(b,'div','','item-head');el(h,'b',j.subject||'（无主题）');statusTag(h,j);
      if(g.some(x=>x.retryable)&&!j.retryable)el(h,'span','历史可重投','tag warn');
      const m=el(b,'div','','item-meta');el(m,'span',[...new Set(g.map(x=>x.owner))].join('、')||'—');el(m,'span',`${j.received||'历史记录'} · ${g.length} 轮`+(g.filter(x=>(x.categories||[]).length).length?` · 异常 ${g.filter(x=>(x.categories||[]).length).length} 轮`:''));
      b.onclick=()=>{auditAction('job',j.id);focusTasks=id;render()};
    }
    renderTaskDetail(view,groups.get(focusTasks)[0],groups.get(focusTasks));
    return;
  }
}
function bindFilters(){
  const sender=$('sender');
  const people=[...new Set(intakes.concat(jobs).map(j=>j.owner).filter(Boolean))].sort();
  for(const p of people)sender.add(new Option(p,p));
  const counts=new Map();for(const x of issues)for(const c of x.categories||[])counts.set(c,(counts.get(c)||0)+1);
  for(const [c,n] of [...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'zh'))) $('issueKind').add(new Option(`${c}（${n}）`,c));
}
for(const tab of TABS)$('t-'+tab).onclick=()=>switchTab(tab);
let timer;for(const k of ['disp','sender','issueKind','q','start','end'])$(k).addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(render,150)});
for(const k of ['disp','sender','issueKind','start','end'])$(k).addEventListener('change',()=>auditAction(k));
let searchPending;
function recordSearch(){if(searchPending){clearTimeout(searchPending);searchPending=null;auditAction('q')}}
$('q').addEventListener('input',()=>{clearTimeout(searchPending);searchPending=setTimeout(recordSearch,150)});
$('q').addEventListener('change',recordSearch);
window.addEventListener('pagehide',recordSearch);
$('bad').onclick=()=>{auditAction('bad');bad=!bad;render()};
for(const id of ['logKind','logLevel','logJob'])$(id).onchange=()=>{auditAction(id);render()};
$('logJob').oninput=render;
$('exportLogs').onclick=async()=>{
  const data={start:$('start').value,end:$('end').value,job:$('logJob').value.trim(),level:$('logLevel').value};
  const status=$('exportStatus');
  if(data.start&&data.end&&data.start>data.end){status.textContent='结束日期不能早于开始日期';return}
  if(data.job&&!/^#?[1-9][0-9]{0,17}$/.test(data.job)){status.textContent='请输入有效的任务编号';return}
  $('exportLogs').disabled=true;status.textContent='正在整理两类日志…';auditAction('exportLogs');
  try{
    const rows=await consoleRequest('export',data);
    if(!Array.isArray(rows))throw new Error();
    const a=document.createElement('a'),url=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:'application/json'}));
    a.href=url;a.download='CodePost-diagnostics.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
    auditAction('exportReady');status.textContent=`已请求下载 ${rows.length} 条诊断记录（两类日志，仅按日期、任务编号和级别筛选）`;
  }catch{auditAction('exportError');status.textContent='导出失败，请从飞笺重新打开控制台。'}
  finally{$('exportLogs').disabled=false}
};
$('reset').onclick=()=>{auditAction('reset');$('logLevel').value=$('logJob').value='';for(const k of ['disp','sender','issueKind','q','start','end'])$(k).value='';bad=false;render()};
if(!full){
  $('nav').parentElement.hidden=true;$('filters').hidden=true;$('grid').hidden=true;$('homeStats').hidden=true;$('statsView').hidden=false;
  $('pageTitle').textContent='统计分析';
  $('scope').textContent='后台摘要 · 只读快照（完整控制台已打开时，按 F5 更新）';
  renderStats($('statsView'));
  const logs=$('logs');logs.hidden=false;logs.replaceChildren();el(logs,'h3','最近收件预览');
  const box=el(logs,'div','','');
  for(const i of intakes.slice(0,30)){const row=el(box,'div','','preview-row');el(row,'time',i.stamp||'—');el(row,'span',`#流水 ${i.id} · ${i.owner||''} · ${i.subject||'（无主题）'} · ${i.disposition||''}`)}
  if(!intakes.length)el(logs,'div','暂无收件流水','empty-small');
}else{
  refreshQueue();bindInbox();bindFilters();render();auditAction(mode);
}
</script></body></html>"""
