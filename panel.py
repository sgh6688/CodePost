PAGE = r"""<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><link rel="icon" href="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAACgAAAAoCAYAAACM/rhtAAAKUklEQVR4nLWZCZBUxRnHf93vvblnGJCjpDyDSgSjVRrEHKjRiEQKo1WAGq0kBrHUlElpUUSF8kiMR1LRUDFVYqKI8V4IXkhEEGKVVzwhwC63wLKwsPfs7MzOe6871f2GhYXFI65f1Vfzat5097//39k9gh7RAoQ2T7nLZo1wPH4GTNBKjRSQBQT9K1pDQQhZJySLVcj8tqd/v636zqxlsYhe4O64Qw7aUJmthbhJuG6eMESrMJqqP+DpA7ZpnwXCcUA66DBo0lrPafM33UtNTbgPk4A7JNylB/zklrzU1IhY4nzdXSJCZqYTkn4SIaK9hlrgCh1RhFYWrpCOTKTQ5a7XUmHl0vqaB8p2DFOmOOwZJQYOLS4VidQPdHexghYewkzXfyLQKC0QQpP1QtoqLk7kUREP2kAnEImUp7pLS9saUxMZuk5LQ2d+cOFWA051dVa0Jqa1FlopvrLq/Z8CRUdFcvNpWxkU78YPIi/USld/ow2nnip1+jKeHJ8fWviNwSYGXPbr4wicNUKIJFoZk/Z3MOBKRVMxzv3f38B5R7dw1vNjGRD3LaOHijbm1lrrLimD0ZKKniYdN00YarQW1iX6UT0R0lT0+MXoemaeW8dzG4bZpSSHG6OF+YF03IwKmG58dSJhYHgWNnD6UTxHsbcY45IRjTxy4RoqhQQrduRJOAEq1NVE0pcYkIGx+URXKX2iIBA9UabMKP3VwUlNc5fLuOGtPDlxDY4rWLM7S11zgrRnAlciMUaLojmKkR4ROgyEVvpEV6AzGEcNQxFUfNxEPMpN+wb1HviFxBWa9rLDqIFFFlyyhpQn0H6B5duOpNipKMtOQiUQUhLzXGKug+s4SCnsckopYdYWkBEDJv1S6yAgOXSI1dba9QRdXZZOJxZDel5PAvsigB0JXb5kSDJgxZVrGDGgmbAUIIeNo+nomXTHj+Kj2g18vHE7tdt3sXFnIzv3ttJSKOJ3V+xamXTSArYgB0y8PnIGITnl+ukM/OaxNL63mpZ1tbRv2kK5qRkVBBaoASwMAovTODS9RAqNH0o8V/L61I85Y1g9oXcy8qQbEMMn0dFZpubFJUy9+AKy2YwdE4SKnU0t7NjTaj8/2ridBSvfZ09bhwXp2oWEQFcqrJrzV8beOYsTppxDd9s5+IUuC7J57Tpa1tZSrG+gUui0IJ14DOm6UQrWUVSGysFXgn9OeIczjg0Jhs7AHfFzAjeDi+Zvz73AjGumse7eP3LvjGsJgpBUIs6xwwZbXflJHQ17W+jsKkXFWClEbsK1UVGWktCv4CaSnHnXbWSOGY6qgJuMip3fpSnW77TMNv93Le2bt9Ld0mqDyo174MXo7Krw1MUbuGLi6QTDb8bNHhf5sgoQ0qV+914eeWIhV06+iJHfOMa+293SzrPL32Xeq2+yepPpFSITG3+0hs1dOL1qKFsOCUol0sOHM/Z3t+FlMwRlhZCRQzsxkB6oAMpN7bRt2ETz6jW01a2nbccu/nBJmhuvnkyQOxfDLTqslvJD09eGHbt5aOFSFr35AfWNzcTiHulE3L4LezKJQOTGT9vvSQax6+AXOhk0ejRj7pwJwnQaUQ6yQWIGC4H0BE48ip9Se4i7ewfPf3s4UsSQtrRZs/QCpZQmCEP8IGDM9NupXb+VTD5nI1kpheojAGVUC6uqNcr3cTNpmlatYtWcuRZIFBUGjGmPpGVUBxq/U1EpKOKeQ+n443iyEMNBoQ2wPpogM78B88hLK6jduI0hQwdhLOn7AWFo6rY+RGUfpQbt+8RyWRreWEndY8/iZSXa0niAGLDSgJWYopDoVrxY1GwPTALGFLLe7JlAkoLm9gIPPP0KyVSc7opvA+GzSqVZmb7U5EYDcnPNAjbXvEYs76DMLg+TBl0pKSnB4x19vzdsGAv86ZnF1Dc0kvA8dBgR8lkqMTs4jOowxEunqXt0HvWvvkUyJ20i3meuA8Xwm5HwVgneLdOLReN7hr1PG/bw8IJ/2SgNgyBiSX22mr6Gw6r5kTFlpcK6JctZv7GJQmfJ+o3nCfsZbbTaG5saLGBeB3T35AajEXt3z1tIa2uUgE1QfObaVTXhQ59iwtMEQ0cH7mmn406azNYtu9nuCHLZFEMH5xg8KEcqGZXCMIyYSgjBZh8WdcLlWfCVwpOSj9dv5anFK8lmUgSBvx/954h7WKcyAAsFnDO/i3vRpRAEtoSZXbW1FmhtLbA1sZeBuRRHDskzaGCGZCxy6VwINZ1wbhKGVF3ijrnP0l3uJh7zbD/4ReUggNVjlwHXWcAZdz7uBRdB2ZxfNNpxjW3xUp49U/nFIg17fTbuaiUej3HEoIwFOzSfJnAkj7YrZh0hWPaf1by68j3LnvW9L3FEdCM/238MNI6rS0W8H07EO28COvARyVRkja4iunEXQcMOCnW1PHXzVYw++SQ2F0psK/ps6iizs6WZtrY2wmSCZQPzTBrocf/DT9v8vu8M8mX6zYjBfedV40gaYlN+ivuds9Ete9HNzYQ7t6O2bUHt3onsaKejqYUJZ49h6thT7CSjc7Fek1ZM4nVd1jUVmH3PPN78pJZ0KvGl2asCrAZJdVPu984B16Uy/2HU7gZ0azO6u2yqIpiS5MZsjb7rpml2iGmXbKNp96eIu46tFq+/9SGzHnyMj+q2kMxmbcrqtdAXBmhra/UiwnUJ3n8H3dZiS5UwzarjIhIpO7FJxu1tHVwx6TzOHH0CoYlQx6RS2/3iug67mlqZ9efHmffC67Yzz+ayhMFBVejLAOzVeFYqoLshlY72as2vTHthGfTDkFQywexrL+8ZEoShzWtG5r+4jNlz5lO/s5FsPhsx7FdTyv8L8JA0YwKlxxz7xXEkHa0dXHfVjxk14hjrZzHPNlXUbd3BzD/+nZeXv00smSCXz1rg/SGRiT/HL0wVqFQq5PM5brlmKn4QWnBBGPLAvIXcM/cZ2jsK1pxKq6/M2gErGxOHRSFkulqv+gwxw16xtcCvbriKY4cPs9+9/fFaZtw3l3feX00ilyGbTVejtF/E1katw06ROPVHHwjpno626f2QJk5a9nzyuQzbVjxDJQj47UNP8Jd/LML3wwiYuabrh7P0AaIQjrkf+sgF/TJwhq3efRAoHEFQKnP37Tfy7idruW72A2zY+CmpfM6Wrf4z54GitTWbCl8SyW9NOAqt1yJExt6LHHB5ZB5M5B4xIMu4MadSs+Tf9ruMLfgmCPTXc/EqpEapTlx3lJ09cfL4WTIWv1tXyj5SeH0NKxVLpNIp2+6bxrXfce0TpSsilogpv/vW8rql91UvMPeIxB5vsXBj47Vf8U3wHHwNF11LmB6Nr0m0ceNAeDFPB/5r5dr8RKZEPERAzjorkWhLLxJu7ELTINh2Jbpl7bcr4MNI1LlK6QhpjgH+knK6dTIfflgyL/extK+fcRIjz78VuAkpB0WNxGEa2v4SYU6AtotqQusHy+vfuPcA5+51Idhz9R8/adzxCO9qlJ4ghB6J/nr+hkBQ0Ig6gXyFQMwvb1m2/aD/AfgfPvUjTXNY5toAAAAASUVORK5CYII=">
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#152d47;font:14px/1.65 'Microsoft YaHei','PingFang SC',sans-serif}
header{background:#102d4c;color:white;display:flex;align-items:center;padding:15px 4%;gap:14px;flex-wrap:wrap}
header b{font-size:21px}header span{margin-left:auto;color:#d1e2f4;font-size:13px}
header .slogan{margin-left:0;color:#e2effb;font-size:14px;white-space:nowrap}
button,input,select{font:inherit;color:inherit;border:1px solid #d5e0ed;border-radius:6px;padding:7px 11px;background:white;min-width:0;max-width:100%}
button{cursor:pointer}button:hover{background:#e9f3ff;color:#105ab8}button.active,header button{color:white;background:#1367d2;border-color:#1367d2}
main{margin:20px auto;width:92%;max-width:1580px}
#cards{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin-bottom:16px}
#cards div{background:white;border:1px solid #dce5ef;border-left:4px solid #2373d7;border-radius:9px;padding:10px 16px;color:#496582}
#cards div:nth-child(2){border-left-color:#0aa3a3}#cards div:nth-child(3){border-left-color:#059e82}#cards div:nth-child(4){border-left-color:#ed8428}#cards div:nth-child(5){border-left-color:#8a63d2}#cards div:nth-child(6){border-left-color:#c8403a}
#cards b{display:block;font-size:24px;color:#112e4b}
#cards small{font-size:12px;color:#59718a}
.panel{background:white;border:1px solid #dce5ef;border-radius:9px;padding:14px 16px;margin-bottom:14px;overflow-wrap:anywhere}
.panel h3{margin:0 0 8px;font-size:15px;color:#173a5c}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.bar{display:grid;grid-template-columns:150px 1fr 46px;gap:8px;align-items:center;margin:4px 0;font-size:13px}
.bar i{display:block;height:12px;border-radius:3px;background:#2373d7;min-width:2px}
.bar .track{background:#eef4fb;border-radius:3px;height:12px;overflow:hidden}
.bar em{font-style:normal;text-align:right;color:#426079}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #e6edf5}th{color:#59718a;font-weight:600}
nav,#filters{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}#q{flex:1;min-width:160px}
#grid{display:grid;grid-template-columns:minmax(250px,27%) minmax(0,1fr);gap:14px}
aside{background:white;border:1px solid #dce5ef;border-radius:9px;padding:7px;overflow:auto;max-height:73vh}
aside button{display:block;width:100%;text-align:left;border:0;border-bottom:1px solid #e6edf5;border-radius:3px;padding:10px;overflow-wrap:anywhere}
aside .pick{background:#e8f2ff;color:#0e579f;box-shadow:inset 3px 0 #1672e6}
aside small,small{display:block;font-size:13px;color:#59718a}
#detail,#logs{background:white;border:1px solid #dce5ef;border-radius:9px;padding:16px;overflow-wrap:anywhere}
#logs{margin-top:14px}
#detail h2{font-size:18px;margin:0 0 5px}
section.detail{border-top:1px solid #e4ebf2;margin:14px 0;padding-top:12px}
pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;padding:11px 14px;margin:7px 0 12px;background:#edf5ff;border-radius:6px}
pre.answer{background:#eff9f6}
.meta{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:4px 16px;font-size:13px;color:#34506a;margin:6px 0}
.tag{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;background:#e8f2ff;color:#0e579f;margin-right:5px}
.tag.blocked{background:#fff0e8;color:#b24316}.tag.limited{background:#f3ffef;color:#176b2c}.tag.task{background:#e8f2ff;color:#0e579f}
.warn{color:#b24316}.ok{color:#007963}
.event{display:grid;grid-template-columns:175px 1fr;gap:8px;padding:3px 0;border-bottom:1px dashed #e6edf5;font-size:13px}
footer{font-size:13px;color:#59718a;margin:12px 0}
dialog{width:min(900px,94vw);max-height:88vh;border:none;border-radius:12px;color:inherit;padding:0 20px 14px;overflow-wrap:anywhere}
dialog::backdrop{background:#102d4c77}dialog h2{position:sticky;top:0;background:white;padding:14px 0;display:flex;align-items:center;justify-content:space-between}
.legend{font-size:12px;color:#59718a;margin:2px 0 8px}.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin:0 4px 0 10px}
@media(max-width:900px){#cards{grid-template-columns:repeat(2,1fr)}.charts{grid-template-columns:1fr}#grid{grid-template-columns:1fr}}
</style>
<header><img width="36" height="36" alt="信使燕" src="data:image/png;base64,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"><b>CodePost 飞笺</b><span class="slogan">很惭愧，只做了一点微小的工作</span><span id="stamp"></span></header>
<main>
<div id="scope" style="color:#426181;margin-bottom:12px"></div>
<section id="dash" class="panel" hidden>
  <div id="scopeSwitch"></div>
  <div id="cards"></div>
  <div id="trendBox"></div>
  <div id="panels" class="charts"></div>
</section>
<nav id="nav"><button id="t-flow">收件流水</button><button id="t-tasks">会话任务</button><button id="t-diag">运行与诊断</button><button id="t-config">配置变更</button></nav>
<div id="filters">
  <select id="disp" aria-label="处置结果"><option value="">全部处置</option><option>已建任务</option><option>安全拦截</option><option>限流</option></select>
  <select id="sender" aria-label="发件人"><option value="">全部发件人</option></select>
  <input aria-label="开始日期" type="date" id="start"><input aria-label="结束日期" type="date" id="end">
  <input type="search" autocomplete="off" id="q" aria-label="搜索" placeholder="搜索主题、发件人、正文、规则编号或 #编号">
  <button id="bad">仅看异常</button><button id="reset">重置筛选</button>
</div>
<div id="grid"><aside id="list"></aside><article id="detail"></article></div>
<div id="logs" hidden></div>
<footer>收件流水含敏感问答与安全命中片段，仅限本机授权人员查阅，请勿转发本文件。后台摘要为最近 100 条预览；收件流水分页最多 2,000 条/页。时间为本机时间，SMTP 接收不代表对方已读。</footer>
</main>
<dialog id="original" aria-labelledby="heading"></dialog>
<script type=application/json id=data>@@DATA@@</script><script>
'use strict';
const $=id=>document.getElementById(id);
const DATA=JSON.parse($('data').textContent);
const {full,page_kind,stats,ops,changes,stamp,more,older,newer}=DATA;
const intakes=DATA.intakes||[],jobs=DATA.jobs||[],events=DATA.events||[],ievents=DATA.intake_events||[];
const el=(parent,tag,text,cl='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cl;parent.appendChild(n);return n};
$('stamp').textContent='快照更新 '+stamp;
const SCOPE={today:'今日','7d':'近 7 天','30d':'近 30 天',all:'全部'};
const SCOPE_ORDER=['today','7d','30d','all'];
let scope='all';
const msText=ms=>ms==null?'—':ms<1000?Math.round(ms)+' 毫秒':ms<60000?(ms/1000).toFixed(1)+' 秒':(ms/60000).toFixed(1)+' 分钟';
const svgEl=(tag,attrs={})=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,String(v));return n};
function bars(parent,title,items,opts={}){
  const box=el(parent,'div','','panel');el(box,'h3',title);
  if(!items.length){el(box,'small','暂无数据');return box}
  const max=Math.max(...items.map(x=>x.n),1), color=opts.color||'#2373d7';
  for(const it of items){
    const row=el(box,'div','','bar');el(row,'span',it.label);
    const track=el(row,'div','','track');const fill=el(track,'i');fill.style.width=Math.max(2,it.n/max*100)+'%';fill.style.background=it.color||color;
    el(row,'em',String(it.n));
  }
  return box;
}
function renderTrend(){
  const box=$('trendBox');box.replaceChildren();
  const panel=el(box,'div','','panel');el(panel,'h3','按天趋势（近 30 天）');
  const leg=el(panel,'div','','legend');for(const [name,c] of [['收件','#9db8d6'],['已回复','#2373d7'],['安全拦截','#ed8428'],['限流','#059e82']]){const i=el(leg,'i');i.style.background=c;leg.append(name)}
  const daily=(stats.daily||[]).slice(-30);if(!daily.length){el(panel,'small','暂无数据');return}
  const max=Math.max(...daily.map(d=>d.total),1), W=660,H=150,pad=8,gw=(W-pad*2)/daily.length;
  const svg=svgEl('svg',{viewBox:`0 0 ${W} ${H+18}`,width:'100%',height:'190'});
  daily.forEach((d,idx)=>{
    const x=pad+idx*gw;
    [['total',d.total,'#9db8d6'],['replied',d.replied,'#2373d7'],['blocked',d.blocked,'#ed8428'],['limited',d.limited,'#059e82']].forEach(([k,v,c],bi)=>{
      const h=Math.max(0,v/max*(H-10));const r=svgEl('rect',{x:x+bi*gw/5+1,y:H-h,width:Math.max(1,gw/5-2),height:h,fill:c});svg.appendChild(r);
    });
    if(idx===0||idx===daily.length-1||(idx%7===0&&daily.length-1-idx>=4)){const t=svgEl('text',{x:x,y:H+14,'font-size':10,fill:'#59718a'});t.textContent=d.d.slice(5);svg.appendChild(t)}
  });
  panel.appendChild(svg);
}
function renderDash(){
  const switchBox=$('scopeSwitch');switchBox.replaceChildren();switchBox.className='';
  for(const k of SCOPE_ORDER){const b=el(switchBox,'button',SCOPE[k]);b.style.marginRight='6px';b.className=scope===k?'active':'';b.onclick=()=>{scope=k;renderDash()}}
  const s=(stats.scopes||{})[scope]||{}, cards=$('cards');cards.replaceChildren();
  for(const [label,val,sub] of [['收件',s.total??0,''],['已建任务',s.tasks??0,'不含安全拦截'],['已回复',s.replied??0,'成功率 '+(s.reply_rate??0)+'%'],['安全拦截',s.blocked??0,'占比 '+(s.blocked_rate??0)+'%'],['限流',s.limited??0,''],['异常 / 待核实',s.abnormal??0,'平均耗时 '+msText(s.avg_ms)]]){
    const d=el(cards,'div');el(d,'small',label);el(d,'b',String(val));if(sub)el(d,'small',sub);
  }
  renderTrend();
  const panels=$('panels');panels.replaceChildren();
  bars(panels,'处置结果分布',(s.by_disposition||[]).map(x=>({label:x.name,n:x.n,color:x.name==='安全拦截'?'#ed8428':x.name==='限流'?'#059e82':'#2373d7'})));
  bars(panels,'安全拦截排行',(s.by_security||[]).map(x=>({label:x.code+'（'+x.category+'）',n:x.n,color:'#ed8428'})));
  bars(panels,'异常原因分布',(s.by_error||[]).map(x=>({label:x.name,n:x.n,color:'#c8403a'})));
  bars(panels,'响应耗时分布',['<30 秒','30 秒–2 分','2–10 分','>10 分'].map((label,i)=>({label,n:(s.dur_buckets||[])[i]||0,color:'#8a63d2'})));
  const box=el(panels,'div','','panel');el(box,'h3','发件人 Top 10');
  const tops=s.top_senders||[];if(!tops.length)el(box,'small','暂无数据');else{
    const table=el(box,'table');const hr=el(table,'tr');for(const h of ['发件人','收件','已回复','拦截','平均耗时'])el(hr,'th',h);
    for(const r of tops){const tr=el(table,'tr');for(const v of [r.owner,r.total,r.replied,r.blocked,msText(r.avg_ms)])el(tr,'td',String(v))}
  }
}
function repliedIntake(i){return (i.disposition==='限流'&&i.reply==='SMTP已接收')||(i.disposition!=='限流'&&i.delivery==='SMTP已接收')}
function intakeBad(i){
  if(i.disposition==='限流')return !(i.reply==='SMTP已接收');
  return ['处理失败','处理未知','未提交','已撤销'].includes(i.state)||['投递失败','投递未知'].includes(i.delivery);
}
function replyText(i){
  if(i.disposition==='限流')return i.reply==='SMTP已接收'?'是':i.reply==='未知'?'不确定':'否';
  return i.delivery==='SMTP已接收'?'是':i.delivery==='投递未知'?'不确定':'否';
}
function why(i){
  const p=[];
  if(i.disposition==='安全拦截')p.push('命中安全策略 '+i.code);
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
function eventList(parent,title,list,timeKey='stamp',textFn=null){
  el(parent,'b',title);
  if(!list.length){el(parent,'small','暂无记录');return}
  for(const e of list)el(parent,'div',(textFn?textFn(e):`${e[timeKey]}    ${e.stage}`),'event');
}
function renderIntakeDetail(parent,i){
  el(parent,'h2',i.subject||'（无主题）');
  const tag=el(parent,'span','','tag '+(i.disposition==='安全拦截'?'blocked':i.disposition==='限流'?'limited':'task'));tag.textContent='#流水 '+i.id+' · '+(i.disposition||'处理中');
  parent.appendChild(tag);
  const meta=el(parent,'div','','meta');
  for(const [k,v] of [
    ['收件时刻',i.stamp],['发件人',i.owner],['通道收件人',i.account],['Message-ID',i.mid],['IMAP UID',i.uid??'—'],
    ['邮箱世代',i.box||'—'],['处置结果',i.disposition||'—'],['规则编号',i.code||'—'],['命中片段',i.detail||'—'],
    ['是否回复',replyText(i)],['投递状态',i.disposition==='限流'?(i.reply||'—'):(i.delivery||'—')],['投递次数',i.attempt??0],
    ['关联任务',i.job?('#'+i.job):'—'],['会话',i.sid||'—'],['回复 Message-ID',i.rid||'—'],['回复时间',i.replied||'—']
  ])el(meta,'span',k+'：'+v);
  const bad=why(i);if(bad)el(parent,'small','问题原因：'+bad,'warn');
  el(parent,'h3','正文');el(parent,'pre',i.question||'（未提取或未留存正文）');
  el(parent,'h3','回复详情');el(parent,'pre',i.answer||'（暂无回复内容）','answer');
  for(const a of (i.attachments||[])){
    const row=el(parent,'div','','event');
    el(row,'small',`${a.direction==='received'?'来信附件':'已发送附件'} · ${a.filename} · ${a.size} 字节 · ${a.content_type||'未知类型'} · SHA-256 ${a.sha256} · ${a.available?'文件可查看':'文件已迁移或清除'}`);
  }
  if(i.job){
    const d=el(parent,'details');d.open=true;el(d,'summary','处理轨迹与邮件标识');
    eventList(d,'任务状态轨迹',events.filter(e=>e.job===i.job).slice().reverse());
    el(d,'small',`来信 ${i.mid} ｜ 回信 ${i.rid||'—'} ｜ 任务 #${i.job}`);
  }
  const ie=ievents.filter(e=>e.intake===i.id).slice().reverse();
  const d2=el(parent,'details');d2.open=true;el(d2,'summary','收件流水事件');eventList(d2,'', ie);
}
function renderTaskDetail(parent,j,group){
  const head=el(parent,'div');el(head,'h2',j.subject||'（无主题）');
  el(parent,'small',`${j.owner} → ${j.account} · ${j.sid||'未建立会话'} · 本页 ${group.length} 轮`);
  for(const m of group.slice().reverse()){
    const s=el(parent,'section','','detail');
    el(s,'b',`#${m.id}   ${m.received||'时间未记录'}   ·   ${m.state} / ${m.delivery}`,['处理失败','处理未知'].includes(m.state)||['投递失败','投递未知'].includes(m.delivery)?'warn':'ok');
    el(s,'small',`处理状态：${m.state} · 投递：${m.delivery} · 是否回复：${m.delivery==='SMTP已接收'?'是':m.delivery==='投递未知'?'不确定':'否'} · 失败次数 ${m.attempt}`);
    el(s,'pre',m.question||'未提取或未留存正文');
    el(s,'small','回复详情 · '+m.subject);el(s,'pre',m.answer||'暂无可显示的回复','answer');
    for(const a of (m.attachments||[])){const row=el(s,'div','','event');el(row,'small',`${a.direction==='received'?'来信附件':'已发送附件'} · ${a.filename} · ${a.size} 字节 · ${a.content_type||'未知类型'} · SHA-256 ${a.sha256} · ${a.available?'文件可查看':'文件已迁移或清除'}`)}
    if(m.retryable)el(s,'small','此任务可重投：请在 CodePost 飞笺桌面的失败件列表中核对后重投，重投不会重新调用模型。');
    const d=el(s,'details');el(d,'summary','查看处理轨迹与邮件标识');
    for(const e of events.filter(e=>e.job===m.id).slice().reverse())el(d,'div',`${e.stamp}    ${e.stage}    失败次数 ${e.attempt}`,'event');
    el(d,'small',`来信 ${m.mid} ｜ 回信 ${m.rid} ｜ 上一封 ${m.parent||'无'}`);
  }
}
let mode = page_kind==='tasks' ? 'tasks' : 'flow';
let focusKey='',bad=false;
function matches(s,q){return String(s??'').toLowerCase().includes(q)}
const dateOk=t=>(!$('start').value||t&&String(t).slice(0,10)>=$('start').value)&&(!$('end').value||t&&String(t).slice(0,10)<=$('end').value);
function activeTab(){
  for(const k of ['flow','tasks','diag','config'])$('t-'+k).className=k===mode?'active':'';
  $('grid').hidden=mode!=='flow'&&mode!=='tasks';
  $('logs').hidden=!(mode==='diag'||mode==='config'||mode==='flow-recent');
  $('filters').hidden=mode==='diag'||mode==='config';
  $('disp').hidden=mode!=='flow';
}
function renderLogs(list,prefixFn){
  const logs=$('logs');logs.replaceChildren();const q=$('q').value.trim().toLowerCase();
  for(const e of list){const msg=prefixFn(e);if(!dateOk(e.stamp)||(bad&&e.level==='INFO')||(q&&!matches(msg,q)))continue;const a=el(logs,'div','','event');el(a,'small',e.stamp);el(a,'div',msg,e.level&&e.level!=='INFO'?'warn':'')}
  if(!logs.children.length)logs.textContent='无匹配记录';
}
function render(){
  const query=$('q').value.trim().toLowerCase(),who=$('sender').value,dispV=$('disp').value;
  activeTab();
  if(mode==='diag'){renderLogs(ops,e=>`${e.level}  ${e.area} · ${e.detail}`);return}
  if(mode==='config'){renderLogs(changes,e=>e.detail);return}
  const list=$('list'),view=$('detail');list.replaceChildren();view.replaceChildren();
  if(mode==='flow'){
    const items=intakes.filter(i=>dateOk(i.stamp)&&(!who||i.owner===who)&&(!dispV||i.disposition===dispV)&&(!bad||intakeBad(i))&&( !query || [`#${i.id}`,i.subject,i.owner,i.question,i.answer,i.code,i.detail,i.mid,i.rid,i.sid].some(v=>matches(v,query)) ));
    if(!items.length){view.textContent='本页暂无匹配的收件流水。请更换筛选或重置。';return}
    if(!list.querySelector('.pick'))focusKey=String(items[0].id);
    for(const i of items){const b=el(list,'button','',String(i.id)===focusKey?'pick':'');el(b,'b',i.subject||'（无主题）');el(b,'small',`${i.stamp||''} · ${i.owner} · ${i.disposition||'处理中'}`);const t=el(b,'span','','tag '+(i.disposition==='安全拦截'?'blocked':i.disposition==='限流'?'limited':'task'));t.textContent=i.disposition||'';b.onclick=()=>{focusKey=String(i.id);render()}}
    const pick=items.find(x=>String(x.id)===focusKey)||items[0];renderIntakeDetail(view,pick);
    return;
  }
  if(mode==='tasks'){
    const allowed=jobs.filter(j=>dateOk(j.received)&&(!who||j.owner===who)&&(!bad||['处理失败','处理未知'].includes(j.state)||['投递失败','投递未知'].includes(j.delivery)||(j.delivery==='待投递'&&j.attempt>0))&&(!query||[j.subject,j.owner,j.question,j.answer,j.sid,j.mid,j.rid,String(j.id)].some(v=>matches(v,query))||(/^#\d+$/.test(query)&&query==='#'+j.id)));
    const groups=new Map();for(const j of allowed){const key=JSON.stringify([j.account,j.owner,j.sid||j.id]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(j)}
    if(!groups.has(focusKey))focusKey=groups.keys().next().value||'';
    if(!groups.size){view.textContent='本页暂无匹配的会话任务。请更换筛选或重置。';return}
    for(const [id,g] of groups){const j=g[0];const b=el(list,'button','',id===focusKey?'pick':'');el(b,'b',g[g.length-1].subject);el(b,'small',`${j.owner}`);el(b,'small',`${j.received||'历史记录'} · ${g.length} 轮`);b.onclick=()=>{focusKey=id;render()}}
    renderTaskDetail(view,groups.get(focusKey)[0],groups.get(focusKey));
    return;
  }
}
function bindFilters(){
  const sender=$('sender');for(const p of [...new Set((mode==='tasks'?jobs:intakes).map(j=>j.owner))].sort())sender.add(new Option(p,p));
}
$('t-flow').onclick=()=>{location.href='records.html'};
$('t-tasks').onclick=()=>{location.href='tasks.html'};
$('t-diag').onclick=()=>{mode='diag';bad=false;render()};
$('t-config').onclick=()=>{mode='config';bad=false;render()};
let timer;for(const k of ['disp','sender','q','start','end'])$(k).addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(render,150)});
$('bad').onclick=()=>{bad=!bad;$('bad').className=bad?'active':'';render()};
$('reset').onclick=()=>{for(const k of ['disp','sender','q','start','end'])$(k).value='';bad=false;$('bad').className='';render()};
const scopeLine=$('scope');
scopeLine.textContent=full?`本页 ${page_kind==='records'?intakes.length+' 条收件流水':jobs.length+' 条任务'} · 统计与面板基于完整快照计算 · `:'后台摘要只读快照，重新打开控制台获取最新记录 · ';
if(full){for(const [url,label] of [[newer,'← 较新'],[older,'更早 →']]){if(url){const a=el(scopeLine,'a',label);a.href=url;a.style.margin='0 8px'}}}
if(!full){
  $('nav').hidden=true;$('filters').hidden=true;$('grid').hidden=true;$('dash').hidden=false;renderDash();
  $('logs').hidden=false;$('logs').replaceChildren();el($('logs'),'h3','最近收件预览');
  for(const i of intakes.slice(0,30)){const row=el($('logs'),'div','','event');el(row,'small',`${i.stamp||''} · #流水 ${i.id}`);el(row,'div',`${i.owner} · ${i.subject} · ${i.disposition||''}`)}
  if(!intakes.length)el($('logs'),'small','暂无收件流水');
}else{
  $('dash').hidden=false;renderDash();
  $('filters').style.display='flex';
  bindFilters();
  render();
}
</script></html>"""
