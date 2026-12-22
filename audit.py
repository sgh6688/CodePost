"""Local read-only management snapshot and bounded diagnostic log."""

import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent


LOG_LIMIT = 2 * 1024 * 1024
DB_LIMIT = 512 * 1024 * 1024


def console_dir(folder):
    return (folder.parent if folder.name == 'data' else folder) / 'console'


def log_path(folder):
    base = folder.parent if folder.name == 'data' else folder
    return base / 'log' / 'CodePost.log'


def append_log(folder, line):
    # Called inside the ops write transaction: one rotator across GUI and worker.
    path = log_path(folder)
    path.parent.mkdir(exist_ok=True)
    raw = line.encode('utf8')
    if path.exists() and path.stat().st_size + len(raw) > LOG_LIMIT:
        prev = path.with_suffix('.log.1')
        if prev.exists():
            prev.replace(path.with_suffix('.log.2'))
        path.replace(prev)
    with path.open('ab') as stream:
        stream.write(raw)


def capacity(folder):
    from shutil import disk_usage
    dbfile = folder / 'queue.db'
    reasons = []
    free = disk_usage(folder).free
    if free < 256*1024*1024:
        reasons.append(f'安装盘可用空间低于 256 MiB（当前 {free/1048576:.0f} MiB）；请释放磁盘空间，恢复后下一轮自动继续')
    if dbfile.exists() and dbfile.stat().st_size >= DB_LIMIT:
        reasons.append(f'主库 queue.db 达到 {DB_LIMIT//1048576} MiB 容量阈值（当前 {dbfile.stat().st_size/1048576:.1f} MiB）；请点「停止」后备份整个 data，按使用手册第 7 节处理，不要删除 queue.db')
    if reasons:
        return '暂停收信 · ' + '；'.join(reasons)
    return ''


def init(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS changes(id INTEGER PRIMARY KEY,stamp TEXT,detail TEXT)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS ops(id INTEGER PRIMARY KEY,stamp TEXT,area TEXT,detail TEXT,level TEXT)"
    )


def log(folder, area, detail, level="INFO", *, event_id=None):
    import re
    detail = re.sub(r'[\x00-\x1f\x7f]+',' ',str(detail))[:1024]
    # Only application-owned strings go here, never protocol responses or message content.
    with closing(sqlite3.connect(folder / "queue.db", timeout=10)) as db, db:
        init(db)
        if event_id:
            db.execute('CREATE TABLE IF NOT EXISTS console_events(id INTEGER PRIMARY KEY, event TEXT UNIQUE)')
            if not db.execute('INSERT OR IGNORE INTO console_events(event) VALUES(?)',(event_id,)).rowcount:
                return
            db.execute('DELETE FROM console_events WHERE id <= (SELECT max(id)-5000 FROM console_events)')
        db.execute(
            "INSERT INTO ops VALUES(NULL,strftime('%Y-%m-%d %H:%M:%f','now','localtime'),?,?,?)",
            (area, detail, level),
        )
        db.execute("DELETE FROM ops WHERE id <= (SELECT max(id)-5000 FROM ops)")
        stamp = db.execute("SELECT stamp FROM ops ORDER BY id DESC LIMIT 1").fetchone()[
            0
        ]
        try:
            append_log(folder, f"{stamp}  {level:<5} {area} | {detail[:1024]}\n")
        except OSError:
            pass  # SQLite remains authoritative if a viewer locks the log.


def atomic(path, content):
    tmp = (
        path.parent / "data" / (path.name + ".new")
        if (path.parent / "data").is_dir()
        else path.with_suffix(".new")
    )
    try:
        tmp.write_text(content, encoding="utf8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


# The worker publishes previews; the desktop publisher maintains full pages.
PAGE_JOBS = 2000
PAGE_CHARS = 4_000_000


# Only fixed action identifiers and numeric references cross the browser boundary.
ACTIONS = {
    'security':'安全中心（只读）','reloadPolicy':'重新读取安全策略','showDefault':'请求查看默认 ZIP 口令',
    'policyError':'安全策略读取失败，请从飞笺重新打开控制台',
    'open':'打开或刷新','exit':'离开页面','flow':'收件流水','tasks':'会话任务','failed':'异常件',
    'stats':'统计分析','diag':'运行与诊断','config':'配置变更','today':'今日','7d':'近 7 天',
    '30d':'近 30 天','all':'全部','bad':'切换仅异常','reset':'重置筛选','disp':'处置筛选',
    'sender':'发件人筛选','issueKind':'异常分类筛选','start':'起始日期','end':'结束日期','q':'搜索','intake':'查看流水',
    'job':'查看任务','expand':'展开轨迹','collapse':'收起轨迹','file':'请求打开附件',
    'folder':'请求打开所在文件夹','log':'请求打开日志文件','older':'翻页至更早','newer':'翻页至较新',
    'path':'复制路径','number':'复制任务编号','copied':'复制成功','copyError':'复制失败，检查剪贴板权限',
    'show':'请求查看口令','hide':'隐藏口令','timeout':'口令自动隐藏','keyError':'口令查看失败，检查本机服务或 Windows 用户',
    'pageError':'页面执行异常，请刷新或从桌面重新打开','selectCopy':'复制所选内容',
}


def console_event(folder, event):
    import re
    if not isinstance(event,list) or len(event)!=4:
        raise ValueError()
    uid, at, action, ref = event
    if not (isinstance(uid,str) and re.fullmatch('[a-f0-9]{32}',uid) and type(at) is int
            and 0 < at < 4102444800000 and type(ref) is int and 0 <= ref < 2**53
            and isinstance(action,str) and action in ACTIONS):
        raise ValueError()
    stamp = time.strftime('%Y-%m-%d %H:%M:%S',time.localtime(at/1000))
    text = ACTIONS[action] + (f' #{ref}' if ref else '') + ' · 操作时间 ' + stamp
    level = 'WARN' if action.endswith('Error') else 'INFO'
    log(folder, '控制台', text, level, event_id=uid)


class KeyViewer:
    """Local-only, per-process viewer. No password in URLs, HTML or access logs."""
    def __init__(self, folder):
        from http.server import BaseHTTPRequestHandler, HTTPServer
        import secrets
        from threading import Thread
        import sealed
        import hmac
        secret = secrets.token_bytes(32)
        def ticket(job, rid):
            return hmac.digest(secret, f'{job}:{rid}'.encode('utf8'), 'sha256').hex()
        self.ticket = ticket

        policy_auth = secrets.token_urlsafe(32)
        event_auth = secrets.token_urlsafe(32)
        def access(text, level):
            try:
                log(folder, '控制台', text, level)
            except (sqlite3.Error,OSError):
                pass

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def setup(self):
                super().setup()
                self.connection.settimeout(3)

            def do_POST(self):
                if (self.path not in ('/','/events','/security','/default-key') or self.headers.get('Origin') != 'null' or
                        self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or
                        self.headers.get_content_type() != 'text/plain'):
                    return self.send_error(403)
                try:
                    size = int(self.headers.get('Content-Length', '0'))
                    if self.path == '/events':
                        if not 1 <= size <= 256:
                            raise ValueError()
                        auth, payload = self.rfile.read(size).decode('ascii').split(':',1)
                        if not secrets.compare_digest(auth,event_auth):
                            raise ValueError()
                        try:
                            console_event(folder,json.loads(payload))
                        except (sqlite3.Error,OSError):
                            return self.send_error(503)
                        self.send_response(204)
                        self.send_header('Access-Control-Allow-Origin','null')
                        self.send_header('Cache-Control','no-store')
                        self.end_headers()
                        return
                    if not 1 <= size <= 100:
                        raise ValueError()
                    if self.path in ('/security','/default-key'):
                        auth = self.rfile.read(size).decode('ascii')
                        return self.security(auth)
                    auth, job = self.rfile.read(size).decode('ascii').split(':')
                    if len(auth)!=64 or not job.isdecimal() or len(job)>18:
                        raise ValueError()
                except (ValueError,OverflowError):
                    access('本机请求被拒绝 · 无效票据或事件格式', 'WARN')
                    return self.send_error(403)
                try:
                    with closing(sqlite3.connect((folder/'queue.db').as_uri()+'?mode=ro', uri=True, timeout=1)) as db:
                        row = db.execute('SELECT h.protected,j.rid FROM crypto_history h JOIN jobs j ON j.rowid=h.job WHERE h.job=?', (int(job),)).fetchone()
                    if not row or not row[0] or not secrets.compare_digest(auth, ticket(job, row[1])):
                        access('查看口令被拒绝 · 记录或票据不匹配','WARN')
                        return self.send_error(403)
                    value = sealed.reveal(row[0]).encode('utf8')
                except (OSError, ValueError, sqlite3.Error) as exc:
                    from checks import reason
                    access(f'#{job} 口令读取失败 · '+reason(exc),'ERROR')
                    return self.send_error(403)
                access(f'#{job} 本机口令读取成功','INFO')
                self.respond(value)

            def security(self, auth):
                import guard
                import post
                from checks import reason
                if self.path == '/security' and not secrets.compare_digest(auth, policy_auth):
                    raise ValueError()
                try:
                    config = json.loads((folder/'settings.json').read_text(encoding='utf8'))
                    account = config['account']
                    if not isinstance(account,str) or not account:
                        raise ValueError()
                    key_ticket = ticket('default-key', account)
                    if self.path == '/default-key':
                        if not secrets.compare_digest(auth,key_ticket):
                            access('默认口令查看被拒绝 · 票据或账号不匹配','WARN')
                            return self.send_error(403)
                        key = sealed.default_key(account)
                        access('查看默认 ZIP 口令 · '+('读取成功' if key else '未设置或不可用'),'INFO')
                        return self.respond((key or '未设置或不可用').encode('utf8'))
                    # Whitelist the visible fields. Never send the settings object or credentials.
                    policy = dict(rules=guard.POLICY_LABELS, words=config.get('guard_words',''),
                                  prompt=post.guard_template(config), rate=post.rate_limit(config),
                                  cross=config.get('cross_mail')=='是', ticket=key_ticket,
                                  scope={'否':'不加密','仅附件':'仅附件加密','是':'附件和正文均加密'}[config.get('encrypt_reply','否')])
                except (OSError,ValueError,TypeError,KeyError) as exc:
                    access('安全设置读取失败 · '+reason(exc),'WARN')
                    return self.send_error(503)
                access('读取安全中心 · 只读','INFO')
                self.respond(json.dumps(policy,ensure_ascii=False).encode('utf8'))

            def respond(self, value):
                self.send_response(200)
                self.send_header('Content-Type','text/plain; charset=utf-8')
                self.send_header('Access-Control-Allow-Origin','null')
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Content-Length',str(len(value)))
                self.end_headers()
                self.wfile.write(value)

        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_port
        self.info = dict(port=self.port, events=event_auth, security=policy_auth)
        self.thread = Thread(target=self.server.serve_forever, args=(.1,), daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def publish_console(folder, viewer=None):
    from tempfile import TemporaryDirectory

    console = console_dir(folder)
    console.mkdir(exist_ok=True)
    # Stage every page before replacing the entry point, including on disk-full errors.
    with TemporaryDirectory(dir=console) as temp:
        staging = Path(temp)
        # Copy in short read transactions; HTML rendering never locks the live queue.
        with closing(sqlite3.connect(folder/'queue.db', timeout=2)) as src, closing(sqlite3.connect(staging/'queue.db')) as dst:
            deadline = time.monotonic() + 45
            def limit(status, remaining, total):
                if remaining and time.monotonic() > deadline:
                    raise TimeoutError('控制台快照超时')
            src.backup(dst,pages=128,progress=limit,sleep=.05)
        first = _render(staging, staging, full=True, attachments=folder / 'attachments', viewer=viewer)
        fresh = {page.name for page in staging.glob('*.html')}
        for page in list(staging.glob('*.html')):
            page.replace(console / page.name)
        for stale in list(console.glob('records-*.html')) + list(console.glob('tasks-*.html')):
            if stale.name not in fresh:
                stale.unlink(missing_ok=True)
        return console / first.name


def publish(folder, end=None):
    console = console_dir(folder)
    console.mkdir(exist_ok=True)
    return _render(folder, console, end)


def _event_rows(db, jobs, intakes, attachments_root):
    timeline, intake_events, attachments = [], [], []
    if jobs:
        lo, hi = min(jobs), max(jobs)
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='timeline'").fetchone():
            timeline = [dict(row) for row in db.execute(
                'SELECT * FROM timeline INDEXED BY by_job WHERE job BETWEEN ? AND ? ORDER BY seq DESC',
                (lo, hi))]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attachments'").fetchone():
            for a in db.execute(
                "SELECT job,direction,filename,content_type,size,sha256,stored FROM attachments WHERE job BETWEEN ? AND ? ORDER BY id",
                (lo, hi),
            ):
                item = dict(a)
                stored = item.get('stored') or ''
                path = (attachments_root / stored) if stored else None
                item['available'] = bool(path and path.is_file())
                item['path'] = ''
                item['url'] = ''
                item['folder_url'] = ''
                if path:
                    try:
                        resolved = path.resolve()
                        item['path'] = str(resolved)
                        item['url'] = resolved.as_uri()
                        item['folder_url'] = resolved.parent.as_uri()
                    except (OSError, ValueError):
                        item['path'] = str(path)
                attachments.append(item)
    if intakes and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intake_events'").fetchone():
        qs = ','.join('?' * len(intakes))
        intake_events = [dict(row) for row in db.execute(
            f'SELECT * FROM intake_events WHERE intake IN ({qs}) ORDER BY seq DESC', tuple(intakes))]
    return timeline, intake_events, attachments


def _parse_stamp(value):
    import datetime
    try:
        return datetime.datetime.fromisoformat(str(value))
    except Exception:
        return None


def _issue_categories(disposition, state, delivery, attempt=0, reply=None):
    """Single classification shared by console lists, filters and statistics."""
    cats = []
    if delivery == '投递失败':
        cats.append('投递失败')
    elif delivery == '投递未知':
        cats.append('投递未知')
    elif delivery == '待投递' and int(attempt or 0) > 0:
        cats.append('等待重试')
    if state in ('处理失败', '处理未知', '未提交', '已撤销'):
        cats.append(state)
    if disposition == '限流':
        if reply == '未发送':
            cats.append('限流提醒未发送')
        elif reply == '未知':
            cats.append('限流提醒未知')
    return cats


def _delivery_phase(delivery, attempt=0):
    if delivery == 'SMTP已接收':
        return '已回复'
    if delivery == '发送中':
        return '发送中'
    if delivery == '待投递':
        return f'等待重试（已失败 {attempt} 次）' if int(attempt or 0) > 0 else '待投递'
    if delivery == '投递失败':
        return '投递失败'
    if delivery == '投递未知':
        return '投递未知 · 待核实'
    if delivery == '取消':
        return '已取消'
    if delivery == '等待':
        return '排队中'
    return delivery or ''


def _derive_status(disposition=None, state=None, delivery=None, attempt=0, reply=None,
                   result_ready=False):
    """Latest observable lifecycle stage; updated on every new snapshot."""
    attempt = int(attempt or 0)
    if disposition == '已忽略':
        return '已忽略'
    if disposition == '限流':
        return {'SMTP已接收': '限流 · 已提醒', '未发送': '限流 · 提醒未发送',
                '未知': '限流 · 提醒状态未知'}.get(reply, '限流 · 已拦截')
    if disposition == '安全拦截' or state == '安全拦截':
        phase = _delivery_phase(delivery, attempt)
        return '安全拦截 · ' + (phase or '待处理')
    if state == '已收到':
        return '排队中'
    if state == '处理中':
        return '处理中'
    if state == '等待口令':
        phase = _delivery_phase(delivery, attempt)
        suffix = phase if phase in ('待投递', '发送中', '投递失败', '投递未知 · 待核实', '取消', '已取消') else ''
        if phase == '已回复':
            suffix = '提示已发出'
        elif phase.startswith('等待重试'):
            suffix = phase
        return '等待补充口令' + (' · ' + suffix if suffix else '')
    if state in ('未提交', '处理失败', '处理未知'):
        phase = _delivery_phase(delivery, attempt)
        if phase == '已回复':
            return state + ' · 说明已发出'
        if phase.startswith('等待重试'):
            return state + ' · 说明' + phase
        if phase in ('待投递', '发送中', '投递失败', '投递未知 · 待核实'):
            return state + ' · 说明' + phase
        return state
    if state == '已撤销':
        return '已撤销'
    if state == '已有答复':
        phase = _delivery_phase(delivery, attempt)
        if phase == '已回复':
            return '已回复'
        if phase == '待投递':
            return '答复待投递'
        if phase.startswith('等待重试'):
            return phase
        if phase == '发送中':
            return '回复发送中'
        if phase == '投递失败':
            return '投递失败 · 可重投' if result_ready else '投递失败'
        if phase == '投递未知 · 待核实':
            return phase
        return phase or '已有答复'
    if state:
        return _delivery_phase(delivery, attempt) and f'{state} · {_delivery_phase(delivery, attempt)}' or state
    return '收件处理中'


def _status_tone(disposition, state, delivery, attempt=0, reply=None, categories=None):
    categories = categories if categories is not None else _issue_categories(
        disposition, state, delivery, attempt, reply)
    if categories:
        if any(x in ('处理未知', '投递未知', '限流提醒未知') for x in categories):
            return 'warn'
        return 'error'
    if disposition == '安全拦截' or state == '安全拦截':
        return 'blocked'
    if disposition == '限流':
        return 'limited'
    if state == '已撤销' or disposition == '已忽略':
        return 'muted'
    if state == '已有答复' and delivery == 'SMTP已接收':
        return 'done'
    if state in ('已收到', '处理中') or delivery in ('等待', '待投递', '发送中'):
        return 'active'
    return 'task'


def _enrich_status(item):
    attempt = item.get('attempt') or 0
    cats = _issue_categories(item.get('disposition'), item.get('state'), item.get('delivery'),
                             attempt, item.get('reply'))
    item['categories'] = cats
    item['status'] = _derive_status(item.get('disposition'), item.get('state'), item.get('delivery'),
                                    attempt, item.get('reply'), bool(item.get('result_ready')))
    item['tone'] = _status_tone(item.get('disposition'), item.get('state'), item.get('delivery'),
                                attempt, item.get('reply'), cats)
    return item


def _stats(db, now=None):
    import datetime
    now = now or datetime.datetime.now()
    try:
        rows = db.execute("""
            SELECT i.id,i.stamp,i.owner,i.disposition,i.code,i.reply,i.replied,
                   j.rowid AS job,j.state,j.delivery,j.attempt,s.sent
            FROM intake i
            LEFT JOIN jobs j ON j.rowid=i.job
            LEFT JOIN (SELECT job,MIN(stamp) sent FROM timeline WHERE stage LIKE '%SMTP已接收%' GROUP BY job) s ON s.job=j.rowid
            ORDER BY i.id""").fetchall()
    except sqlite3.Error:
        rows = []

    prepared = []
    for r in rows:
        start = _parse_stamp(r['stamp'])
        disp = r['disposition'] or ''
        reply_ok = (disp in ('已建任务', '安全拦截') and r['delivery'] == 'SMTP已接收') or (
            disp == '限流' and r['reply'] == 'SMTP已接收')
        errors = (_issue_categories(disp, r['state'], r['delivery'], r['attempt'], r['reply'])
                  if r['job'] is not None else
                  (_issue_categories(disp, None, None, 0, r['reply']) if disp == '限流' else []))
        duration = None
        if reply_ok and start:
            sent = _parse_stamp(r['sent'] if r['job'] is not None else r['replied'])
            if sent:
                duration = max(0.0, (sent - start).total_seconds() * 1000)
        prepared.append(dict(
            stamp=r['stamp'], start=start, owner=r['owner'] or '', disp=disp,
            code=r['code'] or '', reply_ok=reply_ok, errors=errors, duration=duration,
        ))

    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    scopes = [
        ('today', midnight),
        ('7d', now - datetime.timedelta(days=7)),
        ('30d', now - datetime.timedelta(days=30)),
        ('all', None),
    ]

    def summarize(selected):
        data = dict(total=0, tasks=0, blocked=0, limited=0, replied=0, reply_rate=0.0,
                    blocked_rate=0.0, abnormal=0, avg_ms=None, dur_buckets=[0, 0, 0, 0],
                    by_disposition=[], by_security=[], by_error=[], top_senders=[])
        disp = {'已建任务': 0, '安全拦截': 0, '限流': 0}
        security = {}
        errors = {}
        senders = {}
        durations = []
        for item in selected:
            data['total'] += 1
            if item['disp'] in disp:
                disp[item['disp']] += 1
            if item['disp'] == '已建任务':
                data['tasks'] += 1
            elif item['disp'] == '安全拦截':
                data['blocked'] += 1
                key = (item['code'], item['code'].split('-')[0] if item['code'] else '')
                security[key] = security.get(key, 0) + 1
            elif item['disp'] == '限流':
                data['limited'] += 1
            if item['reply_ok']:
                data['replied'] += 1
            if item['errors']:
                data['abnormal'] += 1
                for err in item['errors']:
                    errors[err] = errors.get(err, 0) + 1
            if item['duration'] is not None:
                durations.append(item['duration'])
                ms = item['duration']
                bucket = 0 if ms < 30000 else 1 if ms < 120000 else 2 if ms < 600000 else 3
                data['dur_buckets'][bucket] += 1
            sender = senders.setdefault(item['owner'], dict(owner=item['owner'], total=0, replied=0, blocked=0, durs=[]))
            sender['total'] += 1
            if item['reply_ok']:
                sender['replied'] += 1
            if item['disp'] == '安全拦截':
                sender['blocked'] += 1
            if item['duration'] is not None:
                sender['durs'].append(item['duration'])
        expected = data['tasks'] + data['blocked'] + data['limited']
        data['reply_rate'] = round(data['replied'] * 100.0 / expected, 1) if expected else 0.0
        data['blocked_rate'] = round(data['blocked'] * 100.0 / data['total'], 1) if data['total'] else 0.0
        data['avg_ms'] = round(sum(durations) / len(durations)) if durations else None
        data['by_disposition'] = [{'name': k, 'n': v} for k, v in disp.items() if v]
        data['by_security'] = [
            {'code': code, 'category': cat, 'n': n}
            for (code, cat), n in sorted(security.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        ]
        data['by_error'] = [{'name': k, 'n': v} for k, v in sorted(errors.items(), key=lambda kv: -kv[1])]
        data['top_senders'] = [
            {'owner': s['owner'], 'total': s['total'], 'replied': s['replied'], 'blocked': s['blocked'],
             'avg_ms': round(sum(s['durs']) / len(s['durs'])) if s['durs'] else None}
            for s in sorted(senders.values(), key=lambda s: (-s['total'], s['owner']))[:10]
        ]
        return data

    result = {'scopes': {}, 'daily': []}
    for name, threshold in scopes:
        selected = [x for x in prepared if threshold is None or (x['start'] and x['start'] >= threshold)]
        result['scopes'][name] = summarize(selected)

    days = {}
    start_day = (now - datetime.timedelta(days=89)).date()
    for offset in range(90):
        day = (start_day + datetime.timedelta(days=offset)).isoformat()
        days[day] = dict(d=day, total=0, replied=0, blocked=0, limited=0)
    for item in prepared:
        if not item['start']:
            continue
        key = item['start'].date().isoformat()
        bucket = days.get(key)
        if bucket is None:
            continue
        bucket['total'] += 1
        if item['reply_ok']:
            bucket['replied'] += 1
        if item['disp'] == '安全拦截':
            bucket['blocked'] += 1
        elif item['disp'] == '限流':
            bucket['limited'] += 1
    result['daily'] = list(days.values())
    return result


def _intake_dict(row, attachments_root):
    item = dict(row)
    full = item.pop('full_question', None)
    if full is not None:
        item['task_question'] = full
    if item.get('email_text'):
        item['question'] = item['email_text']
    elif full is not None:
        item['question'] = full
    item['answer'] = item.pop('full_answer', None)
    return item


def _render(folder, console, end=None, *, full=False, attachments=None, viewer=None):
    from panel import PAGE
    from datetime import datetime

    now = datetime.now()
    first = console / ('records.html' if full else
                       'dashboard.html' if end is None else 'history.html')
    with closing(sqlite3.connect(folder / 'queue.db', timeout=2)) as db, db:
        init(db)
        db.execute('BEGIN' if full else 'BEGIN IMMEDIATE')
        db.row_factory = sqlite3.Row

        def rows(sql, args=()):
            return [dict(row) for row in db.execute(sql, args)]

        stats = _stats(db, now)
        files_root = attachments or (folder / 'attachments')
        payload = dict(
            full=full,
            page_kind='records' if full else ('dashboard' if end is None else 'history'),
            ops=rows('SELECT id,stamp,area,level,substr(detail,1,512) detail FROM ops ORDER BY id DESC LIMIT 250'),
            changes=rows('SELECT id,stamp,substr(detail,1,2048) detail FROM changes ORDER BY id DESC LIMIT 100'),
            stamp=now.strftime('%Y-%m-%d %H:%M:%S'),
            stats=stats,
            issues=[],
        )
        if full and viewer:
            payload['viewer'] = viewer.info
            PAGE = PAGE.replace("default-src 'none';", f"default-src 'none'; connect-src http://127.0.0.1:{viewer.port};")
        has_crypto = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crypto_history'").fetchone()
        def add_crypto(items, field):
            if not has_crypto:
                return
            ids = [i[field] for i in items if i.get(field)]
            records = {}
            for start in range(0, len(ids), 500):
                batch = ids[start:start+500]
                marks = ','.join('?' for _ in batch)
                for record in rows('SELECT h.job,h.incoming,h.scope,h.source,h.actual,h.protected IS NOT NULL AS available,j.rid '
                                   f'FROM crypto_history h JOIN jobs j ON j.rowid=h.job WHERE h.job IN ({marks})', batch):
                    rid = record.pop('rid')
                    if full and viewer and record['available']:
                        record['ticket'] = viewer.ticket(record['job'], rid)
                    records[record['job']] = record
            for item in items:
                item['crypto'] = records.get(item.get(field))
        task_body = 'a.question,a.answer' if full else 'substr(a.question,1,1601) question,substr(a.answer,1,3201) answer'
        has_jobs = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone())
        has_intake = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intake'").fetchone())
        if full:
            issues = []
            if has_jobs:
                for issue in rows("""SELECT j.rowid AS id,j.rowid AS job,i.id AS intake_id,
                    j.account,j.owner,substr(j.subject,1,256) subject,j.state,j.delivery,j.attempt,
                    i.disposition,i.reply,COALESCE(a.received,i.stamp) received,
                    (j.result IS NOT NULL) result_ready
                    FROM jobs j LEFT JOIN archive a ON a.job=j.rowid
                    LEFT JOIN intake i ON i.id=(SELECT MAX(i2.id) FROM intake i2 WHERE i2.job=j.rowid)
                    WHERE j.state IN ('处理失败','处理未知','未提交','已撤销')
                       OR j.delivery IN ('投递失败','投递未知')
                       OR (j.delivery='待投递' AND j.attempt>0)
                    ORDER BY j.rowid DESC"""):
                    cats = _issue_categories(issue.get('disposition'), issue.get('state'),
                                             issue.get('delivery'), issue.get('attempt'), issue.get('reply'))
                    if not cats:
                        continue
                    issue['categories'] = cats
                    issue['status'] = _derive_status(issue.get('disposition'), issue.get('state'),
                                                     issue.get('delivery'), issue.get('attempt'),
                                                     issue.get('reply'), bool(issue.get('result_ready')))
                    issue['tone'] = _status_tone(issue.get('disposition'), issue.get('state'),
                                                 issue.get('delivery'), issue.get('attempt'),
                                                 issue.get('reply'), cats)
                    issue['retryable'] = issue.get('delivery') == '投递失败' and bool(issue.get('result_ready'))
                    issues.append(issue)
            if has_intake:
                for issue in rows("""SELECT i.id AS intake_id,i.account,i.owner,
                    substr(i.subject,1,256) subject,i.stamp AS received,i.disposition,i.reply
                    FROM intake i LEFT JOIN jobs j ON j.rowid=i.job
                    WHERE j.rowid IS NULL AND i.disposition='限流' AND i.reply IN ('未发送','未知')"""):
                    cats = _issue_categories(issue.get('disposition'), None, None, 0, issue.get('reply'))
                    if not cats:
                        continue
                    issue.update(id=None, job=None, state=None, delivery=None, attempt=0,
                                 categories=cats,
                                 status=_derive_status(issue.get('disposition'), reply=issue.get('reply')),
                                 tone='warn' if issue.get('reply') == '未知' else 'error',
                                 retryable=False)
                    issues.append(issue)
            issues.sort(key=lambda x: (x.get('received') or '', x.get('intake_id') or 0), reverse=True)
            payload['issues'] = issues
        task_sql = f"""SELECT j.rowid AS id,j.account,j.owner,substr(j.subject,1,256) subject,
            j.sid,j.state,j.delivery,j.attempt,substr(j.mid,1,255) mid,substr(j.rid,1,255) rid,
            substr(j.parent,1,255) parent,a.received,{task_body},
            (SELECT email_text FROM intake i WHERE i.job=j.rowid ORDER BY i.id DESC LIMIT 1) email_text,
            (j.result IS NOT NULL) result_ready,
            (j.delivery='投递失败' AND j.result IS NOT NULL) retryable
            FROM jobs AS j CROSS JOIN archive AS a ON a.job=j.rowid
            WHERE j.rowid<=? AND j.state IS NOT '安全拦截' ORDER BY j.rowid DESC LIMIT ? OFFSET ?"""

        def task_page(limit, offset, where_end=None):
            if not has_jobs:
                return [], []
            items = rows(task_sql, (where_end if where_end is not None else 9223372036854775807, limit, offset))
            if not full:
                for job in items:
                    for k, n in [('question', 1600), ('answer', 3200)]:
                        if job.get(k) and len(job[k]) > n:
                            job[k] = job[k][:n] + '…【预览截断，请从桌面打开控制台查看全文】'
            jids = [j['id'] for j in items]
            timeline, _, files = _event_rows(db, jids, [], files_root)
            for job in items:
                job['attachments'] = [f for f in files if f['job'] == job['id']]
                _enrich_status(job)
            add_crypto(items, 'id')
            return items, timeline

        intake_sql = """SELECT i.*,j.state,j.delivery,j.attempt,j.sid,
            (j.result IS NOT NULL) result_ready,
            a.question AS full_question,a.answer AS full_answer
            FROM intake i LEFT JOIN jobs j ON j.rowid=i.job
            LEFT JOIN archive a ON a.job=i.job
            ORDER BY i.id DESC LIMIT ? OFFSET ?"""

        def intake_page(limit, offset):
            if not has_intake:
                return [], [], []
            items = [_intake_dict(r, attachments) for r in rows(intake_sql, (limit, offset))]
            iids = [x['id'] for x in items]
            jids = [x['job'] for x in items if x.get('job')]
            timeline, intake_events, files = _event_rows(db, jids, iids, files_root)
            sent = {e['job']: e['stamp'] for e in timeline if 'SMTP已接收' in (e['stage'] or '')}
            for item in items:
                if item.get('job') in sent:
                    item['replied'] = sent[item['job']]
                item['attachments'] = [f for f in files if f.get('job') == item.get('job')]
                _enrich_status(item)
            add_crypto(items, 'job')
            return items, timeline, intake_events

        if not full:
            limit = 100
            items, _ = task_page(limit, 0, end)
            intakes, timeline, intake_events = intake_page(limit, 0)
            payload.update(jobs=items, intakes=intakes, events=timeline, intake_events=intake_events,
                           more=False, older=None, newer=None)
            data = (json.dumps(payload, ensure_ascii=False).replace('<', r'\u003c')
                    .replace('>', r'\u003e').replace('&', r'\u0026'))
            atomic(first, PAGE.replace('@@DATA@@', data))
            return first

        log_file = log_path(files_root.parent)
        payload['log_url'] = log_file.resolve().as_uri() if log_file.is_file() else ''

        def embed(obj):
            return (json.dumps(obj, ensure_ascii=False).replace('<', r'\u003c')
                    .replace('>', r'\u003e').replace('&', r'\u0026'))

        # Unified console pages: each page carries both ledgers so tab
        # switches stay in-page (no reload, no scroll jump).
        # Size both columns before loading full bodies. Never split one row.
        from itertools import zip_longest
        intake_sizes = db.execute("""SELECT length(coalesce(a.question,i.question,'')) +
            length(coalesce(a.answer,'')) + length(coalesce(i.email_text,'')) FROM intake i LEFT JOIN archive a ON a.job=i.job
            ORDER BY i.id DESC""") if has_intake else ()
        task_sizes = db.execute("""SELECT length(coalesce(a.question,'')) + length(coalesce(a.answer,''))
            FROM jobs j JOIN archive a ON a.job=j.rowid WHERE j.state IS NOT '安全拦截'
            ORDER BY j.rowid DESC""") if has_jobs else ()
        sizes = []
        count = chars = 0
        for left, right in zip_longest(intake_sizes, task_sizes):
            size = (left[0] if left else 0) + (right[0] if right else 0)
            if count and (count >= PAGE_JOBS or chars + size > PAGE_CHARS):
                sizes.append(count)
                count = chars = 0
            count += 1
            chars += size
        sizes.append(count)
        offset = 0
        previous = None
        for page_no, per_page in enumerate(sizes, 1):
            intakes, intake_timeline, intake_events = intake_page(per_page, offset)
            items, job_timeline = task_page(per_page, offset)
            has_more = page_no < len(sizes)
            name = 'records.html' if page_no == 1 else f'records-{page_no}.html'
            page_path = console / name
            older = f'records-{page_no + 1}.html' if has_more else None
            seen = {e['seq'] for e in job_timeline}
            timeline = job_timeline + [e for e in intake_timeline if e['seq'] not in seen]
            payload.update(page_kind='records', intakes=intakes, jobs=items, events=timeline,
                           intake_events=intake_events, more=has_more, older=older, newer=previous)
            atomic(page_path, PAGE.replace('@@DATA@@', embed(payload)))
            if page_no == 1:
                # 兼容入口：同样的数据，默认选中「会话任务」
                atomic(console / 'tasks.html',
                       PAGE.replace('@@DATA@@', embed(dict(payload, page_kind='tasks'))))
            if not has_more:
                break
            previous, offset = name, offset + per_page
        return first


def settings(folder, old, new, mail_pw, api_pw):
    import getpass

    before = set(old.get("allow", []))
    after = set(new["allow"])
    changed = [
        k
        for k in (
            "account",
            "login",
            "imap",
            "imap_mode",
            "imap_port",
            "poll_seconds",
            "smtp",
            "smtp_mode",
            "smtp_port",
            "workspace",
            "opencode_path",
            "key",
            "mail_limit_mb",
            "rate_limit_pm",
            "encrypt_reply",
            "cross_mail",
            "guard_words",
            "guard_prompt",
        )
        if old.get(k) != new.get(k)
    ]
    brief = [
        f"保存成功 · 授权 {len(after)} · 新增 {len(after - before)} · 移除 {len(before - after)}"
    ]
    if changed:
        brief.append("变更字段：" + ", ".join(changed))
    if old.get('cross_mail', '否') != new.get('cross_mail', '否'):
        brief.append('跨邮箱续接：' + ('开启' if new.get('cross_mail') == '是' else '关闭'))
    if old.get('encrypt_reply','否') != new.get('encrypt_reply','否'):
        brief.append('普通来信回信：' + {'是':'附件和正文均加密','否':'不加密','仅附件':'仅附件加密'}[new.get('encrypt_reply','否')])
    if mail_pw:
        brief.append("邮箱密码已更新")
    if api_pw:
        brief.append("服务密码已更新")
    if old.get("guard_words", "") != new.get("guard_words", ""):
        def _words(value):
            return [x.strip() for x in str(value or "").splitlines() if x.strip()]
        before_w, after_w = _words(old.get("guard_words", "")), _words(new.get("guard_words", ""))
        brief.append(f"附加屏蔽词 {len(after_w)} 条（新增 {len(set(after_w) - set(before_w))}，移除 {len(set(before_w) - set(after_w))}）")
    if old.get("guard_prompt") != new.get("guard_prompt"):
        brief.append(f"安全提示词模板已更新（{len(str(new.get('guard_prompt') or ''))} 字）")
    if old.get("rate_limit_pm") != new.get("rate_limit_pm"):
        brief.append(f"发件人限流 {old.get('rate_limit_pm', 6)}→{new.get('rate_limit_pm', 6)} 封/分钟")
    text = " · ".join(brief)
    info = f"{getpass.getuser()} · {new['account']} · {text}"
    if after - before:
        info += " · 新增：" + ", ".join(sorted(after - before))
    if before - after:
        info += " · 移除：" + ", ".join(sorted(before - after))
    with closing(sqlite3.connect(folder / "queue.db", timeout=10)) as db, db:
        init(db)
        db.execute(
            "INSERT INTO changes VALUES(NULL,strftime('%Y-%m-%d %H:%M:%f','now','localtime'),?)",
            (info,),
        )
    log(folder, "设置", text)
