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


def log(folder, area, detail, level="INFO"):
    # Only application-owned strings go here, never protocol responses or message content.
    with closing(sqlite3.connect(folder / "queue.db", timeout=10)) as db, db:
        init(db)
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


# Background refreshes only project recent previews. Build full pages on demand.
PAGE_JOBS = 2000
PAGE_CHARS = 4_000_000


def publish_console(folder):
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
        first = _render(staging, staging, full=True, attachments=folder / 'attachments')
        for page in staging.glob('records-*.html'):
            page.replace(console / page.name)
        return first.replace(console / first.name)


def publish(folder, end=None):
    console = console_dir(folder)
    console.mkdir(exist_ok=True)
    return _render(folder, console, end)


def _render(folder, console, end=None, *, full=False, attachments=None):
    from panel import PAGE

    first = console / ('records.html' if full else
                       'dashboard.html' if end is None else 'history.html')
    with closing(sqlite3.connect(folder / 'queue.db', timeout=2)) as db, db:
        init(db)
        db.execute('BEGIN' if full else 'BEGIN IMMEDIATE')
        db.row_factory = sqlite3.Row

        def rows(sql, args=()):
            return [dict(row) for row in db.execute(sql, args)]

        payload = dict(full=full,
            ops=rows('SELECT id,stamp,area,level,substr(detail,1,512) detail FROM ops ORDER BY id DESC LIMIT 250'),
            changes=rows('SELECT id,stamp,substr(detail,1,2048) detail FROM changes ORDER BY id DESC LIMIT 100'),
            stamp=time.strftime('%Y-%m-%d %H:%M:%S'))
        records = iter(())
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='timeline'").fetchone():
            body = ('a.question,a.answer' if full else
                    'substr(a.question,1,1601) question,substr(a.answer,1,3201) answer')
            records = db.execute(f"""SELECT j.rowid AS id,j.account,j.owner,substr(j.subject,1,256) subject,
                j.sid,j.state,j.delivery,j.attempt,substr(j.mid,1,255) mid,substr(j.rid,1,255) rid,
                substr(j.parent,1,255) parent,a.received,{body},
                (j.delivery='投递失败' AND j.result IS NOT NULL) retryable
                FROM jobs AS j CROSS JOIN archive AS a ON a.job=j.rowid
                WHERE j.rowid<=? ORDER BY j.rowid DESC LIMIT ?""",
                (end if end is not None else 9223372036854775807, -1 if full else 101))
        row = next(records, None)
        page = first
        previous = None
        number = 1
        while True:
            jobs, events = [], []
            size = 0
            while row is not None:
                job = dict(row)
                size += len(job['question'] or '') + len(job['answer'] or '')
                if full and jobs and (size > PAGE_CHARS or len(jobs) >= PAGE_JOBS):
                    break
                if not full:
                    if len(jobs) >= 100:
                        break
                    for k, n in [('question', 1600), ('answer', 3200)]:
                        if job[k] and len(job[k]) > n:
                            job[k] = job[k][:n] + '…【预览截断，请从桌面打开控制台查看全文】'
                jobs.append(job)
                row = next(records, None)
            if jobs:
                events = rows('SELECT * FROM timeline INDEXED BY by_job WHERE job BETWEEN ? AND ? ORDER BY seq DESC LIMIT 1200', (jobs[-1]['id'], jobs[0]['id']))
                for job in jobs:
                    job['attachments'] = []
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attachments'").fetchone():
                    lo, hi = jobs[-1]['id'], jobs[0]['id']
                    for a in db.execute("SELECT job,direction,filename,content_type,size,sha256,stored FROM attachments WHERE job BETWEEN ? AND ? ORDER BY id", (lo, hi)):
                        item = dict(a)
                        stored = item.get('stored') or ''
                        path = (attachments or (folder / 'attachments')) / stored if stored else None
                        item['available'] = bool(path and path.is_file())
                        for job in jobs:
                            if job['id'] == item['job']:
                                job['attachments'].append({k: v for k, v in item.items() if k != 'job'})
                                break
            number += 1
            older = f'records-{number}.html' if full and row is not None else None
            payload.update(jobs=jobs, events=events, more=row is not None,
                           older=older, newer=previous)
            data = (json.dumps(payload, ensure_ascii=False).replace('<', r'\u003c')
                    .replace('>', r'\u003e').replace('&', r'\u0026'))
            atomic(page, PAGE.replace('@@DATA@@', data))
            if not older:
                return first
            previous, page = page.name, console / older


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
        )
        if old.get(k) != new.get(k)
    ]
    brief = [
        f"保存成功 · 授权 {len(after)} · 新增 {len(after - before)} · 移除 {len(before - after)}"
    ]
    if changed:
        brief.append("变更字段：" + ", ".join(changed))
    if mail_pw:
        brief.append("邮箱密码已更新")
    if api_pw:
        brief.append("服务密码已更新")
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