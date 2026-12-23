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
#liveQueue>.filter-row,#liveQueue>.filter-row>label{align-items:center}
#liveQueue>.filter-row>label{display:inline-flex;gap:8px}
.filter-field{display:flex;flex-direction:column;gap:6px;font-size:12px;color:var(--muted);min-width:138px}
.filter-row>*,.filter-row select{max-width:100%;min-width:0}
.filter-row select,.filter-field input[type=date],#logJob,#q{height:38px}
.filter-row select{appearance:none;cursor:pointer;padding-right:34px!important;background-image:linear-gradient(45deg,transparent 50%,#446487 50%),linear-gradient(135deg,#446487 50%,transparent 50%)!important;background-position:right 18px center,right 12px center!important;background-size:6px 6px!important;background-repeat:no-repeat!important}
.filter-row select:hover{border-color:#7fb0ea}
.filter-row select:focus-visible{outline:3px solid #b4d6fc;border-color:#2769ac}
@media(forced-colors:active){.filter-row select{appearance:auto;background-image:none!important}}
.filter-row select,.filter-field input[type=date],#logJob{border:1px solid #d5e1ee;border-radius:8px;padding:8px 10px;background:#fff;color:#1a3653;font-size:13px;font-family:inherit}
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
#privacy{line-height:20px;white-space:nowrap}
.masked .shell>:not(#shield):not(#sync):not(#liveQueue){display:none!important}
.masked #queueItems button,.masked #queueItems a{display:none!important}
.masked .shell{margin-top:0!important}
.chat-tools,.detail-head,.item-head{display:flex;gap:9px;flex-wrap:wrap;overflow-wrap:anywhere}
.chat-tools{margin:12px 0}
.detail .question{background:#edf5ff;margin-left:5%;border-radius:14px 14px 2px 14px}
.answer{white-space:pre-wrap;overflow-wrap:anywhere;border:1px solid var(--line);padding:16px;margin:9px 5% 16px 0;border-radius:14px 14px 14px 2px;background:#f2faf6}
.answer pre{font:13px/1.6 monospace;background:#142f47;color:#f4f7fb}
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
#inboxFilters input{height:38px;border:1px solid #d5e1ee;border-radius:9px;padding:8px 10px;color:#1a3653;font:inherit;font-size:14px;max-width:100%;min-width:0}
#inboxList .preview-row{grid-template-columns:20px minmax(0,1fr) auto;align-items:center;overflow-wrap:anywhere;padding:14px 0}
#inboxList label{display:block;font-weight:600;font-size:15px;cursor:pointer}
#inboxList .mail-meta{display:flex;flex-wrap:wrap;gap:4px 20px;margin-top:6px;color:var(--muted)}
#inboxList pre{grid-column:2/-1;white-space:pre-wrap;overflow-wrap:anywhere;overflow:auto;max-height:45vh;margin:0;padding:14px;background:#f5f8fc;border-radius:10px}
@media(max-width:640px){#inboxList .preview-row{gap:8px}#inboxList pre{grid-column:1/-1}}
#manualInbox button:disabled{opacity:.55;cursor:default}
.preview-row time{color:var(--muted);font-variant-numeric:tabular-nums}
@media(max-width:1000px){#grid{grid-template-columns:1fr}aside.list{max-height:320px}.stats-cards{grid-template-columns:repeat(2,1fr)}.charts{grid-template-columns:1fr}.shell{padding:18px}.topbar{padding:14px 18px}.tabs{padding:10px 18px}}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(210px,100%),1fr));gap:14px;margin-bottom:18px}
.tiles .panel,.tiles .btn{min-width:0;text-align:left;white-space:normal;overflow-wrap:anywhere}
.tiles .btn{padding:14px;font-size:16px}
#sync{overflow-wrap:anywhere;color:var(--muted)}
#workbench .item{display:block;width:100%;text-align:left;background:white;border:1px solid var(--line);border-radius:10px;padding:12px;cursor:pointer;margin:7px 0;color:var(--ink);overflow-wrap:anywhere}
#detail,section[data-ref]{scroll-margin-top:150px;min-width:0}
.recovery{background:#edf6ff;border-left:3px solid #2775bf;border-radius:9px;padding:10px 14px;margin:12px 0;display:flex;align-items:center;flex-wrap:wrap;gap:6px 12px;overflow-wrap:anywhere;color:#164e80;font-size:13px}
.recovery .btn{margin-left:auto}.incident .brief{margin:8px 0;line-height:1.65;overflow-wrap:anywhere}
.incident details,.mail-ids{margin:10px 0;color:#466076;font-size:13px}.incident summary,.mail-ids summary{cursor:pointer;font-weight:600}
.incident .comment{min-height:38px;height:42px}.incident .filter-row{gap:6px;flex-wrap:wrap}
#detail .meta{grid-template-columns:repeat(auto-fit,minmax(min(145px,100%),1fr));gap:9px 14px;margin:10px 0}
.incident .btn.recover{background:#175eaa;color:white;border-color:#175eaa;order:-1}.incident .btn.recover:disabled{opacity:.55}
.incident{margin:16px 0;padding:14px;background:#fffbf1;border-radius:12px}
.comment{display:block;width:100%;margin:12px 0;padding:10px;resize:vertical;border:1px solid var(--line);border-radius:8px;font:inherit}
.incident pre{background:transparent;padding:4px}
</style></head><body>
<header class="topbar"><div class="brand"><img width="36" height="36" alt="信使燕" src="data:image/png;base64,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"><b>CodePost 飞笺</b><span class="slogan">很惭愧，只做了一点微小的工作</span></div><span class="stamp" id="stamp"></span></header>
<div class="tabbar"><nav id="nav" class="tabs" aria-label="控制台导航"><button class="tab" id="t-home">工作台</button><button class="tab" id="t-flow">收件流水</button><button class="tab" id="t-tasks">会话任务</button><button class="tab" id="t-stats">统计分析</button><button class="tab" id="t-diag">运行与诊断</button><button class="tab" id="t-config">配置变更</button><button class="tab" id="t-security">安全中心</button><button class="btn" id="privacy">投屏遮挡</button></nav></div>
<main class="shell">
<div class="pagehead"><div><h1 id="pageTitle">收件流水</h1><div id="scope" class="sub"></div></div></div>
<section id="shield" class="panel" hidden></section>
<div id="sync" role="status"></div>
<section id="workbench" hidden></section>
<section id="homeStats" class="kpi-strip" hidden></section>
<section id="liveQueue" class="filter-card" hidden><div class="filter-row"><strong id="queueCount"></strong><label>在办队列 <select id="queueFilter"><option value="">全部</option><option value="running">运行中</option><option value="queued">排队中</option><option value="waiting">等待补充</option></select></label><span id="waitingCount"></span></div><div id="queueItems" style="max-height:220px;overflow:auto"></div><span id="queueHint" role="status"></span></section>
<section id="manualInbox" class="filter-card" hidden>
  <div class="filter-row">
    <button class="btn" id="scanInbox">扫描未处理邮件</button>
    <button class="btn ghost" id="closeInbox" hidden>关闭扫描结果</button>
    <button class="btn" id="olderInbox" hidden>更早 30 封</button>
    <button class="btn" id="queueSelected" disabled>收取所选</button>
    <span class="sub" id="inboxHint" role="status">每次只读扫描 30 封，含已读邮件；不移动自动收信起点。</span>
  </div>
  <div class="filter-row" id="inboxFilters" hidden>
    <label class="search-wrap">本批关键词<input id="inboxQuery" type="search" autocomplete="off" spellcheck="false" placeholder="主题、正文或发件人邮箱"></label>
    <label class="filter-field">发件时间从（本地）<input id="inboxStart" type="datetime-local" autocomplete="off"></label>
    <label class="filter-field">至（含该分钟）<input id="inboxEnd" type="datetime-local" autocomplete="off"></label>
    <button class="btn ghost" id="inboxReset">清空筛选</button>
  </div>
  <div class="sub" id="inboxCount" role="status" hidden></div>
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
    <label id="f-favorite" hidden><input type="checkbox" id="favorites"> 仅收藏</label>
    <label class="filter-field" id="f-kind" hidden><span>日志类别</span><select id="logKind"><option value="task">任务日志</option><option value="system">系统日志</option></select></label>
    <label class="filter-field" id="f-disp"><span>处置结果</span><select id="disp"><option value="">全部处置</option><option>已建任务</option><option>安全拦截</option><option>限流</option><option>只读查询</option></select></label>
    <label class="filter-field" id="f-resolution" hidden><span>处理标记</span><select id="resolution"><option value="">全部标记</option><option value="open">待处理</option><option value="resolved">已处理</option><option value="deferred">暂不处理</option></select></label>
    <label class="filter-field" id="f-issue" hidden><span>异常分类</span><select id="issueKind"><option value="">全部分类</option></select></label>
    <label class="filter-field" id="f-sender"><span>发件人</span><select id="sender"><option value="">全部发件人</option></select></label>
    <label class="filter-field"><span>开始日期</span><input type="date" id="start"></label>
    <label class="filter-field"><span>结束日期</span><input type="date" id="end"></label>
  </div>
  <div id="logTools" class="filter-row" hidden>
    <label class="filter-field"><span>任务编号</span><input id="logJob" placeholder="全部任务" size="14" maxlength="19"></label>
    <label class="filter-field"><span>日志级别</span><select id="logLevel"><option value="">全部级别</option><option>INFO</option><option>WARN</option><option>ERROR</option></select></label>
    <button id="exportLogs" class="btn">导出所选日志</button>
    <span class="note">按当前类别和筛选条件导出全部匹配的留存日志（脱敏 TXT），不限于页面最近 250 条。</span>
    <span class="note" id="exportStatus" role="status"></span>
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
let {full,page_kind,stats,ops,changes,stamp,more,older,newer}=DATA;
let intakes=DATA.intakes||[],jobs=DATA.jobs||[],events=DATA.events||[],ievents=DATA.intake_events||[],issues=DATA.issues||[];
$('stamp').textContent='快照更新 '+stamp;
const TABS=['home','flow','tasks','stats','diag','config','security'];
const TITLES={home:'工作台',flow:'收件流水',tasks:'会话任务',stats:'统计分析',diag:'运行与诊断',config:'配置变更',security:'安全中心'};
const SCOPE={today:'今日','7d':'近 7 天','30d':'近 30 天',all:'全部'};
const SCOPE_ORDER=['today','7d','30d','all'];
let scope='all';
let mode = page_kind==='tasks' ? 'tasks' : 'home';
if(!full) mode='stats';
const hashMode=(location.hash||'').replace('#','');
if(full && TABS.includes(hashMode)) mode=hashMode;
if(full&&hashMode==='failed')mode='flow';
let bad=hashMode==='failed',focusFlow='',focusTasks='';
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
let masked=false;
try{masked=localStorage.getItem('CodePost.shield')==='1'}catch{try{masked=sessionStorage.getItem('CodePost.shield')==='1'}catch{}}
function shield(){
  document.body.classList.toggle('masked',masked);
  $('privacy').textContent=masked?'恢复显示':'投屏遮挡';
  $('privacy').setAttribute('aria-pressed',String(masked));
  const box=$('shield');box.hidden=!masked;
  if(!masked)return;
  clearPolicy();hideHistory();window.getSelection()?.removeAllRanges();
  box.replaceChildren();el(box,'h2','投屏保护 · '+TITLES[mode]);
  el(box,'div','已遮挡邮件、附件、日志与安全设置。恢复显示后可查阅、复制和操作。');
  metaGrid(box,[['今日收件',stats.scopes?.today?.total],['待处理异常',exceptions().filter(i=>mark(i)==='open').length]]);
}
$('privacy').onclick=()=>{
  masked=!masked;
  try{localStorage.setItem('CodePost.shield',masked?'1':'0')}catch{try{sessionStorage.setItem('CodePost.shield',masked?'1':'0')}catch{}}
  shield();render();
};
let statsKey='';
function repaintStats(){
  const y=scrollY,top=$('statsView').scrollTop;
  if([scope,JSON.stringify(stats),masked].join('|')===statsKey&&$('statsView').children.length)return;
  statsKey=[scope,JSON.stringify(stats),masked].join('|');
  const open=new Set([...document.querySelectorAll('#stages details[open]')].map(d=>d.dataset.stage));
  const focused=document.activeElement.closest('#stages details')?.dataset.stage;
  renderStats($('statsView'));
  for(const d of document.querySelectorAll('#stages details')){
    if(open.has(d.dataset.stage))d.open=true;
    if(focused===d.dataset.stage)d.querySelector('summary').focus({preventScroll:true});
  }
  $('statsView').scrollTop=top;scrollTo(0,y);
}
window.addEventListener('storage',e=>{if(e.key==='CodePost.shield'){masked=e.newValue==='1';shield();render()}});
function copyText(btn,text,kind,ref){
  if(masked)return;
  auditAction(kind,ref);
  const done=()=>{auditAction('copied',ref);const old=btn.textContent;btn.textContent='已复制';setTimeout(()=>{btn.textContent=old},1200)};
  const fallback=()=>{if(masked)return;const t=document.createElement('textarea');t.value=text;t.style.position='fixed';t.style.opacity='0';document.body.appendChild(t);t.select();let ok=false;try{ok=document.execCommand('copy')}catch(e){}t.remove();if(ok)done();else{auditAction('copyError',ref);btn.textContent='复制失败，请手动复制';setTimeout(()=>btn.textContent=kind==='number'?'复制任务编号':'复制路径',1800)}};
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
  for(const [label,val,sub] of [['收件',s.total??0,''],['已建任务',s.tasks??0,'不含安全拦截'],['SMTP 已接收',s.replied??0,'含提示，不代表已读'],['安全拦截',s.blocked??0,'占比 '+(s.blocked_rate??0)+'%'],['限流',s.limited??0,''],['异常 / 待核实',s.abnormal??0,'平均耗时 '+msText(s.avg_ms)]]){
    const d=el(cards,'div','','card-stat');el(d,'span',label,'k');el(d,'b',String(val));if(sub)el(d,'small',sub);
  }
  const o=stats.outcomes;
  if(o){
    const rates=el(container,'div','','panel');el(rates,'h3','全部历史 · 分项结果（不随上方日期切换）');
    for(const [name,count,base,label] of [['任务成功',o.success,o.tasks,'已建任务'],['业务投递',o.sent,o.business,'业务回信'],['异常通知',o.notified,o.notices,'处理提示']]){
      el(rates,'div',`${name}：${count} / ${base}（分母：${label}） · ${base?(count/base*100).toFixed(1)+'%':'暂无样本'}`);
    }
    el(rates,'small','投递与通知只计 SMTP 接收，不代表收件人收到或已读。');
  }
  const stages=el(container,'div','','panel');stages.id='stages';
  el(stages,'h3','分阶段耗时 · '+SCOPE[scope]);
  el(stages,'p','按收件时间筛选；轮询按完成时间统计，间隔不是单封等待。排队：入队至处理中；模型执行：处理中至结果落库（含本机准备与整理）；端到端：收件至 SMTP 接收。未知不计均值。','sub');
  for(const [name,g] of Object.entries(s.stages||{})){
    const d=el(stages,'details');d.dataset.stage=name;
    const labels=['<30 秒','30 秒至不足 2 分','2 至不足 10 分','≥10 分','未知'];
    el(d,'summary',`${name} · 平均 ${g.avg_ms==null?'未知':msText(g.avg_ms)} · `+labels.map((l,n)=>`${l} ${g.counts[n]}`).join(' / '));
    el(d,'p','按阶段起点：'+['0–6 时','6–12 时','12–18 时','18–24 时','未知'].map((l,n)=>`${l} ${g.hours[n]}`).join(' / '));
    el(d,'p','样本 · 每档最多 5 条','sub');
    for(const x of g.samples)el(d,'p',`${x.ref} · ${x.begin} → ${x.end} · ${x.ms==null?'未知':msText(x.ms)} · ${x.outcome||''}`);
    d.querySelector('summary').onclick=()=>auditAction(d.open?'collapse':'expand');
  }
  if(!stages.querySelector('details'))el(stages,'p','暂无样本');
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
  if(next!=='home')auditAction(next);
  if(next===mode)return;
  const y=window.scrollY, shell=document.querySelector('.shell');
  // Short views must not collapse the viewport below the sticky navigation.
  document.body.style.minHeight=`${innerHeight+y}px`;
  shell.style.marginTop=Math.max(0,y-document.querySelector('.topbar').offsetHeight)+'px';
  mode=next;

  try{history.replaceState(null,'','#'+mode)}catch(e){}
  render();
  window.scrollTo(0,y);
}
let health=DATA.health||{}, queue=null, live=false;
const mark=i=>i.resolution?.status||'open';
const markLabel={open:'待处理',resolved:'已处理',deferred:'暂不处理'};
function exceptions(){
  const index=new Map(intakes.map(i=>[i.id,i]));
  return issues.map(f=>index.get(f.intake_id)||{...f,id:f.intake_id||'任务-'+f.job,stamp:f.received,partial:true});
}
function rememberFilter(){
  if(mode==='flow')try{history.replaceState(null,'',bad?'#failed':'#flow')}catch{}
}
const filterFields=['disp','sender','resolution','issueKind','q','start','end'];
const groupKey=j=>JSON.stringify([j.account,j.sid||j.id]);
let back=null;
function rememberView(){
  back={mode,bad,focusFlow,focusTasks,y:scrollY,top:$('list').scrollTop,values:filterFields.map(k=>$(k).value)};
}
function restoreView(){
  const saved=back;back=null;bad=saved.bad;focusFlow=saved.focusFlow;focusTasks=saved.focusTasks;
  filterFields.forEach((k,n)=>$(k).value=saved.values[n]);
  if(mode===saved.mode)render();else switchTab(saved.mode);
  rememberFilter();$('list').scrollTop=saved.top;scrollTo(0,saved.y);
}
function openJob(id){
  const j=jobs.find(x=>x.id===id);if(!j){alert('当前快照未包含这轮任务，请从飞笺重新打开控制台。');return}
  rememberView();bad=false;for(const key of filterFields)$(key).value='';
  focusTasks=groupKey(j);auditAction('job',id);
  if(mode==='tasks')render();else switchTab('tasks');
  document.querySelector(`#detail section[data-ref="${id}"]`)?.scrollIntoView({block:'start'});
}
function showFlow(type,id){
  for(const key of filterFields)$(key).value='';
  bad=type==='open'||type==='issues';
  if(type==='open')$('resolution').value='open';
  if(type==='today')$('start').value=$('end').value=new Date().toLocaleDateString('sv-SE');
  focusFlow=String(id||'');
  if(mode==='flow')render();else switchTab('flow');
  rememberFilter();
  if(id)$('detail').scrollIntoView({block:'start'});
}
function byActivity(){
  const last=new Map();
  for(const e of events)if(e.stamp>(last.get(e.job)||''))last.set(e.job,e.stamp);
  const time=j=>last.get(j.id)||j.received||'';
  return jobs.slice().sort((a,b)=>time(b).localeCompare(time(a))||b.id-a.id);
}
function groupJobs(){
  const latest=new Map();
  for(const j of jobs.slice().sort((a,b)=>(b.received||'').localeCompare(a.received||'')||b.id-a.id)){
    const key=groupKey(j);if(!latest.has(key))latest.set(key,[]);latest.get(key).push(j);
  }
  return [...latest.values()].sort((a,b)=>Number(!!b[0].label?.pinned)-Number(!!a[0].label?.pinned));
}
function renderHome(){
  const box=$('workbench');box.replaceChildren();
  const cards=el(box,'div','','tiles');
  const open=exceptions().filter(i=>mark(i)==='open');
  const tile=(id,label,go)=>{const b=el(cards,'button',label,'btn');b.id=id;b.onclick=go};
  tile('today','今日收件 · '+(stats.scopes?.today?.total??'未知'),()=>showFlow('today'));
  for(const [id,label] of [['running','运行中'],['queued','排队中']]){
    tile(id,label+' · '+(queue?queue[id]+(id==='running'?'/'+queue.limit:''):'未知'),()=>filterQueue(id));
    $(id).disabled=!queue;
  }
  tile('pendingIssues','待处理异常 · '+open.length,()=>showFlow('open'));
  const channels=el(box,'div','','tiles');
  for(const [key,label] of [['imap','IMAP · 最近轮询'],['smtp','SMTP'],['opencode','OpenCode']]){
    const h=health[key],age=Date.now()-Date.parse(h?.stamp?.replace(' ','T'));
    const card=el(channels,'div','','panel');el(card,'b',label);
    el(card,'div',h?.stamp||'未记录','sub');
    el(card,'div',!live||!h?.text||!(age>=0)?'未知':age>300000?'已过期（超过 5 分钟）':h.text);
  }
  const columns=el(box,'div','','tiles');
  for(const [name,items,action] of [['最近任务',byActivity(),j=>openJob(j.id)],['待处理异常',open,i=>showFlow('open',i.id)]]){
    const col=el(columns,'div','','panel');el(col,'h3',name);
    if(!items.length)el(col,'div','暂无记录','empty-small');
    for(const i of items.slice(0,5)){
      const b=el(col,'button',`#${i.id} · ${i.subject||'（无主题）'} `,'item');statusTag(b,i);b.onclick=()=>action(i);
    }
    if(items===open)el(col,'button','全部异常（含已标记）','link-btn').onclick=()=>showFlow('issues');
  }
}
function renderHomeStats(){
  const box=$('homeStats');box.replaceChildren();
  const s=(stats.scopes||{}).all||{};
  const items=[['收件总数',s.total??0,''],['已建任务',s.tasks??0,''],['SMTP 已接收',s.replied??0,'含提示，不代表已读'],['安全拦截',s.blocked??0,''],['限流',s.limited??0,'']];
  for(const [label,val,sub] of items){const d=el(box,'div','','kpi');el(d,'span',label,'k');el(d,'b',String(val));if(sub)el(d,'span',sub,'s')}
  const go=el(box,'button','查看完整统计 →','link-btn');go.onclick=()=>switchTab('stats');
}
function intakeDelivery(i){return ['限流','只读查询'].includes(i.disposition)?i.reply:i.delivery}
function repliedIntake(i){return intakeDelivery(i)==='SMTP已接收'}
function intakeBad(i){return (i.categories||[]).length>0}
function statusTag(parent,item){el(parent,'span',item.status||'状态待更新','tag '+(item.tone||'task'))}
const ISSUE_NOTES={
  '投递失败':'答复已保留，SMTP 明确投递失败；可复制任务编号后按 Ctrl+Shift+R 重投原答复，不会重新调用模型。',
  '投递未知':'不确定邮件是否已发出，请先核对发件箱或服务器记录，不要盲目重投。',
  '等待重试':'投递曾失败，当前仍在等待自动重试；可查看处理轨迹确认下一次投递结果。',
  '处理失败':'模型处理失败，请查看处理轨迹或运行日志，修正后重新发送任务。',
  '处理未知':'执行结果未知，可能已有部分操作生效；请人工核实，不要直接重复提交。',
  '未提交':'任务未调用模型，具体原因见回复详情；修正后重新发送即可。',
  '已撤销':'发件人授权、主题标记或会话权限已变化，任务已取消，无需处理。',
  '查询回复未发送':'查询未发出，请检查 SMTP 连接。',
  '查询回复未知':'请先核对查询回信的投递记录。',
  '附件未发送':'按附件提示核对文件，重投已有答复不会补上被拦截的附件。',
  '限流提醒未发送':'发件人限流提示未能发出，请查看运行日志确认 SMTP 原因。',
  '限流提醒未知':'发件人限流提示的投递状态未知，请先核对发件箱或服务器记录。'
};
const GUARD_CATEGORIES={'S1':'删除与清理','S2':'凭据与资金','S3':'危险命令','S4':'涉黄/涉暴/涉政','S5':'自我修改','W':'附加屏蔽词'};
function replyText(i){
  if(['限流','只读查询'].includes(i.disposition))return i.reply==='SMTP已接收'?'是':i.reply==='未知'?'不确定':'否';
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
function timeline(parent,i,j){
  const d=el(parent,'details');el(d,'summary','处理轨迹与邮件标识 · 收件流水事件');
  const job=j?.id||i?.job;
  const history=[...ievents.filter(e=>i&&e.intake===i.id),...(hit&&hit.job===j?hit.events:events).filter(e=>job&&e.job===job)];
  for(const r of i?.diagnostics||j?.diagnostics||[]){
    const stage=r.outcome==='运行中'?'后台心跳（非工具活动）':r.stage;
    const detail=[r.outcome,r.error_type,r.hint].filter(Boolean).join(' · ');
    history.push({stamp:r.time,stage,detail});
  }
  if(i?.stamp)history.push({stamp:i.stamp,stage:'收件',detail:i.disposition,seq:-1});
  history.sort((a,b)=>(a.stamp||'').localeCompare(b.stamp||'')||(a.seq||0)-(b.seq||0));
  eventList(d,'',history);
  el(d,'div',`来信 ${i?.mid||j?.mid||'—'} ｜ 回信 ${i?.rid||j?.rid||'—'} ｜ 上一封 ${j?.parent||'无'}`,'empty-small');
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
  function hide(){clearTimeout(timer);timer=null;value.textContent='';btn.textContent='查看口令'}
  value.hideKey=hide;
  btn.onclick=async()=>{
    if(timer){auditAction('hide',c.job);timer=null;hide();return}
    if(masked)return;const version=historyVersion;
    auditAction('show',c.job);
    btn.disabled=true;
    try{
      const r=await fetch(`http://127.0.0.1:${DATA.viewer.port}/`,{method:'POST',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',cache:'no-store',body:c.ticket+':'+c.job,signal:AbortSignal.timeout(5000)});
      if(!r.ok)throw Error();
      const secret=await r.text();if(version!==historyVersion||masked||document.hidden||!value.isConnected)return;
      value.textContent=secret;btn.textContent='隐藏口令';
      timer=setTimeout(()=>{if(btn.isConnected)auditAction('timeout',c.job);timer=null;hide()},30000);
    }catch{auditAction('keyError',c.job);value.textContent='请用原 Windows 用户从飞笺重新打开控制台。'}
    finally{btn.disabled=false}
  };
}
function recoveryInfo(parent,i){
  const r=i.recovery;if(!r)return;
  if(r.next_job&&accepted.has(i.id)){messages.delete(i.id);accepted.delete(i.id)}
  const box=el(parent,'div','','recovery');
  if(r.source){
    el(box,'b',`重排自流水 #${r.source} · 原任务 #${r.source_job}`);
    if(intakes.some(x=>x.id===r.source))el(box,'button',`查看原流水 #${r.source}`,'btn small').onclick=()=>{rememberView();showFlow('',r.source)};
  }
  if(r.next_job){
    el(box,'b',`已重新排队 · 新任务 #${r.next_job}`);
    el(box,'span',`流水 #${r.next_intake} · 执行：${r.next_state} · 投递：${r.next_delivery||'尚未投递'}`);
    if(jobs.some(j=>j.id===r.next_job))el(box,'button',`查看新任务 #${r.next_job}`,'btn small').onclick=()=>openJob(r.next_job);
  }
  if(r.resends){
    el(box,'b',`重投已有结果 · 原任务 #${i.job}`);
    el(box,'span',`人工请求 ${r.resends} 次 · 最近 ${r.resent_at} · ${i.delivery} · 不重新执行`);
  }
}
function failureBrief(i){
  const x=i.exception,rows=i.diagnostics||[];
  if(i.disposition==='安全拦截')return '命中安全策略 '+(i.code||'')+'，请核对下方规则和命中片段。';
  if(i.recovery?.next_job)return '原追问未执行，原记录保留。后续进度以新任务为准。';
  if(i.delivery==='投递未知')return '投递结果未知，可能已经发出。请核对 SMTP 记录，不自动重发。';
  if(x?.code?.startsWith('timeout'))return `执行超时 · 已耗时 ${x.elapsed} 秒 / 时限 ${x.minutes} 分钟。请先核对会话与产物。`;
  if(i.attachment_issues?.length)return i.attachment_issues.map(a=>`第 ${a.position} 项附件：${a.reason}`).join('；');
  const delivery=['投递失败','投递未知'].includes(i.delivery)||(i.delivery==='待投递'&&i.attempt>0);
  const r=rows.find(r=>r.error_type && (delivery?['SMTP','投递','加密'].includes(r.stage):!['SMTP','投递'].includes(r.stage)));
  if(r){
    const codes=Object.entries(r.context||{}).filter(([k,v])=>k!=='uid'&&Number.isFinite(v)).map(([k,v])=>k+'='+v);
    return [r.stage,r.error_type,...codes,r.hint,delivery&&i.delivery==='投递未知'?'先核对 SMTP 记录，不自动重发':''].filter(Boolean).join(' · ');
  }
  if(i.state==='未提交'&&/飞笺找不到这封邮件对应的可用会话/.test(i.answer||''))return '未匹配到原会话，本次未调用模型。';
  return why(i)||guidance(i);
}
function guidance(i){
  if(i.recovery?.next_job)return `请查看新任务 #${i.recovery.next_job}，无需再次提交。`;
  if(i.disposition==='安全拦截')return '请核对安全规则；不得绕过拦截。';
  if(i.state==='等待口令')return i.waiting?'由原发件人回复补口令提示，不重新执行。':'已响应或已失效，请核对后续流水。';
  const notes=(i.categories||[]).map(c=>ISSUE_NOTES[c]).filter(Boolean);
  if(i.state==='处理未知'||i.exception?.code?.startsWith('timeout'))notes.unshift('先核对会话和产物，可能已有操作生效。');
  if(i.state==='未提交')notes.push('附件读取异常请检查文件并重新附上发送；无法续接请确认新会话并补全背景。');
  return notes.join(' ')||'查看时间线和运行日志。';
}
function diagnostic(i){
  // Structured allowlisted fields from audit.diagnostic_row only. Never copy why(), note or mail.
  const x=i.exception||{}, rows=i.diagnostics||[], result=[
    `CodePost 2.6.1 · 流水 #${i.id||'—'} · 任务 #${i.job||'—'} · ${i.stamp||i.received||'—'}`,
    `收件：${i.disposition||'—'} · 执行：${i.execution||'未记录'} · ${i.reply_kind||'回信'}：${i.delivery||i.reply||'—'}`,
    `阶段 / 现象：${(i.categories||[]).join('、')||i.status} · 本轮投递失败次数 ${i.attempt||0}`,
    `错误类型：${x.code||rows.find(r=>r.error_type)?.error_type||'未记录'} · 耗时：${x.elapsed??'—'} 秒 · 时限：${x.minutes??'—'} 分钟`];
  for(const a of i.attachment_issues||[])result.push(`第 ${a.position} 项附件未发送：${a.reason}`);
  for(const r of rows){
    const context=Object.entries(r.context||{}).filter(([k,v])=>k!=='uid'&&Number.isFinite(v)).map(([k,v])=>k+'='+v);
    result.push([r.time,r.stage,r.level,r.outcome,r.error_type,...context,r.hint].filter(Boolean).join(' · '));
  }
  return [...result,'建议：'+guidance(i)].join('\n');
}
function outcome(parent,i){
  metaGrid(parent,[['收件',i.disposition],['任务执行',i.execution],['回信类型',i.reply_kind],['投递（非已读）',i.delivery||i.reply]]);
  recoveryInfo(parent,i);
  if(!intakeBad(i)&&!['安全拦截','限流'].includes(i.disposition)&&i.state!=='等待口令')return;
  const box=el(parent,'div','','incident');el(box,'b','异常详情 · '+markLabel[mark(i)]);
  const text=diagnostic(i);
  el(box,'div','问题原因：'+failureBrief(i),'brief');
  const more=el(box,'details');el(more,'summary','诊断明细与处理建议');el(more,'pre',text);
  const actions=el(box,'div','','filter-row');
  const copy=el(actions,'button','复制异常原因','btn small');copy.onclick=()=>copyText(copy,text,'selectCopy',i.job);
  if(i.resolution?.note)el(box,'pre','备注：'+i.resolution.note);
  if(!local||!Number.isSafeInteger(i.id)||i.partial)return;
  if(!live){el(box,'div','等待实时核对后可操作');return}
  const note=el(box,'textarea','','comment');note.maxLength=1000;note.placeholder='处理备注（不要输入口令或凭据）';
  note.value=drafts.get(i.id)??i.resolution?.note??'';note.oninput=()=>drafts.set(i.id,note.value);
  const buttons=el(box,'div','','filter-row');
  for(const [status,label] of [['resolved','标记已处理'],['deferred','暂不处理'],['open','恢复待处理']]){
    const b=el(buttons,'button',status===mark(i)?'保存备注':label,'btn small');
    b.onclick=()=>submit('resolution',{intake:i.id,status,note:note.value});
  }
  if(i.disposition==='已建任务'&&i.delivery==='投递失败'&&i.result_ready&&(i.state!=='等待口令'||i.waiting)&&['已有答复','未提交','处理失败','等待口令'].includes(i.state)){
    const b=el(actions,'button','重发已有结果','btn small recover');
    b.onclick=()=>{
      if(confirm(`确认重发任务 #${i.job} 已保留的${i.reply_kind||'答复'}？请核对原发件人、主题和投递记录。不会重新调用模型。`))
        submit('recover',{intake:i.id,action:'resend',confirmed:true});
    };
  }
  if(!i.recovery?.next_job && !accepted.has(i.id) && i.disposition==='已建任务' && i.state==='未提交' && !i.exception && i.delivery==='SMTP已接收' &&
     /飞笺找不到这封邮件对应的可用会话/.test(i.answer||'')){
    const retry=el(actions,'button','重新排队','btn small recover');
    retry.onclick=()=>{
      if(masked||submitting.has(i.id))return;
      submit('recover',{intake:i.id,action:'retry',confirmed:true});
    };
  }
  const hint=el(box,'div',messages.get(i.id)||'标记不改变实际执行或投递状态。','sub');hint.role='status';
  const lock=value=>{for(const b of box.querySelectorAll('button'))b.disabled=value;note.disabled=value};lock(submitting.has(i.id));
  async function submit(action,data){
    if(submitting.has(i.id)||!live)return;
    submitting.add(i.id);lock(true);hint.textContent='正在核对…';
    try{
      const r=await consoleRequest(action,data);
      if(r.ok){
        if(action==='resolution')drafts.delete(i.id);
        if(data.action==='retry'&&r.job)accepted.add(i.id);
        messages.set(i.id,action==='resolution'?'标记已保存':data.action==='retry'?(r.message||`已重新排队 · 任务 #${r.job}`):'已请求重投，请核对最终投递记录。');
      }else messages.set(i.id,r.error||'未受理，请核对状态。');
    }catch{messages.set(i.id,'未确认受理，请先核对最新记录，勿重复提交。')}
    finally{submitting.delete(i.id);hint.textContent=messages.get(i.id);await refreshFacts();repaint()}
  }
}
const drafts=new Map(),messages=new Map(),submitting=new Set(),accepted=new Set();
function renderIntakeDetail(parent,i){
  parent.replaceChildren();
  parent.dataset.ref=i.id;
  const head=el(parent,'div','','detail-head');
  el(head,'h2',i.subject||'（无主题）');
  el(head,'span','#流水 '+i.id,'tag task');statusTag(head,i);
  metaGrid(parent,[['收件时刻',i.stamp],['发件人',i.owner],['关联任务',i.job?('#'+i.job):'—'],['回复时间',i.replied]]);
  if(i.job&&jobs.some(j=>j.id===i.job))el(head,'button','定位会话轮次','btn small').onclick=()=>openJob(i.job);
  outcome(parent,i);
  if(i.partial){el(parent,'div','此记录不在当前快照页，请从本机控制台加载完整历史，或翻页查看。','note-warn')}
  if(intakeBad(i)){
    if(i.job) {const b=el(head,'button','复制任务编号','btn small');b.onclick=()=>copyText(b,String(i.job),'number',i.job)}
  }
  if(i.job&&i.crypto)cryptoDetail(parent,i.crypto);
  const ids=el(parent,'details','','mail-ids');el(ids,'summary','邮件标识与投递明细');
  metaGrid(ids,[['通道收件人',i.account],['Message-ID',i.mid],['IMAP UID',i.uid],['邮箱世代',i.box],
    ['会话',i.sid],['回复 Message-ID',i.rid],['是否回复',replyText(i)],['本轮投递失败次数',i.attempt??'—']]);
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
  timeline(parent,i,null);
}
// Render a conservative Markdown subset with DOM text nodes only, never HTML or remote links.
function scrub(text){
  return String(text||'').split('\n').map(line=>/(口令|密码|授权码|令牌|password|passwd|token|secret|api[_ -]?key)/i.test(line)?'[敏感行已隐藏]':line).join('\n');
}
function copyChat(parent,label,text,id){
  const b=el(parent,'button',label,'btn small ghost');b.onclick=()=>copyText(b,scrub(text),'selectCopy',id);
}
function markdown(parent,text,id){
  const box=el(parent,'div','','answer');let code=null;
  function finish(){const body=code.join('\n');el(box,'pre',body);copyChat(box,'复制代码',body,id);code=null}
  for(const line of text.split('\n')){
    if(/^\s*```/.test(line)){if(code)finish();else code=[];continue}
    if(code){code.push(line);continue}
    const heading=/^#{1,6} /.test(line),row=el(box,heading?'h4':'div','');
    const plain=line.replace(/^#{1,6} /,'').replace(/^[-*] /,'• ');
    for(const part of plain.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)){
      if(part.startsWith('**')&&part.endsWith('**'))el(row,'strong',part.slice(2,-2));
      else if(part.startsWith('`')&&part.endsWith('`'))el(row,'code',part.slice(1,-1));
      else row.append(document.createTextNode(part));
    }
    if(!plain)el(row,'br','');
  }
  if(code)finish();
}
function renderTaskDetail(parent,j,group){
  parent.replaceChildren();
  const head=el(parent,'div','','detail-head');el(head,'h2',j.label?.title||j.subject||'（无主题）');
  el(head,'small',`${[...new Set(group.map(m=>m.owner))].join("、")} → ${j.account} · ${j.sid||'未建立会话'} · ${complete?'跨页':'本页'} ${group.length} 轮`,'sub');
  const rounds=group.slice().sort((a,b)=>(a.received||'').localeCompare(b.received||'')||a.id-b.id);
  const tools=el(parent,'div','','chat-tools');
  const transcript=m=>`#${m.id} 提问：${m.question||''}\n回复：${m.answer||''}`;
  if(local&&j.sid){
    for(const [field,name] of [['pinned','置顶'],['favorite','收藏'],['title','改名']]){
      const btn=el(tools,'button',field!=='title'&&j.label?.[field]?'取消'+name:name,'btn small');
      btn.onclick=async()=>{
        const value=field==='title'?prompt('本机会话名（最多 80 字，留空恢复主题）',j.label?.title||''):!j.label?.[field];
        if(value===null)return;
        btn.disabled=true;auditAction(field,j.id);
        try{
          const label=await consoleRequest('label',{id:j.id,field,value});
          for(const x of [...jobs,j])if(groupKey(x)===groupKey(j))x.label=label;
          render();refreshFacts();
        }catch{btn.disabled=false;auditAction('labelError',j.id);alert('无法保存，请检查名称或重新打开控制台。')}
      };
    }
  }
  if(j.sid)copyChat(tools,'复制会话编号',j.sid,j.id);
  if(hit?.job!==j)copyChat(tools,'复制整段会话',rounds.map(transcript).join('\n\n'),j.id);
  for(const m of rounds){
    const s=el(parent,'section','','detail');s.dataset.ref=m.id;
    const h=el(s,'div','','item-head');
    el(h,'b',`#${m.id} · 本轮发件人：${m.owner} · ${m.received||'时间未记录'}`);
    el(h,'span','当前状态：'+m.status,'tag '+(m.tone||'task'));

    copyChat(h,'复制单轮',transcript(m),m.id);
    const flow=intakes.find(i=>i.job===m.id);
    if(flow)el(h,'button','返回原流水','btn small').onclick=()=>{rememberView();showFlow('',flow.id)};
    outcome(s,flow||{...m,job:m.id,id:null});
    if(m.crypto)cryptoDetail(s,m.crypto);
    el(s,'span','邮件原文','label');el(s,'pre',m.email_text||m.question||'未提取或未留存正文','question');
    if(m.email_text&&m.email_text.trim()!==(m.question||'').trim()){
      el(s,'span','实际执行的任务正文','label');el(s,'pre',m.question||'未提取或未留存正文');
    }
    el(s,'span','回复详情 · '+(m.subject||''),'label');markdown(s,m.answer||'暂无可显示的回复',m.id);
    attachmentsSection(s,'附件',m.attachments);

    timeline(s,flow,m);
  }
}
function matches(s,q){return String(s??'').toLowerCase().includes(q)}
const dateOk=t=>(!$('start').value||t&&String(t).slice(0,10)>=$('start').value)&&(!$('end').value||t&&String(t).slice(0,10)<=$('end').value);
function renderScope(){
  const s=$('scope');s.replaceChildren();if(!full)return;
  const n = mode==='flow'?intakes.length:mode==='tasks'?jobs.length:0;
  let text;
  if(mode==='flow')text=`本页 ${n} 条收件流水`;
  else if(mode==='tasks')text=roundFilter()?'跨页检索 · 每批最多 30 轮':`本页 ${n} 条任务记录（按会话归并）`;
  else if(mode==='home')text='收件流水按信查看，异常是流水筛选；会话任务按轮次阅读。';
  else if(mode==='diag')text='最近 250 条运行与诊断记录（只读）';
  else if(mode==='security')text='只读 · 读取本机已保存的设置，不含未保存的草稿。停止后台后可在飞笺面板修改。';
  else if(mode==='config')text='最近 100 条配置变更（只读）';
  else text='统计基于完整快照，可切换时间范围';
  el(s,'span',complete?text.replace('本页','跨页'):text);
  if(back&&['tasks','flow'].includes(mode))el(s,'button','返回原筛选','btn small').onclick=restoreView;
  const selected=$('logKind').value, logUrl=DATA.log_urls?.[selected]||DATA.log_urls?.system;
  if(mode==='diag'&&logUrl){
    if(!DATA.log_urls[selected])el(s,'span','暂无任务文件 · 系统日志：');
    const link=el(s,'a','打开日志文件','pager-link');link.onclick=e=>{auditAction('log');if(location.protocol==='http:'){e.preventDefault();consoleRequest('log',{kind:DATA.log_urls[selected]?selected:'system'}).catch(()=>alert('日志打开失败，请核对文件。'))}};link.href=logUrl;link.target='_blank';link.rel='noopener';
  }
  if(complete||roundFilter()||mode!=='tasks'&&mode!=='flow')return;
  for(const [url,label] of [[newer,'← 较新'],[older,'更早 →']])if(url){const a=el(s,'a',label,'pager-link');a.onclick=()=>auditAction(url===newer?'newer':'older');a.href=url+'#'+(mode==='flow'&&bad?'failed':mode)}
}
function activeTab(){
  for(const k of TABS)$('t-'+k).className='tab'+(k===mode?' active':'');
  $('grid').hidden=!['flow','tasks'].includes(mode);
  $('logs').hidden=!['diag','config'].includes(mode);
  $('workbench').hidden=mode!=='home';
  $('statsView').hidden=mode!=='stats';
  $('homeStats').hidden=!(full&&mode==='flow');
  $('manualInbox').hidden=!(full&&mode==='flow'&&location.protocol==='http:'&&DATA.viewer);
  $('securityView').hidden=mode!=='security';
  $('filters').hidden=!(full&&!['home','stats','security'].includes(mode));
  $('f-favorite').hidden=mode!=='tasks';
  $('f-disp').hidden=mode!=='flow';
  $('f-issue').hidden=$('f-resolution').hidden=mode!=='flow'||!bad;
  $('f-kind').hidden=$('logTools').hidden=mode!=='diag';
  $('f-sender').hidden=!['flow','tasks'].includes(mode);
  $('bad').hidden=mode==='config';
  $('q').placeholder=mode==='diag'||mode==='config'?'搜索记录':'搜索主题、发件人、正文、附件名、规则编号或 #编号';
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
let securityVersion=0, keyTimer,historyVersion=0;
function hideHistory(){
  historyVersion++;
  for(const key of $('detail').querySelectorAll('.key-text'))key.hideKey?.();
}
window.addEventListener('pagehide',hideHistory);
window.addEventListener('pageshow',()=>{if(full)shield()});
window.addEventListener('visibilitychange',()=>{if(document.hidden)hideHistory()});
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
  clearPolicy();if(masked)return;const version=securityVersion,box=$('securityView');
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
    cache:'no-store',credentials:'omit',redirect:'error',referrerPolicy:'no-referrer',body:JSON.stringify(data),signal:AbortSignal.timeout(action==='facts'?30000:120000)});
  if(!response.ok)throw Error();
  return action==='export'?response.text():response.json();
}
const local=location.protocol==='http:'&&location.host===`127.0.0.1:${DATA.viewer?.port}`;
let complete=false,lastStamp=stamp,revision='',receivedCount=0,requestId=0,factsTimer;
function repaint(){
  if(!['home','flow','tasks','stats'].includes(mode))return;
  const y=scrollY,list=$('list'),top=list.scrollTop,active=document.activeElement;
  const anchor=list.querySelector('.pick'),offset=anchor?.getBoundingClientRect().top;
  const expanded=new Map();
  const key=d=>(d.closest('[data-ref]')?.dataset.ref||'')+':'+d.querySelector('summary').textContent;
  for(const d of $('detail').querySelectorAll('details'))expanded.set(key(d),d.open);
  const focus=active.closest('#detail,#list,#workbench');
  const buttons=()=>[...focus.querySelectorAll('button,summary,input,textarea,a')];
  const pos=focus?buttons().indexOf(active):-1,start=active.selectionStart,end=active.selectionEnd;
  render();
  for(const d of $('detail').querySelectorAll('details'))if(expanded.has(key(d)))d.open=expanded.get(key(d));
  if(pos>=0&&buttons()[pos]?.textContent===active.textContent){
    const next=buttons()[pos];next.focus({preventScroll:true});if(start!=null)next.setSelectionRange(start,end);
  }
  list.scrollTop=top;
  const pick=list.querySelector('.pick');if(pick&&offset!=null)list.scrollTop+=pick.getBoundingClientRect().top-offset;
  scrollTo(0,y);
}
async function refreshFacts(){
  if(!local){$('sync').textContent='只读分页快照 · '+stamp+' · 从飞笺打开可实时更新和跨页定位';return}
  clearTimeout(factsTimer);const id=++requestId;
  try{
    const data=await consoleRequest('facts');
    if(id!==requestId)return;
    if(!Array.isArray(data.intakes)||!Array.isArray(data.jobs)||!data.stats)throw Error();
    const next=JSON.stringify([data.intakes,data.jobs,data.events,data.intake_events,data.issues,data.stats,data.health]);
    const changed=next!==revision||!live;
    if(complete&&changed){const ids=new Set(intakes.map(i=>i.id));receivedCount+=data.intakes.filter(i=>!ids.has(i.id)).length}
    ({intakes,jobs,events=[],intake_events:ievents=[],issues=[],stats,health={}}=data);
    extraOwners=[];lastStamp=data.stamp||new Date().toLocaleString();live=complete=true;revision=next;
    if(changed){bindFilters();if(!searchActive())repaint();drawQueue()}
    $('sync').textContent='实时 · 数据时间 '+lastStamp+(receivedCount?` · 新增 ${receivedCount} 条收件`:'');
  }catch{
    if(id!==requestId)return;
    live=false;$('sync').textContent='连接中断 · 数据时间 '+lastStamp+' · 正在重连，当前为历史数据';
    if(!searchActive())repaint();
    // Oversize facts fall back to one snapshot page. Fetch only the missing
    // selector data, without replacing an active search or its focused row.
    try{
      const {owners}=await consoleRequest('search',{ownersOnly:true});
      if(id===requestId&&JSON.stringify(owners)!==JSON.stringify(extraOwners)){
        extraOwners=owners;bindFilters();
      }
    }catch{} // Keep snapshot options while disconnected.
  }finally{if(id===requestId)factsTimer=setTimeout(refreshFacts,3000)}
}
function filterQueue(kind){
  $('queueFilter').value=kind;drawQueue();$('liveQueue').scrollIntoView({block:'center'});
}
$('queueFilter').onchange=drawQueue;
function drawQueue(){
  if(!queue)return;
  const list=$('queueItems'),note=$('queueHint'),filter=$('queueFilter').value;
  const scroll=list.scrollTop,focus=document.activeElement?.dataset.queue;list.replaceChildren();
  const waiting=jobs.filter(j=>j.waiting);
  $('waitingCount').textContent='等待补充 '+waiting.length;
  const link=(row,id)=>{
    const b=el(row,'button','查看会话','btn small ghost');b.dataset.queue='job'+id;b.onclick=()=>openJob(id);
  };
  const latest=new Map();
  for(const e of events)if(!latest.has(e.job))latest.set(e.job,e);
  const taskIndex=new Map(jobs.map(j=>[j.id,j]));
  for(const j of queue.items){
      if(filter&&filter!==(j.running?'running':'queued'))continue;
      const row=el(list,'div','','filter-row');
      el(row,'span',`#${j.id} · ${j.reason} · `+(j.running?`已执行 ${j.elapsed} 秒`:`队列第 ${j.position} 位 · 已等待 ${j.elapsed} 秒`)+` / 执行上限 ${j.limit_minutes} 分钟`);
      const e=latest.get(j.id),activity=taskIndex.get(j.id)?.diagnostics||[];
      if(e)el(row,'small',`最近阶段 ${e.stamp} · ${e.stage}`);
      const beat=activity.find(r=>r.outcome==='运行中'),model=activity.find(r=>r.stage==='OpenCode'&&r.outcome!=='运行中'&&r.outcome!=='记录');
      if(beat)el(row,'small','后台心跳 '+beat.time);
      if(j.running)el(row,'small',model?`模型记录 ${model.time} · ${model.outcome}`:'暂无可靠模型活动记录');
      if(j.running&&j.reason==='运行中'){
        const btn=el(row,'button','终止任务','btn');btn.dataset.queue='stop'+j.id;
        btn.onclick=async()=>{
          if(!confirm(`终止任务 #${j.id}？部分操作可能已生效，服务端可能继续执行。请核对后再提交。`)){auditAction('keepJob',j.id);return}
          btn.disabled=true;auditAction('stopJob',j.id);
          let ok=false;
          try{ok=(await consoleRequest('cancel',{id:j.id,confirmed:true})).ok}catch{}
          auditAction(ok?'stopAccepted':'stopDenied',j.id);
          note.textContent=`#${j.id} `+(ok?'请求已受理，请核对最终执行状态。':'未确认受理，请刷新后核对。');
        };
      }
      if(taskIndex.has(j.id))link(row,j.id);
  }
  if(!filter||filter==='waiting')for(const j of waiting){
    const row=el(list,'div','','filter-row');el(row,'span',`#${j.id} · 等待补口令 · 收件 ${j.received||'—'}`);link(row,j.id);
  }
  list.scrollTop=scroll;
  if(focus)Array.from(list.querySelectorAll('button')).find(b=>b.dataset.queue===focus)?.focus({preventScroll:true});
}
async function refreshQueue(){
  if(!local)return;
  $('liveQueue').hidden=false;
  try{
    const s=await consoleRequest('status');
    if(!Array.isArray(s.items))throw Error();
    queue=s;$('queueCount').textContent=`运行 ${s.running}/${s.limit} · 排队 ${s.queued}`;
    drawQueue();
  }catch{
    queue=null;$('queueCount').textContent='无法读取实时队列，请从飞笺重新打开控制台。';$('queueItems').replaceChildren();$('waitingCount').textContent='';
  }
  if(mode==='home')for(const [id,label] of [['running','运行中'],['queued','排队中']]){
    if(!$(id))continue;$(id).disabled=!queue;
    $(id).textContent=label+' · '+(queue?queue[id]+(id==='running'?'/'+queue.limit:''):'未知');
  }
  setTimeout(refreshQueue,1500);
}
function bindInbox(){
  const scan=$('scanInbox'),older=$('olderInbox'),send=$('queueSelected'),list=$('inboxList'),hint=$('inboxHint');
  const close=$('closeInbox'),filters=$('inboxFilters'),count=$('inboxCount');
  const query=$('inboxQuery'),start=$('inboxStart'),end=$('inboxEnd');
  let before=null,rows=[],busy=false;
  const selected=()=>rows.filter(r=>!r.row.hidden&&r.choice.checked).map(r=>r.choice.value);
  function updateSelection(){send.disabled=busy||!selected().length}
  function clearFields(){query.value=start.value=end.value=''}
  function clearBatch(){
    before=null;rows=[];list.replaceChildren();count.textContent='';
    older.hidden=filters.hidden=count.hidden=close.hidden=send.disabled=true;
  }
  close.onclick=()=>{
    auditAction('closeInbox');clearBatch();clearFields();hint.textContent='';scan.focus();
  };
  function filterBatch(){
    const q=query.value.trim().toLowerCase(),from=start.value,to=end.value;
    const invalid=!start.validity.valid||!end.validity.valid||(from&&to&&from>to);
    let matches=0;
    for(const {row,choice,fields,minute} of rows){
      row.hidden=!!(invalid||(from&&(!minute||minute<from))||(to&&(!minute||minute>to))||
        (q&&!fields.some(text=>text.includes(q))));
      if(row.hidden)choice.checked=false;
      else matches++;
    }
    count.textContent=invalid?'请填写有效时间，结束时间不能早于开始时间。':
      `本批匹配 ${matches} / ${rows.length} 封 · 仅检索本批可读的脱敏内容，时间未知不参与时间筛选。`;
    updateSelection();
  }
  filters.oninput=filterBatch;
  $('inboxReset').onclick=()=>{clearFields();filterBatch();query.focus()};
  list.onchange=updateSelection;
  function addRow(item){
    const row=el(list,'div','','preview-row');
    const choice=el(row,'input','');choice.type='checkbox';choice.value=item.ticket;choice.id='uid-'+item.uid;
    const box=el(row,'div','');
    el(box,'label',item.subject||'（无主题）').htmlFor=choice.id;
    const meta=el(box,'div','','mail-meta');
    const date=new Date(item.sent);
    const minute=item.sent?new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16):'';
    el(meta,'time','发件时间 '+(minute.replace('T',' ')||'未知'));
    el(meta,'span','发件人 '+item.sender);
    el(meta,'span','附件 '+(item.files??'未知'));
    const fields=[item.subject,item.sender,item.searchText||''].map(s=>s.toLowerCase());
    rows.push({row,choice,fields,minute});
    const more=el(row,'button','查看详情','btn small');
    const ticket=item.ticket;
    more.onclick=async()=>{
      const shown=row.querySelector('pre');
      if(shown){shown.remove();more.textContent='查看详情';return}
      more.disabled=true;auditAction('preview');
      try{
        const data=await consoleRequest('preview',{ticket});
        if(data.error)throw Error();
        el(row,'pre',data.body||'（无正文）');more.textContent='收起详情';
      }catch{auditAction('previewError');el(row,'pre','详情读取失败，请重新扫描或在邮箱核对。');more.textContent='收起提示'}
      finally{more.disabled=false}
    };
  }
  async function request(action,data){
    busy=scan.disabled=older.disabled=true;clearBatch();
    if(action==='enqueue')clearFields();
    hint.textContent=action==='scan'?'正在只读扫描邮件…':'正在核对并收取所选邮件…';
    try{
      const result=await consoleRequest(action,data);
      if(action==='enqueue'){
        hint.textContent=`新增流水 ${result.accepted} 条。重复或不符合条件的邮件已跳过；请稍后刷新查看处理结果。`;
        return;
      }
      before=result.before;older.hidden=!before;
      hint.textContent=`本批按收件箱 UID 倒序扫描 ${result.scanned} 封（含已读）。`+
        (before?'可继续查更早一批，保留筛选、清空勾选。':'已到最早一批。')+
        '仅收取当前可见勾选项，仍执行授权、安全与限流检查。';
      if(result.failed)hint.textContent+=` ${result.failed} 封邮件头读取失败。`;
      const missing=result.items.filter(i=>i.searchText==null).length;
      if(missing)hint.textContent+=` ${missing} 封正文读取失败或超限，未检索正文。`;
      result.items.forEach(addRow);
      filters.hidden=count.hidden=false;filterBatch();
    }catch{clearBatch();hint.textContent='操作未完成。请核对邮箱设置和收件流水，再重新扫描。'}
    finally{busy=scan.disabled=older.disabled=close.hidden=false;updateSelection()}
  }
  scan.onclick=()=>request('scan',{preview:true,searchable:true});
  older.onclick=()=>request('scan',{before,preview:true,searchable:true});
  send.onclick=()=>request('enqueue',{selected:selected()});
}
let searchVersion=0,searchKey='',cursors=[],hit=null,extraOwners=[];
function roundFilter(){
  return local&&mode==='tasks'&&(bad||$('favorites').checked||['q','sender','start','end'].some(k=>$(k).value.trim()));
}
// Search is a separate paged snapshot. A facts tick must not cancel its
// pending request, reset keyboard focus or replace the selected round.
function searchActive(){return mode==='tasks'&&searchKey&&!masked}
$('favorites').onchange=()=>{auditAction('favorite');render()};
async function searchRounds(list,view,params,restoreId){
  const key=JSON.stringify(params),version=searchVersion;
  if(key!==searchKey){cursors=[];hit=null;searchKey=key}
  view.replaceChildren();
  if(hit){
    const job=hit.job;
    const goBack=()=>{hit=null;render(job.id)};
    el($('scope'),'button','返回原筛选','btn small').onclick=goBack;
    el(list,'button',`匹配轮次 #${job.id} · 返回原筛选`,'item pick').onclick=goBack;
    renderTaskDetail(view,job,[job]);return;
  }
  el($('scope'),'button','刷新检索','btn small').onclick=()=>{auditAction('q');cursors=[];render()};
  el(view,'div','正在跨页检索…','empty');
  try{
    const data=await consoleRequest('search',{...params,before:cursors.at(-1)});
    if(version!==searchVersion)return;
    view.replaceChildren();
    el(view,'div',data.items.length?'请选择匹配轮次，查看本轮原文与回答。':'跨页暂无匹配轮次。','empty');
    if(cursors.length)el(list,'button','上一批','btn').onclick=()=>{auditAction('searchPage');cursors.pop();render()};
    for(const j of data.items){
      const b=el(list,'button',`匹配轮次 #${j.id} · ${j.subject}`,'item');
      el(b,'div',`${j.owner} · ${j.received||'未知'}`,'item-meta');
      if(j.id===restoreId&&document.activeElement===document.body)b.focus();
      b.onclick=async()=>{
        auditAction('job',j.id);
        const seq=++searchVersion;
        try{
          const result=await consoleRequest('round',{id:j.id});
          if(seq!==searchVersion)return;
          hit=result;back=null;render();view.scrollIntoView({block:'start'});
        }catch{if(seq===searchVersion)view.textContent='轮次读取失败，请重试。'}
      };
    }
    if(data.before)el(list,'button','下一批','btn').onclick=()=>{auditAction('searchPage');cursors.push(data.before);render()};
  }catch{if(version===searchVersion)view.textContent='跨页检索失败，请缩短搜索范围或重新打开控制台。'}
}
function render(restoreId){
  searchVersion++;
  const query=$('q').value.trim().toLowerCase(),who=$('sender').value,dispV=$('disp').value;
  activeTab();if(!full)return;
  if(masked){shield();return}
  renderScope();
  if(mode==='security'){hideHistory();renderSecurity();return}
  if(!['flow','tasks'].includes(mode))hideHistory();
  clearPolicy();
  if(mode==='stats'){repaintStats();return}
  if(mode==='home'){renderHome();return}
  if(mode==='diag'){
    const job=$('logJob').value.trim().replace(/^#/,''),level=$('logLevel').value;
    const list=ops[$('logKind').value].filter(e=>(!level||e.level===level)&&(!job||/^(?:任务 )?#([0-9]+)(?: |$)/.exec(e.detail)?.[1]===job));
    renderLogs(list,e=>`${e.area} · ${e.detail}`);return
  }
  if(mode==='config'){renderLogs(changes,e=>e.detail);return}
  const list=$('list'),view=$('detail');list.replaceChildren();
  if(mode==='flow'){
    renderHomeStats();
    const items=(bad?exceptions():intakes).filter(i=>(!bad||(!$('issueKind').value||i.categories.includes($('issueKind').value))&&(!$('resolution').value||mark(i)===$('resolution').value))&&dateOk(i.stamp)&&(!who||i.owner===who)&&(!dispV||i.disposition===dispV)&&(!bad||intakeBad(i))&&(!query||[`#${i.id}`,i.job?`#${i.job}`:null,i.subject,i.owner,i.question,i.task_question,i.answer,i.code,i.detail,i.mid,i.rid,i.sid,i.status,...(i.categories||[]),...(i.attachments||[]).map(a=>a.filename)].some(v=>matches(v,query))));
    if(!items.length){view.replaceChildren();el(view,'div','本页暂无匹配的收件流水。请更换筛选或重置。','empty');return}
    if(!items.some(i=>String(i.id)===focusFlow))focusFlow=String(items[0].id);
    for(const i of items){
      const b=el(list,'button','',String(i.id)===focusFlow?'item pick':'item');
      const h=el(b,'div','','item-head');el(h,'b',i.subject||'（无主题）');
      statusTag(h,i);if(intakeBad(i))el(h,'span',markLabel[mark(i)],'tag');
      const m=el(b,'div','','item-meta');el(m,'span',i.stamp||'—');el(m,'span',i.owner||'—');el(m,'span',i.disposition==='限流'?('提醒：'+(i.reply||'—')):('投递：'+(intakeDelivery(i)||'—')));
      if(i.recovery?.next_job)el(m,'b',`已重排 → 任务 #${i.recovery.next_job}`);
      if(i.recovery?.source)el(m,'b',`来自流水 #${i.recovery.source}`);
      if(i.recovery?.resends)el(m,'b',`人工重投 ${i.recovery.resends} 次`);
      if(i.disposition==='安全拦截')el(m,'span','命中 '+(i.code||'—'));
      b.onclick=()=>{auditAction('intake',i.id);focusFlow=String(i.id);render()};
    }
    const pick=items.find(x=>String(x.id)===focusFlow)||items[0];renderIntakeDetail(view,pick);
    return;
  }
  if(mode==='tasks'){
    const favorite=$('favorites').checked;
    if(roundFilter()){
      searchRounds(list,view,{q:query,owner:who,start:$('start').value,end:$('end').value,bad,favorite},restoreId);return;
    }
    hit=null;searchKey='';
    const allowed=jobs.filter(j=>(!favorite||j.label?.favorite)&&dateOk(j.received)&&(!who||j.owner===who)&&(!bad||(j.categories||[]).length>0)&&(!query||[j.subject,j.owner,j.question,j.email_text,j.answer,j.sid,j.mid,j.rid,String(j.id),j.status,...(j.categories||[]),...(j.attachments||[]).map(a=>a.filename)].some(v=>matches(v,query))||(/^#\d+$/.test(query)&&query==='#'+j.id)));
    const keys=new Set(allowed.map(groupKey)),groups=new Map();
    for(const g of groupJobs()){
      const key=groupKey(g[0]);if(keys.has(key))groups.set(key,g);
    }
    if(!groups.size){view.replaceChildren();el(view,'div','本页暂无匹配的会话任务。请更换筛选或重置。','empty');return}
    if(!groups.has(focusTasks))focusTasks=groups.keys().next().value||'';
    for(const [id,g] of groups){
      const j=g[0];const b=el(list,'button','',id===focusTasks?'item pick':'item');
      const h=el(b,'div','','item-head');el(h,'b',(j.label?.pinned?'置顶 · ':'')+(j.label?.favorite?'★ ':'')+(j.label?.title||j.subject||'（无主题）'));statusTag(h,j);
      if(g.some(x=>x.retryable)&&!j.retryable)el(h,'span','历史可重投','tag warn');
      const m=el(b,'div','','item-meta');el(m,'span',[...new Set(g.map(x=>x.owner))].join('、')||'—');el(m,'span',`${g.slice().map(x=>x.received).filter(Boolean).sort().at(-1)||'历史记录'} · ${g.length} 轮`+(g.filter(x=>(x.categories||[]).length).length?` · 异常 ${g.filter(x=>(x.categories||[]).length).length} 轮`:''));
      b.onclick=()=>{auditAction('job',j.id);focusTasks=id;render()};
    }
    renderTaskDetail(view,groups.get(focusTasks)[0],groups.get(focusTasks));
    return;
  }
}
function bindFilters(){
  const sender=$('sender'),kind=$('issueKind'),who=sender.value,cat=kind.value;
  sender.options.length=kind.options.length=1;
  const people=[...new Set(intakes.concat(jobs).map(j=>j.owner).concat(extraOwners,who).filter(Boolean))].sort();
  for(const p of people)sender.add(new Option(p,p));
  const counts=new Map();for(const x of issues)for(const c of x.categories||[])counts.set(c,(counts.get(c)||0)+1);
  for(const [c,n] of [...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'zh'))) $('issueKind').add(new Option(`${c}（${n}）`,c));
  sender.value=who;kind.value=cat;
}
for(const tab of TABS)$('t-'+tab).onclick=()=>switchTab(tab);
let timer;for(const k of ['disp','sender','resolution','issueKind','q','start','end'])$(k).addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(()=>['flow','tasks'].includes(mode)?repaint():render(),150)});
for(const k of ['disp','sender','issueKind','start','end'])$(k).addEventListener('change',()=>auditAction(k));
let searchPending;
function recordSearch(){if(searchPending){clearTimeout(searchPending);searchPending=null;auditAction('q')}}
$('q').addEventListener('input',()=>{clearTimeout(searchPending);searchPending=setTimeout(recordSearch,150)});
$('q').addEventListener('change',recordSearch);
window.addEventListener('pagehide',recordSearch);
$('bad').onclick=()=>{auditAction('bad');bad=!bad;rememberFilter();render()};
for(const id of ['logKind','logLevel','logJob'])$(id).onchange=()=>{auditAction(id);render()};
$('logJob').oninput=render;
$('exportLogs').onclick=async()=>{
  const data={kind:$('logKind').value,q:$('q').value.trim(),bad,start:$('start').value,end:$('end').value,job:$('logJob').value.trim(),level:$('logLevel').value};
  const status=$('exportStatus'),label=data.kind==='system'?'系统日志':'任务日志';
  if(data.start&&data.end&&data.start>data.end){status.textContent='结束日期不能早于开始日期';return}
  if(data.job&&!/^#?[1-9][0-9]{0,17}$/.test(data.job)){status.textContent='请输入有效的任务编号';return}
  $('exportLogs').disabled=true;status.textContent=`正在整理${label}…`;auditAction('exportLogs');
  try{
    const text=await consoleRequest('export',data);
    if(!text){auditAction('exportEmpty');status.textContent=`${label}无匹配记录，请调整筛选条件。`;return}
    const a=document.createElement('a'),url=URL.createObjectURL(new Blob([text],{type:'text/plain;charset=utf-8'}));
    a.href=url;a.download=`CodePost-${data.kind}.txt`;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);
    auditAction('exportReady');status.textContent=`已请求下载 ${text.split('\n').length-1} 条${label}（TXT）`;
  }catch{auditAction('exportError');status.textContent='导出失败，请从飞笺重新打开控制台。'}
  finally{$('exportLogs').disabled=false}
};
$('reset').onclick=()=>{auditAction('reset');$('favorites').checked=false;$('logLevel').value=$('logJob').value='';for(const k of ['disp','sender','resolution','issueKind','q','start','end'])$(k).value='';bad=false;rememberFilter();render()};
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
  shield();refreshFacts();refreshQueue();bindInbox();bindFilters();render();if(mode!=='home')auditAction(mode);
}
</script></body></html>"""
