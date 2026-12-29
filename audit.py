"""Local console views and bounded diagnostic logs."""

import json
import re
import sqlite3
import time
from contextlib import closing, nullcontext
from contextvars import ContextVar
from threading import Lock
from functools import lru_cache
from pathlib import Path

from post import ATTACHMENT_REASONS

ROOT = Path(__file__).resolve().parent


LOG_LIMIT = 2 * 1024 * 1024
DB_LIMIT = 512 * 1024 * 1024


LOG_TABLES = {'task': 'task_ops', 'system': 'ops'}
TASK_AREAS = {'收件', '邮件', '任务', '附件', '恢复', '限流', '加密', '会话', '解析', '队列', '投递', '重投', '模型', '安全拦截'}


class Detail(str):
    """Business detail composed by CodePost itself for local logs.

    Only the application composes these strings (sender, subject, rule, paths);
    mail bodies, replies, credentials and raw exceptions never go through it.
    """



def log_kind(area, detail):
    # Self-checks share protocol names with job events, but never a job prefix.
    if area == 'OpenCode' and re.match(r'^#[0-9]+ 运行中 · 已耗时 ', detail):
        return 'system'
    if area in ('SMTP', 'OpenCode', 'IMAP'):
        return 'task' if detail.startswith(('#', '任务 #', '限流提醒 UID ', '流水 #')) else 'system'
    return 'task' if area in TASK_AREAS else 'system'


def log_path(folder, kind='system'):
    return folder / 'log' / ('CodePost.task.log' if kind == 'task' else 'CodePost.log')


def append_log(folder, line, kind='system'):
    # Called inside the ops write transaction: one rotator across GUI and worker.
    path = log_path(folder, kind)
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
        reasons.append(f'数据盘可用空间低于 256 MiB（当前 {free/1048576:.0f} MiB）；请释放磁盘空间，恢复后下一轮自动继续')
    if dbfile.exists() and dbfile.stat().st_size >= DB_LIMIT:
        reasons.append(f'主库 queue.db 达到 {DB_LIMIT//1048576} MiB 容量阈值（当前 {dbfile.stat().st_size/1048576:.1f} MiB）；直接点「数据存储 → 清理主库」，数据位置不变，不要删除 queue.db')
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
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='task_ops'").fetchone():
        # Classify pre-split history once. A savepoint also works inside a caller transaction.
        db.execute('SAVEPOINT split_ops')
        try:
            db.execute('CREATE TABLE IF NOT EXISTS task_ops(id INTEGER PRIMARY KEY,stamp TEXT,area TEXT,detail TEXT,level TEXT)')
            ids = [(i,) for i, area, detail in db.execute('SELECT id,area,detail FROM ops')
                   if log_kind(area, detail or '') == 'task']
            db.executemany('INSERT INTO task_ops SELECT * FROM ops WHERE id=?', ids)
            db.executemany('DELETE FROM ops WHERE id=?', ids)
        except Exception:
            db.execute('ROLLBACK TO split_ops')
            raise
        finally:
            db.execute('RELEASE split_ops')


def log(folder, area, detail, level="INFO", *, event_id=None):
    detail = re.sub(r'[\x00-\x1f\x7f]+',' ',str(detail))[:1024]
    if level in ('WARN', 'ERROR'):
        row = diagnostic_row('', '', area, detail, level)
        hint = row.get('hint')
        # Health transitions use exact labels. Enrich typed errors only.
        if row.get('error_type') and hint and hint not in detail:
            detail += ' · ' + hint
    # Only application-owned strings go here, never protocol responses or message content.
    with closing(sqlite3.connect(folder / "queue.db", timeout=10)) as db, db:
        init(db)
        if event_id:
            db.execute('CREATE TABLE IF NOT EXISTS console_events(id INTEGER PRIMARY KEY, event TEXT UNIQUE)')
            if not db.execute('INSERT OR IGNORE INTO console_events(event) VALUES(?)',(event_id,)).rowcount:
                return
            db.execute('DELETE FROM console_events WHERE id <= (SELECT max(id)-5000 FROM console_events)')
        kind = log_kind(area, detail)
        table = LOG_TABLES[kind]
        db.execute(
            f"INSERT INTO {table} VALUES(NULL,strftime('%Y-%m-%d %H:%M:%f','now','localtime'),?,?,?)",
            (area, detail, level),
        )
        db.execute(f"DELETE FROM {table} WHERE id <= (SELECT max(id)-5000 FROM {table})")
        stamp = db.execute(f"SELECT stamp FROM {table} ORDER BY id DESC LIMIT 1").fetchone()[
            0
        ]
        try:
            append_log(folder, f"{stamp}  {level:<5} {area} | {detail[:1024]}\n", kind)
        except OSError:
            pass  # SQLite remains authoritative if a viewer locks the log.


LOG_STAGES = TASK_AREAS | {'IMAP', 'SMTP', 'OpenCode', '后台', '设置', '控制台', '安全中心',
                           '帮助', '面板', '自检', '诊断', '心跳', '回环', '快照', '通信', '系统', '数据存储'}
# Console "运行与诊断": category filter and fixed page size.
DIAG_PAGE = 100
DIAG_CONFIG_AREAS = {'设置', '安全中心', '数据存储'}
DIAG_UI_AREAS = {'面板', '控制台', '帮助', '快照'}
DIAG_CATEGORIES = ('default', 'all', 'task', 'config', 'ops', 'ui')


def diag_category(area):
    if area in TASK_AREAS:
        return 'task'
    if area in DIAG_CONFIG_AREAS:
        return 'config'
    if area in DIAG_UI_AREAS:
        return 'ui'
    return 'ops'
LOG_LEVELS = {'INFO', 'WARN', 'ERROR'}
OUTCOMES = ('执行超时', '手动终止', '服务曾中断', '模型报告错误', '服务通信或结果处理异常', '前序会话状态异常', '会话创建失败',
            '运行中', '已接收', '安全拦截', '入队', '取出任务', '创建会话', '续接会话', '已定位会话',
            '收到回答', '处理失败', '处理异常', '开始投递', '回信打包完成', '回复成功', '回复失败',
            '回复状态未知', '未执行', '未回复', '未处理', '轮询完成', '收信中断', '通过', '已停止',
            '成功', '失败', '已保存', '超时', '已取消', '等待补充口令', '已启动')
ERROR_TYPES = {'SSLCertVerificationError', 'BrokenPipeError', 'TimeoutError', 'ValueError', 'RuntimeError', 'OSError', 'PermissionError', 'FileNotFoundError',
               'ConnectionError', 'ConnectionRefusedError', 'ConnectionResetError', 'SSLError', 'gaierror',
               'SMTPAuthenticationError', 'SMTPRecipientsRefused', 'SMTPResponseException', 'SMTPDataError',
               'SMTPServerDisconnected', 'OperationalError', 'IntegrityError', 'HttpFailure', 'NotSent',
               'ServiceExit', 'UIDError', 'ChannelError', 'BadZipFile', 'TimeoutExpired', 'error', 'abort'}
# Fixed, user-actionable labels for failures whose free-form details must not be logged.
SAFE_LABELS = tuple((reason, reason.split('，')[0]) for reason in ATTACHMENT_REASONS.values()) + (
    ('模型报告错误', '模型报告错误'),
    ('模型错误', '模型报告错误'),
    ('未找到 OpenCode CLI', '未找到 OpenCode CLI'),
    ('所选程序文件不存在或不是绝对路径', 'OpenCode 程序路径无效'),
    ('已选桌面主程序，但未找到随附 CLI', '桌面版缺少随附 CLI'),
    ('文件名或批处理路径不受支持', '不支持该程序文件'),
    ('无法识别 CLI 版本', '无法识别 CLI 版本'),
    ('session.list 返回格式异常', 'OpenCode 接口异常'),
    ('session.create 未返回有效会话编号', 'OpenCode 接口异常'),
    ('OpenCode 服务提前退出', 'OpenCode 服务提前退出'),
    ('健康检查未就绪', '健康检查未就绪'),
    ('API版本不兼容', 'API 版本不兼容'),
    ('不安全的批处理路径或参数', '批处理路径不安全'),
    ('stderr=未识别', 'OpenCode 启动未识别错误'),
    ('目标目录不是空目录', '目标目录不是空目录'),
    ('目标目录已有数据', '目标目录已有数据'),
    ('目录位于程序目录内', '目录位于程序目录内'),
    ('目录与原目录重叠', '目录与原目录重叠'),
    ('非本机绝对路径', '非本机绝对路径'),
    ('磁盘不可用', '磁盘不可用'),
    ('数据目录已变更', '数据目录已变更'),
    ('原数据库不可用', '原数据库不可用'),
    ('请先停止后台', '请先停止后台'),
    ('复制校验失败', '复制校验失败'),
    ('数据库完整性校验失败', '数据库完整性校验失败'),
    ('附件校验失败', '附件校验失败'),
    ('数据含链接', '数据含链接或重解析点'),
)


def _failure_hint(row):
    # Only fixed text, never server responses, paths or exception messages.
    name, ctx = row.get('error_type'), row['context']
    smtp, http = ctx.get('smtp_code'), ctx.get('code')
    if not name and row['level'] == 'ERROR' and row['outcome'] == '异常':
        action = {'SMTP':'核对发信连接、授权及服务器接收记录', 'IMAP':'核对收信连接、授权及轮询进度',
                  'OpenCode':'核对服务健康与对应会话', '投递':'先核对 SMTP 记录，不要盲目重发'}.get(row['stage'])
        return '未提供可安全显示的错误类型，请' + (action or '核对同一时间的前后事件')
    if name == 'SMTPAuthenticationError' or smtp in (530, 534, 535):
        return 'SMTP 认证失败，请核对发信账号、授权码及 SMTP 服务开关'
    if name == 'SMTPRecipientsRefused' or smtp in (550, 551, 553, 554):
        return '邮件被服务器拒绝，请核对收件地址与发信策略'
    if smtp == 552:
        return '服务器拒收，请核对邮件大小及邮箱容量'
    if smtp and 400 <= smtp < 500:
        return '邮件服务器暂时拒绝，请查看投递状态及后续重试记录'
    if name == 'HttpFailure':
        if http == 429:
            return '请求过于频繁，请核对服务限流与可用额度'
        if http in (401, 403):
            return '服务拒绝访问，请核对认证与接口权限'
        if http and 500 <= http < 600:
            return '服务端异常，请检查 OpenCode 及上游服务状态'
        return '接口请求失败，请核对服务地址及接口版本'
    if name == 'OperationalError' and ctx.get('sqlite_errorcode') in (5, 6):
        return '数据库忙或被锁定，请检查其他进程占用'
    if ctx.get('errno') == 28 or ctx.get('winerror') == 112 or ctx.get('sqlite_errorcode') == 13:
        return '磁盘空间不足，请检查数据盘余量'
    if name in ('TimeoutError', 'TimeoutExpired'):
        return '等待超时，请核对网络、服务状态和时限，先确认结果再操作'
    if name in ('SSLError', 'SSLCertVerificationError'):
        return 'TLS 验证或握手失败，请核对主机名、证书和系统时间'
    if name in ('ConnectionResetError', 'SMTPServerDisconnected', 'BrokenPipeError', 'abort'):
        return '连接中断，请核对网络与服务端记录，不能据此判断是否已提交'
    if name == 'error' and row['stage'] == 'IMAP':
        return 'IMAP 请求未通过，请核对当前收信步骤及邮箱服务权限'
    return {
        'PermissionError': '权限不足，请检查目录权限和文件占用',
        'FileNotFoundError': '文件不存在，请核对配置路径或附件是否被移动',
        'ConnectionRefusedError': '连接被拒绝，请核对服务是否启动及端口设置',
        'gaierror': '主机名解析失败，请检查服务器地址与 DNS',
        '模型报告错误': '请查看 OpenCode 对应会话及模型服务记录，核对是否已有产物',
        'SMTPDataError': '服务器拒绝邮件内容，请检查邮件大小和发送策略',
        'UIDError': '邮箱编号校验未通过，请核对邮箱状态与收信进度',
        'BadZipFile': '无法读取压缩包，请核对格式和文件完整性',
        'IntegrityError': '数据库约束冲突，请核对重复记录及关联关系',
        'NotSent': '本次未提交至邮件服务器，请核对连接和授权状态',
    }.get(name)


STORAGE_ACTIONS = {'迁移数据', '清理主库', '清理恢复'}
STORAGE_ERRORS = ERROR_TYPES | {'DatabaseError', 'FileExistsError', 'NotADirectoryError',
                                'IsADirectoryError', 'JSONDecodeError', 'UnicodeDecodeError', '异常'}


def storage_event(folder, action, stage, level='INFO', *, error=None, before=None, after=None):
    """Log only controlled metadata; never create a missing live database during recovery."""
    import storage
    if action not in STORAGE_ACTIONS or stage not in storage.LOG_STAGES or level not in LOG_LEVELS:
        return
    parts = [action, stage]
    if error is not None:
        name = type(error).__name__
        parts.append(name if name in STORAGE_ERRORS else '异常')
        if isinstance(error, ValueError) and error.args and isinstance(error.args[0], str):
            reason = storage.LOG_REASONS.get(error.args[0])
            if reason:
                parts.append(reason)
        for key in ('errno', 'winerror', 'sqlite_errorcode'):
            code = getattr(error, key, None)
            if type(code) is int and abs(code) <= 999999:
                parts.append(f'{key}={code}')
    for key, size in (('清理前', before), ('清理后', after)):
        if type(size) is int and 0 <= size < 2**63:
            parts.append(f'{key}={size}B')
    detail = ' · '.join(parts)
    from datetime import datetime
    stamp = datetime.now().isoformat(' ', timespec='milliseconds')
    try:
        append_log(folder, f'{stamp}  {level:<5} 数据存储 | {detail}\n')
    except OSError:
        pass


def _storage_diagnostic(row, text):
    # Historical detail is untrusted even if the current writer uses a fixed vocabulary.
    import storage
    parts = text.split(' · ')
    if len(parts) < 2 or parts[0] not in STORAGE_ACTIONS or parts[1] not in storage.LOG_STAGES:
        return row
    row['outcome'] = ' · '.join(parts[:2])
    for part in parts[2:]:
        if part in STORAGE_ERRORS:
            row['error_type'] = part
        elif part in storage.LOG_REASONS.values():
            row['reason'] = part
        elif re.fullmatch(r'(errno|winerror|sqlite_errorcode)=-?[0-9]{1,6}', part):
            key, value = part.split('=')
            row['context'][key] = int(value)
        elif re.fullmatch(r'清理[前后]=[0-9]{1,19}B', part):
            key, value = part.split('=')
            row['context'][key] = value
        else:
            break
    hint = _failure_hint(row)
    if hint:
        row['hint'] = hint
    return row


def diagnostic_row(kind, stamp, area, detail, level):
    # Never return a free-form substring. Only decode known prefixes, before any
    # subject, address, attachment name, model output or exception description.
    context = {}
    row = dict(kind=kind, time=stamp, stage=area if area in LOG_STAGES else '其他',
               level=level if level in LOG_LEVELS else 'UNKNOWN', context=context)
    text = detail if isinstance(detail, str) else ''
    if area == '数据存储':
        row['outcome'] = '记录'
        return _storage_diagnostic(row, text)
    ref = re.match(r'(流水 |任务 )?#([1-9][0-9]{0,17})(?: |$)', text)
    if ref and area in LOG_STAGES:
        row['intake' if ref[1] == '流水 ' else 'job'] = int(ref[2])
        text = text[ref.end():].removeprefix('· ')
    row['outcome'] = next((key for key in OUTCOMES if text.startswith(key)),
                          {'ERROR':'异常', 'WARN':'警告'}.get(level, '记录'))
    if area in ('设置','后台'):
        # Older releases recorded storage events under general settings or worker.
        first = text.partition(' · ')[0]
        if first in {'开始迁移数据', '取消迁移数据', '取消清理主库', '清理主库完成',
                     '数据已校验并切换，原目录保留', '迁移数据失败', '清理主库失败', '恢复启动失败'}:
            row['outcome'] = first
    elif area == '控制台':
        action = text.partition(' · ')[0]
        if action in ACTIONS.values():
            row['outcome'] = action
    received = re.match(r'已接收 · 流水 #([0-9]{1,18}) · UID ([0-9]{1,10})(?: |$)', text)
    if area == '收件' and received:
        row['intake'], context['uid'] = map(int, received.groups())
    attempt = re.match(r'开始投递 · 第 ([0-9]{1,3}) 次', text)
    if area == 'SMTP' and attempt:
        context['attempt'] = int(attempt[1])
    duration = re.match(r'(?:收到回答 · ([0-9]{1,6})\.([0-9]{2})s|通过 · ([0-9]{1,9}) ms)', text)
    heartbeat = re.fullmatch(r'运行中 · 已耗时 ([0-9]{1,8}) 秒 · 上限 ([0-9]{1,3}) 分钟', text)
    if not heartbeat and ref and ref[1] == '任务 ':
        heartbeat = re.match(r'[^。]{1,16}。实际耗时：([0-9]{1,8}) 秒；上限：([0-9]{1,3}) 分钟。', text)
    if heartbeat and area == 'OpenCode':
        context['elapsed_seconds'], context['limit_minutes'] = map(int, heartbeat.groups())
    if duration:
        context['elapsed_ms'] = int(duration[3]) if duration[3] else int(duration[1]+duration[2])*10
    if level in ('WARN', 'ERROR'):
        # Do not scan inside stringified objects, filenames, or exception text.
        prefix = re.match(r'(?:(?:回复失败 · 是否回复：否|回复状态未知 · 是否回复：不确定|处理异常|处理压缩包失败|'
                          r'无法准备回信密钥|本轮失败|调度中断|回信加密失败，已停止投递，不发送明文|'
                          r'提醒未发送，不重试|提醒提交状态未知，不重试|附件保存失败|'
                          r'收信中断 · 阶段：[^·]{1,40}|收信中断|异常|警告|回复失败|回复状态未知|[^·]{1,30} ?失败) · )?(?:原因：)?', text)
        remainder = text[prefix.end():]
        name, *codes = remainder.split(' · ', 6)
        if name in ERROR_TYPES:
            row['error_type'] = name
            for code in codes:
                match = re.fullmatch(r'(errno|winerror|smtp_code|sqlite_errorcode|verify_code|code)=(-?[0-9]{1,6})', code)
                if not match:
                    break
                context[match[1]] = int(match[2])
        else:
            label = next((out for mark, out in SAFE_LABELS if mark in text), None)
            if label:
                row['error_type'] = label
        hint = _failure_hint(row)
        if hint:
            row['hint'] = hint
    return row


@lru_cache(maxsize=4)
def _storage_lines(path, mtime, size, inode):
    # Desktop polls frequently. Re-read only files changed since the last pass.
    marker = '数据存储 | '.encode('utf8')
    with path.open('rb') as stream:
        raw = stream.read(LOG_LIMIT + 4096)
    return tuple(line for line in raw.splitlines() if marker in line) if marker in raw else ()


def storage_records(folder):
    # During a failed cleanup even adding an ops row would change the source DB.
    # Read only fixed-format storage events from bounded system log rotations.
    import storage
    path = log_path(folder)
    if not path.parent.is_dir() or path.parent.resolve() != folder.resolve() / 'log':
        return
    pattern = re.compile(r'([0-9-]{10} [0-9:]{8}\.[0-9]{3})  (INFO |WARN |ERROR) 数据存储 \| (.{1,512})')
    for suffix in ('.2', '.1', ''):
        file = path.with_name(path.name + suffix)
        try:
            if not storage._safe(file):
                continue
            info = file.stat()
            lines = _storage_lines(file, info.st_mtime_ns, info.st_size, info.st_ino)
        except (OSError, ValueError):
            continue
        for line in lines:
            match = pattern.fullmatch(line.decode('utf8', errors='replace'))
            if match:
                stamp, severity, text = match.groups()
                row = diagnostic_row('system', stamp, '数据存储', text, severity.strip())
                if row['outcome'] != '记录':
                    fields = [row['outcome']]
                    fields.extend(row[k] for k in ('error_type', 'reason') if k in row)
                    fields.extend(f'{k}={v}' for k,v in row['context'].items())
                    yield stamp, '数据存储', ' · '.join(fields), severity.strip()


def export_logs(folder, data):
    from datetime import date
    if not isinstance(data, dict):
        raise ValueError('Invalid filters')
    start, end, job, level = (data.get(k, '') for k in ('start', 'end', 'job', 'level'))
    selected, query, bad = data.get('kind'), data.get('q', ''), data.get('bad', False)
    if ('kind' in data and selected not in ('', 'task', 'system')) or not isinstance(query, str) or type(bad) is not bool:
        raise ValueError('Invalid selection')
    query = query.strip().lower()
    for day in (start, end):
        if not isinstance(day, str) or (day and date.fromisoformat(day).isoformat() != day):
            raise ValueError('Invalid date')
    if start and end and start > end:
        raise ValueError('Invalid interval')
    if not isinstance(level, str) or (level and level not in LOG_LEVELS):
        raise ValueError('Invalid level')
    if job != '':
        if not re.fullmatch(r'#?[1-9][0-9]{0,17}', str(job)):
            raise ValueError('Invalid job')
        job = int(str(job).lstrip('#'))
    from collections import Counter
    rows, records = [], []
    try:
        # Export is a reader, even for missing/legacy/broken databases. Never init.
        uri = (folder / 'queue.db').resolve().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=.15)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('BEGIN')
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if any(table not in tables for kind, table in LOG_TABLES.items() if not selected or kind == selected):
                records.append(('system', _diagnostic_stamp(), '诊断', '主库部分不可用 · 缺少日志表 · category=schema；独立日志仍已收集', 'ERROR'))
            for kind, table in LOG_TABLES.items():
                if (not selected or selected == kind) and table in tables:
                    records.extend((kind, *r) for r in db.execute(f'SELECT stamp,area,detail,level FROM {table} ORDER BY id'))
    except (sqlite3.Error, OSError) as exc:
        fields = console_error(exc, 'export_db')
        detail = '主库部分不可用 · 独立日志仍已收集 · ' + ' · '.join(f'{k}={v}' for k,v in fields.items())
        records.append(('system', _diagnostic_stamp(), '诊断', detail, 'ERROR'))
    mirrors = Counter(records)
    def add_file(record):
        if mirrors[record]:
            mirrors[record] -= 1
        else:
            records.append(record)
    # Already sanitized local logs survive unavailable DBs and include rotations.
    for kind in LOG_TABLES:
        if selected and selected != kind:
            continue
        path = log_path(folder, kind)
        for suffix in ('.2', '.1', ''):
            for line in _bounded_lines(path.with_name(path.name + suffix)):
                match = re.fullmatch(r'([0-9-]{10} [0-9:]{8}(?:\.[0-9]{1,6})?) +(?:)(INFO|WARN|ERROR) +([^|]{1,40}) \| (.{0,2048})', line)
                if match and match[3] in LOG_STAGES and match[3] != '数据存储':
                    stamp, severity, area, detail = match.groups()
                    add_file((kind, stamp, area, detail, severity))
        if kind == 'system':
            for stamp, area, detail, severity in storage_records(folder):
                add_file((kind, stamp, area, detail, severity))
    if selected != 'task':
        for suffix in ('.1', ''):
            path = folder / 'log' / ('CodePost.console.jsonl' + suffix)
            for line in _bounded_lines(path):
                try:
                    item = _diagnostic_export(json.loads(line))
                except (ValueError, TypeError, KeyError, OverflowError):
                    continue
                if item:
                    records.append(('system', item['stamp'], '诊断', item['detail'], item['level']))
        mirrors.update(r for r in records if r[2] == '诊断')
        for suffix in ('.1', ''):
            for line in _bounded_lines(folder / 'log' / ('CodePost.diagnostic.log' + suffix)):
                item = _diagnostic_text(line)
                if item:
                    add_file(('system', item['stamp'], '诊断', item['detail'], item['level']))
    for kind, stamp, area, detail, severity in records:
        if selected and kind != selected:
            continue
        if not isinstance(stamp, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?', stamp):
            continue
        day = stamp[:10]
        if ((start and day < start) or (end and day > end) or (level and severity != level)
                or (bad and severity == 'INFO')
                or (query and query not in f'{area} · {str(detail)[:512]}'.lower())
                or (job and not re.match(rf'^(?:任务 )?#{job}(?: |$)', detail or ''))):
            continue
        row = diagnostic_row(kind, stamp, area, detail, severity)
        row['detail'] = str(detail)
        rows.append(row)
    return sorted(rows, key=lambda row: row['time'])


def export_text(folder, data):
    import platform
    from desk import VERSION
    rows = export_logs(folder, data)
    if not rows:
        return ''
    header = (f'CodePost {VERSION} · 平台 {platform.system()} {platform.release()} · Python {platform.python_version()}\r\n'
              '诊断归属：system（系统日志）；默认全部含前后端及后台诊断。记录按时间排序；request_id 关联前后端。\r\n'
              '隐私复核：可能含地址、截断主题及配置路径；发送前请复核。不含正文、凭据或临时网址。\r\n')
    return header + ''.join(log_line(row) + '\r\n' for row in rows)


def log_line(row):
    """One line per exported record, keeping the panel's troubleshooting detail."""
    detail = row.get('detail')
    if isinstance(detail, str) and detail.strip():
        detail = re.sub(r'[\r\n]+', ' ', detail).strip()
        return f"{row['time']}  {str(row['level']):<5} {row['stage']} | {detail}"
    parts = [row['time'], row['level'], row['stage']]
    for key, prefix in (('job', '#'), ('intake', '流水#')):
        if key in row:
            parts.append(prefix + str(row[key]))
    parts.append(row['outcome'])
    for key in ('error_type','reason'):
        if row.get(key):
            parts.append(row[key])
    parts.extend(f'{key}={value}' for key, value in row['context'].items())
    if row.get('hint'):
        parts.append(row['hint'])
    return ' '.join(parts)


PAGE_JOBS = 2000
PAGE_CHARS = 4_000_000
# Live JSON duplicates bodies across the two ledgers. Fall back to API
# pagination rather than returning a truncated history as a complete one.
LIVE_BODY_LIMIT = 64 * 1024 * 1024


# Only fixed action identifiers and numeric references cross the browser boundary.
ACTIONS = {
    'pinned':'调整置顶','favorite':'调整收藏','title':'修改会话名','searchPage':'翻页检索','labelError':'整理会话失败',
    'closeInbox':'关闭扫描结果','preview':'查看候选正文','previewError':'候选正文读取失败',
    'stopJob':'确认终止任务','keepJob':'取消终止','stopAccepted':'已受理终止请求','stopDenied':'未受理终止请求',
    'logKind':'切换日志类别','logJob':'日志任务筛选','logLevel':'日志级别筛选',
    'exportLogs':'请求导出所选日志','exportReady':'所选日志下载已请求','exportError':'所选日志导出失败','exportEmpty':'导出无匹配日志',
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


# Request diagnostics are independent of queue.db: never invalidate facts revisions.
_console_trace: ContextVar['_RequestTrace | None'] = ContextVar('console_trace', default=None)
_console_log_lock = Lock()


def console_error(exc, stage):
    """Classify locally, emitting only fixed labels and integer OS/SQLite codes."""
    import imaplib
    import smtplib
    import socket
    import ssl
    code = getattr(exc, 'sqlite_errorcode', None)
    base = code & 255 if type(code) is int else None
    if isinstance(exc, sqlite3.Error):
        category = {5: 'sqlite_busy', 6: 'sqlite_locked', 9: 'query_timeout',
                    8: 'file_permission', 10: 'file_io', 11: 'sqlite_corrupt',
                    14: 'file_open', 26: 'sqlite_format', 17: 'schema'}.get(base, 'sqlite_other')
        if base == 1:
            category = 'schema'
        kind = 'SQLiteError'
    elif isinstance(exc, smtplib.SMTPException):
        category, kind = 'smtp', 'SMTPError'
    elif isinstance(exc, imaplib.IMAP4.error):
        category, kind = 'imap', 'IMAPError'
    elif isinstance(exc, TimeoutError):
        category, kind = 'timeout', 'TimeoutError'
    elif isinstance(exc, PermissionError):
        category, kind = 'file_permission', 'PermissionError'
    elif isinstance(exc, socket.gaierror):
        category, kind = 'dns', 'NetworkError'
    elif isinstance(exc, ssl.SSLCertVerificationError):
        category, kind = 'tls_certificate', 'TLSCertificateError'
    elif isinstance(exc, ssl.SSLError):
        category, kind = 'tls', 'TLSError'
    elif isinstance(exc, ConnectionError) and stage != 'response':
        category, kind = 'network', 'NetworkError'
    elif isinstance(exc, OSError):
        category, kind = ('response_io' if stage == 'response' else 'file_io'), 'OSError'
    elif stage == 'json':
        category, kind = 'serialization', 'SerializationError'
    elif stage in ('validation', 'dispatch') and isinstance(exc, (ValueError, OverflowError, RecursionError)):
        category, kind = 'invalid_request', 'ValidationError'
    else:
        category, kind = 'unknown', 'Exception'
    fields = dict(category=category, error_type=kind)
    for key in ('errno', 'winerror', 'sqlite_errorcode', 'smtp_code', 'verify_code'):
        value = getattr(exc, key, None)
        if type(value) is int:
            fields[key] = value
    return fields


def console_failure(exc):
    trace = _console_trace.get()
    if trace:
        trace.failure = console_error(exc, trace.current)
        trace.failure_stage = trace.current


def console_stage(name):
    trace = _console_trace.get()
    if trace:
        trace.stage(name)


def _diagnostic_stamp():
    from datetime import datetime
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]


def _bounded_lines(path):
    # Never follow redirected log paths; tolerate partial final writes/rotations.
    if path.parent.is_symlink() or path.is_symlink():
        return
    try:
        with path.open('rb') as stream:
            raw = stream.read(LOG_LIMIT + 65536)
        for line in raw.splitlines():
            if len(line) <= 32768:
                yield line.decode('utf8', errors='replace')
    except OSError:
        return


DIAGNOSTIC_ACTIONS = set(('view facts status diag search round label recover resolution export scan preview enqueue folder log other '
                          'client_view client_facts client_status client_other worker console_open imap admission execution smtp stop desktop').split())
DIAGNOSTIC_STAGES = set(('validation cache_wait db_monitor db_connect snapshot query statistics assembly logs query_assembly '
                         'stats_timings stats_rows stats_status stats_prepare stats_scopes stats_daily stats_cache_hit facts_unchanged facts_paged '
                         'json response dispatch settings_read queue_read fetch http parse validate render '
                         'client_fetch client_http client_parse client_validate client_render '
                         'budget_intake budget_archive budget_timeline budget_intake_events budget_attachments '
                         'labels changes health recovery_links exceptions challenges resolutions outbound_blocks '
                         'crypto attachment_warnings issues page_sizes task_rows intake_rows event_rows enrichment '
                         'identity diagnostic_ignored admission_denied dedup body reservation reference rate guard attachments queued '
                         'config credential service admission_lock database preflight pool poll publish close '
                         'browser server connect tls login submit done capacity_wait claim_wait session_wait reference_wait delivery_wait '
                         'claim model send select cursor search headers intake commit startup shutdown').split())
DIAGNOSTIC_CATEGORIES = set(('sqlite_busy sqlite_locked query_timeout file_permission file_io sqlite_corrupt file_open sqlite_format schema sqlite_other '
                             'timeout response_io serialization invalid_request unknown smtp imap dns network tls tls_certificate').split()) | {'client_'+s for s in ('fetch','http','parse','validate','render')}


def _diagnostic_export(row):
    if not isinstance(row, dict) or row.get('action') not in DIAGNOSTIC_ACTIONS:
        return None
    rid = row.get('request_id')
    if not isinstance(rid, str) or not re.fullmatch('[a-f0-9]{32}', rid):
        return None
    stage = row.get('stage')
    if stage not in DIAGNOSTIC_STAGES or row.get('result') not in ('start','ok','error'):
        return None
    def duration(value):
        return f'{value:.3f}'.rstrip('0').rstrip('.') if type(value) in (int, float) and 0 <= value <= 1e12 else '0'
    prefix = f"#{row['job']} " if type(row.get('job')) is int and row['job'] > 0 else ''
    parts = [prefix + f"action={row['action']}", f'request_id={rid}', f'stage={stage}',
             f"result={row['result']}", f"ms={duration(row.get('ms'))}"]
    if isinstance(row.get('parent_id'), str) and re.fullmatch('[a-f0-9]{32}', row['parent_id']):
        parts.append('parent_id=' + row['parent_id'])
    if type(row.get('intake')) is int and row['intake'] > 0:
        parts.append(f"流水#{row['intake']}")
    if 'wait_ms' in row:
        parts.append('wait_ms=' + (duration(row['wait_ms']) if type(row['wait_ms']) in (int, float) else 'unavailable'))
    if row.get('recovered') is True:
        parts.append('恢复')
    if row.get('category') in DIAGNOSTIC_CATEGORIES:
        parts.append('category=' + row['category'])
    if row.get('error_type') in ('SQLiteError','TimeoutError','PermissionError','OSError','SerializationError','ValidationError','Exception','ClientError','SMTPError','IMAPError','NetworkError','TLSError','TLSCertificateError'):
        parts.append('error_type=' + row['error_type'])
    for key in ('errno','winerror','sqlite_errorcode','smtp_code','verify_code'):
        if type(row.get(key)) is int:
            parts.append(f'{key}={row[key]}')
    for step in row.get('steps', [])[:96]:
        if isinstance(step, dict) and step.get('stage') in DIAGNOSTIC_STAGES and step.get('result') in ('start','ok','error'):
            parts.append(f"{step['stage']}:{step['result']}:{duration(step.get('ms'))}ms")
    return dict(stamp=row['stamp'], detail=' · '.join(parts), level='ERROR' if row['result'] == 'error' else 'INFO')


def _diagnostic_text(line):
    match = re.fullmatch(r'([0-9-]{10} [0-9:.]{8,15}) +(INFO|ERROR) +诊断 \| (.{1,24000})', line)
    if not match:
        return None
    row = dict(stamp=match[1], steps=[])
    for part in match[3].split(' · '):
        job = re.match(r'^#([1-9][0-9]{0,17}) (.*)', part)
        if job:
            row['job'], part = int(job[1]), job[2]
        if part == '恢复':
            row['recovered'] = True
        elif part.startswith('流水#') and re.fullmatch(r'[1-9][0-9]{0,17}', part[3:]):
            row['intake'] = int(part[3:])
        elif '=' in part:
            key, value = part.split('=', 1)
            if key in ('action','request_id','parent_id','stage','result','category','error_type'):
                row[key] = value
            elif key == 'wait_ms' and value == 'unavailable':
                row[key] = None
            elif key in ('ms','wait_ms') and re.fullmatch(r'[0-9.]{1,24}', value):
                try:
                    row[key] = float(value)
                except ValueError:
                    pass
            elif key in ('errno','winerror','sqlite_errorcode','smtp_code','verify_code') and re.fullmatch(r'-?[0-9]{1,12}', value):
                row[key] = int(value)
        else:
            step = re.fullmatch(r'([a-z_]+):(ok|error|start):([0-9.]+)ms', part)
            if step and step[1] in DIAGNOSTIC_STAGES:
                try:
                    row['steps'].append(dict(stage=step[1], result=step[2], ms=float(step[3])))
                except ValueError:
                    pass
    return _diagnostic_export(row)


def _write_diagnostic(folder, row):
    # One cross-process rotator for desktop + worker; no database dependency.
    # Critical section contains only bounded local file I/O, never network/SQL.
    import os
    try:
        with _console_log_lock:
            root = folder / 'log'
            if root.is_symlink():
                return
            root.mkdir(exist_ok=True)
            lockfile = root / '.diagnostic.lock'
            if lockfile.is_symlink():
                return
            with lockfile.open('a+b') as gate:
                if os.name == 'nt':
                    import msvcrt
                    # Windows mandatory byte locks forbid even reading byte 0
                    # before ownership. Size metadata is safe while another
                    # process owns the gate; append initialization needs no read.
                    if os.fstat(gate.fileno()).st_size == 0:
                        gate.write(b'\n'); gate.flush()
                    gate.seek(0)
                    msvcrt.locking(gate.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(gate, fcntl.LOCK_EX)
                try:
                    item = _diagnostic_export(row)
                    if not item:
                        return
                    for name, line in (
                            ('CodePost.console.jsonl', json.dumps(row, ensure_ascii=True) + '\n'),
                            ('CodePost.diagnostic.log', f"{item['stamp']}  {item['level']:<5} 诊断 | {item['detail']}\n")):
                        path = root / name
                        previous = path.with_name(name + '.1')
                        if path.is_symlink() or previous.is_symlink():
                            continue
                        try:
                            if path.exists() and path.stat().st_size + len(line.encode('utf8')) > LOG_LIMIT:
                                path.replace(previous)
                            with path.open('a', encoding='utf8') as stream:
                                stream.write(line)
                        except OSError:
                            continue
                finally:
                    if os.name == 'nt':
                        gate.seek(0)
                        msvcrt.locking(gate.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        fcntl.flock(gate, fcntl.LOCK_UN)
    except Exception:
        # Logging failure must never mask the operation's original exception.
        pass


class _RequestTrace:
    def __init__(self, folder, action, request_id, samples, *, job=None):
        self.folder, self.action, self.request_id, self.samples = folder, action, request_id, samples
        self.job = job
        self.intake = None
        self.started = self.tick = time.monotonic()
        self.current = 'validation'
        self.steps = []
        self.failure = None
        self.failure_stage = None
        parent = _console_trace.get()
        self.parent_id = parent.request_id if parent else None
        self.token = _console_trace.set(self)
        self._start()

    def _start(self):
        _write_diagnostic(self.folder, dict(request_id=self.request_id, parent_id=self.parent_id, action=self.action,
                          job=self.job, intake=self.intake, stage=self.current, ms=0, result='start', stamp=_diagnostic_stamp()))

    def stage(self, name):
        now = time.monotonic()
        self.steps.append(dict(stage=self.current, ms=round((now-self.tick)*1000, 3), result='ok'))
        self.steps = self.steps[-96:]
        # Checkpoint completed stage as well as entry to the next (a blocked stage
        # is visible even if the process never reaches finish).
        _write_diagnostic(self.folder, dict(request_id=self.request_id, parent_id=self.parent_id, action=self.action, job=self.job,
                          stage=self.current, ms=self.steps[-1]['ms'], result='ok', stamp=_diagnostic_stamp()))
        self.tick, self.current = now, name
        self._start()

    def finish(self, exc=None, *, client=False):
        now = time.monotonic()
        failed = bool(exc) or self.failure is not None
        self.steps.append(dict(stage=self.current, ms=round((now-self.tick)*1000, 3), result='error' if failed else 'ok'))
        row = dict(request_id=self.request_id, parent_id=self.parent_id, action=self.action, stage=self.failure_stage or self.current, job=self.job, intake=self.intake,
                   ms=round((now-self.started)*1000, 3), result='error' if failed else 'ok',
                   steps=self.steps[-96:], stamp=_diagnostic_stamp())
        if failed:
            row.update(self.failure or console_error(exc, self.current))
            if client:
                row.update(category=self.current, error_type='ClientError')
        _console_trace.reset(self.token)
        with _console_log_lock:
            _, previous_failed = self.samples.get(self.action, (0, False))
            row['recovered'] = previous_failed and not failed
            self.samples[self.action] = (now, failed)
        # No normal-request sampling: every trace, error, slow phase and recovery
        # survives until the bounded rotations expire, without facts writes.
        _write_diagnostic(self.folder, row)
        return row


class Diagnostic:
    """Code-owned phases only; no business fields or exception strings accepted."""
    def __init__(self, folder, action, *, job=None):
        import secrets
        self.trace = _RequestTrace(folder, action, secrets.token_hex(16), {}, job=job)

    def __enter__(self):
        return self.trace

    def __exit__(self, kind, exc, tb):
        self.trace.finish(exc)
        return False


class KeyViewer:
    """Local-only, per-process viewer. No password in URLs, HTML or access logs."""
    def __init__(self, folder):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import re
        import secrets
        from threading import Thread
        import sealed
        import hmac
        secret = secrets.token_bytes(32)
        def ticket(job, rid):
            return hmac.digest(secret, f'{job}:{rid}'.encode('utf8'), 'sha256').hex()
        self.ticket = ticket

        from inbox_console import Console
        commands = Console(folder)
        commands.viewer = self
        self._console_cache = _ConsoleCache()
        prefix = '/' + secrets.token_urlsafe(32) + '/'
        policy_auth = secrets.token_urlsafe(32)
        event_auth = secrets.token_urlsafe(32)
        samples = {}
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

            def local(self):
                return self.headers.get_all('Host') == [authority]

            def do_GET(self):
                if not self.local() or not self.path.startswith(prefix):
                    return self.send_error(403)
                name = self.path[len(prefix):]
                match = re.fullmatch(r'attachment/([1-9][0-9]{0,18})', name)
                if match:
                    import shutil, os
                    from urllib.parse import quote
                    try:
                        path = commands.attachment(int(match[1]))
                        stream = path.open('rb')
                    except (OSError, ValueError, sqlite3.Error):
                        return self.send_error(403)
                    with stream:
                        self.send_response(200)
                        self.send_header('Content-Type','application/octet-stream')
                        self.send_header('Content-Disposition',"attachment; filename*=UTF-8''" + quote(path.name))
                        self.send_header('Content-Length',str(os.fstat(stream.fileno()).st_size))
                        self.send_header('Cache-Control','no-store')
                        self.send_header('X-Content-Type-Options','nosniff')
                        self.send_header('Content-Security-Policy',"sandbox; default-src 'none'")
                        self.end_headers()
                        shutil.copyfileobj(stream, self.wfile)
                    return
                if self.headers.get_all('Origin') not in (None, ['http://' + authority]):
                    return self.send_error(403)
                match = re.fullmatch(r'(view|index\.html)(?:\?page=([1-9][0-9]{0,8}))?', name)
                if match and match[1] == 'view':
                    if commands.closed.is_set():
                        return self.send_error(410)
                    return self.traced('view', lambda: console_view(folder, int(match[2] or 1), commands.viewer))
                asset = match[1] if match else name
                if asset not in STATIC_TYPES:
                    return self.send_error(403)
                try:
                    path = STATIC_ROOT / asset
                    if path.resolve() != path or not path.is_file():
                        return self.send_error(404)
                    content = path.read_bytes()
                except OSError:
                    return self.send_error(404)
                self.respond(content, STATIC_TYPES[asset])

            def do_POST(self):
                if not self.local():
                    return self.send_error(403)
                if self.path.startswith(prefix):
                    if (self.headers.get_all('Origin') != ['http://' + authority] or
                            self.headers.get_content_type() != 'application/json'):
                        return self.send_error(403)
                    action = self.path[len(prefix):]
                    if action == 'client-diagnostic':
                        try:
                            size = int(self.headers.get('Content-Length', '0'))
                            if not 1 <= size <= 4096 or 'Transfer-Encoding' in self.headers:
                                raise ValueError()
                            report = json.loads(self.rfile.read(size).decode('utf8'))
                            if (not isinstance(report, dict) or set(report) != {'action','request_id','steps','result'} or
                                    report['action'] not in ('view','facts','status','other') or
                                    report['result'] not in ('ok','error') or
                                    not isinstance(report['request_id'], str) or not re.fullmatch('[a-f0-9]{32}', report['request_id']) or
                                    not isinstance(report['steps'], list) or not 1 <= len(report['steps']) <= 12):
                                raise ValueError()
                            for step in report['steps']:
                                if (not isinstance(step, dict) or set(step) != {'stage','ms','result'} or
                                        step['stage'] not in ('fetch','http','parse','validate','render') or
                                        step['result'] not in ('ok','error') or type(step['ms']) not in (int,float) or
                                        not 0 <= step['ms'] <= 3600000):
                                    raise ValueError()
                        except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
                            return self.send_error(403)
                        trace = _RequestTrace(folder, 'client_' + report['action'], report['request_id'], samples)
                        trace.steps = report['steps']
                        trace.current = 'client_' + report['steps'][-1]['stage']
                        trace.finish(RuntimeError() if report['result'] == 'error' else None, client=True)
                        try:
                            return self.respond(b'{}', 'application/json')
                        except (OSError, TimeoutError) as exc:
                            # Navigation can abort the telemetry acknowledgement;
                            # keep a fixed response error, never socketserver's raw traceback.
                            _write_diagnostic(folder, dict(action='client_' + report['action'],
                                request_id=report['request_id'], stage='response', result='error',
                                ms=round((time.monotonic()-trace.started)*1000, 3),
                                stamp=_diagnostic_stamp(), **console_error(exc, 'response')))
                            return
                    def operation():
                        size = int(self.headers.get('Content-Length', '0'))
                        if not 1 <= size <= 16384 or 'Transfer-Encoding' in self.headers:
                            raise ValueError()
                        data = json.loads(self.rfile.read(size).decode('utf8'))
                        if not isinstance(data, dict):
                            raise ValueError()
                        if commands.closed.is_set():
                            raise ValueError()
                        console_stage('dispatch')
                        return commands.dispatch(action, data)
                    # Do not record untrusted endpoint strings.
                    safe_action = action if action in ('facts','status','diag','search','round','label','recover','resolution','export','scan','preview','enqueue','folder','log') else 'other'
                    return self.traced(safe_action, operation, plain=action == 'export', post=True)
                if (self.path not in ('/','/events','/security','/default-key') or
                        self.headers.get_all('Origin') != ['http://' + authority] or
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
                    policy = dict(outbound=post.outbound.POLICY_TEXT, rules=guard.POLICY_LABELS, words=config.get('guard_words',''),
                                  prompt=post.guard_template(config), rate=post.rate_limit(config),
                                  ticket=key_ticket,
                                  scope={'否':'不加密','仅附件':'仅附件加密','是':'附件和正文均加密'}[config.get('encrypt_reply','否')])
                except (OSError,ValueError,TypeError,KeyError) as exc:
                    access('安全设置读取失败 · '+reason(exc),'WARN')
                    return self.send_error(503)
                access('读取安全中心 · 只读','INFO')
                self.respond(json.dumps(policy,ensure_ascii=False).encode('utf8'))

            def traced(self, action, operation, *, plain=False, post=False):
                supplied = self.headers.get('X-CodePost-Request-ID', '')
                self.diagnostic_id = supplied if re.fullmatch('[a-f0-9]{32}', supplied) else secrets.token_hex(16)
                trace = _RequestTrace(folder, action, self.diagnostic_id, samples)
                try:
                    value = operation()
                    console_stage('json')
                    content = (value if plain else json.dumps(value, ensure_ascii=False, separators=(',', ':'))).encode('utf8')
                except Exception as exc:
                    row = trace.finish(exc)
                    status = (403 if post else 400) if row['category'] == 'invalid_request' else 503
                    payload = dict(error='console_request_failed', diagnostic={k: row[k] for k in ('request_id','stage','category','error_type','ms','errno','winerror','sqlite_errorcode') if k in row})
                    try:
                        return self.respond(json.dumps(payload).encode('utf8'), 'application/json', status)
                    except (OSError, TimeoutError):
                        return
                console_stage('response')
                try:
                    self.respond(content, 'text/plain' if plain else 'application/json')
                except Exception as exc:
                    trace.finish(exc)
                    return
                trace.finish()

            def respond(self, value, mime='text/plain', status=200):
                self.send_response(status)
                if getattr(self, 'diagnostic_id', None):
                    self.send_header('X-CodePost-Request-ID', self.diagnostic_id)
                self.send_header('Content-Type',mime+'; charset=utf-8')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('X-Frame-Options','DENY')
                self.send_header('Cross-Origin-Resource-Policy','same-origin')
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Content-Length',str(len(value)))
                self.end_headers()
                self.wfile.write(value)

        class LoopbackServer(ThreadingHTTPServer):
            def server_bind(self):
                # HTTPServer's bind resolves getfqdn, unnecessary for numeric loopback.
                from socketserver import TCPServer
                TCPServer.server_bind(self)
                self.server_name = '127.0.0.1'
                self.server_port = self.server_address[1]

        self.server = LoopbackServer(('127.0.0.1', 0), Handler)
        # Do not let an in-flight command outlive the active data directory.
        self.server.daemon_threads = False
        self.commands = commands
        authority = f'127.0.0.1:{self.server.server_port}'
        self.url = 'http://' + authority + prefix + 'index.html'
        self.port = self.server.server_port
        self.info = dict(port=self.port, events=event_auth, security=policy_auth, queueId=secrets.token_hex(12))
        self.thread = Thread(target=self.server.serve_forever, args=(.1,), daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.commands.closed.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self._console_cache.close()


STATIC_ROOT = ROOT / 'console'
STATIC_TYPES = {'index.html':'text/html', 'style.css':'text/css', 'app.js':'text/javascript'}


class _ConsoleCache:
    """Viewer-owned cache; the monitor never holds a read transaction open."""
    def __init__(self):
        from threading import RLock
        self.lock = RLock()
        self.db = None
        self.identity = None
        self.state = None
        self.value = None
        self.computed_at = None
        self.expires = None
        self.revision = None
        self.complete = False
        self.paged_revision = None
        self.closed = False

    def close(self):
        with self.lock:
            self.closed = True
            if self.db is not None:
                self.db.close()
                self.db = None
            self.value = None

    def signature(self, folder):
        from datetime import date
        path = (folder / 'queue.db').resolve()
        stat = path.stat()
        identity = (str(path), stat.st_dev, stat.st_ino)
        if identity != self.identity:
            if self.db is not None:
                self.db.close()
            self.db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True,
                                      timeout=2, check_same_thread=False, isolation_level=None)
            self.db.execute('PRAGMA query_only=ON')
            self.identity = identity
            self.state = self.value = self.revision = None
            self.complete = False
            self.paged_revision = None
        assert self.db is not None
        version = self.db.execute('PRAGMA data_version').fetchone()[0]
        return identity, version, date.today()

    def stats(self, db, now):
        from copy import deepcopy
        if self.value is None:
            self.value = _stats(db, now, _cache=self)
            self.computed_at = now
        else:
            console_stage('stats_cache_hit')
        return deepcopy(self.value)

    def render(self, folder, viewer, *, page=1, live=False, revision=None):
        import secrets
        from datetime import datetime
        console_stage('cache_wait')
        with self.lock:
            console_stage('db_monitor')
            if self.closed:
                raise ValueError('控制台已关闭')
            before = self.signature(folder)
            now = datetime.now()
            timed_out = self.value is not None and (
                (self.computed_at is not None and now < self.computed_at) or
                (self.expires is not None and now >= self.expires))
            if before != self.state or timed_out:
                self.value = None
                self.revision = secrets.token_hex(16)
                self.complete = False
                self.paged_revision = None
            if live and self.complete and revision == self.revision:
                console_stage('facts_unchanged')
                return dict(unchanged=True, revision=self.revision)
            if live and self.paged_revision is not None and revision == self.paged_revision:
                console_stage('facts_paged')
                return dict(unchanged=True, revision=self.paged_revision)
            try:
                payload = _render(folder, viewer=viewer, page=page, live=live, _stats_cache=self)
                after = self.signature(folder)
            except BaseException:
                self.state = self.value = None
                self.complete = False
                self.paged_revision = None
                raise
            if before == after:
                self.state = after
                if live:
                    assert self.revision is not None
                    self.complete = 'error' not in payload
                    self.paged_revision = self.revision + '.paged' if 'error' in payload else None
            else:
                # A writer committed while the render held its own snapshot. Never
                # associate that older snapshot with the writer's newer version.
                self.state = self.value = None
                self.complete = False
                self.paged_revision = None
                self.revision = secrets.token_hex(16)
            if 'error' not in payload:
                assert self.revision is not None
                # A page token must never acknowledge a full facts response,
                # including when another browser tab has already fetched it.
                payload['revision'] = self.revision if live else self.revision + '.page'
            elif live and self.paged_revision is not None:
                # Acknowledges only the stable pagination decision, never full data.
                payload['revision'] = self.paged_revision
            return payload


def console_view(folder, page=1, viewer=None):
    """Return current data without creating a database, files or persistent tickets."""
    if type(page) is not int or not 1 <= page <= 999999999:
        raise ValueError('页码无效')
    cache = getattr(viewer, '_console_cache', None)
    return cache.render(folder, viewer, page=page) if cache else _render(folder, viewer=viewer, page=page)


def live_facts(folder, viewer=None, revision=None):
    """Return full live facts, or a small acknowledgement of a validated revision."""
    cache = getattr(viewer, '_console_cache', None)
    return cache.render(folder, viewer, live=True, revision=revision) if cache else _render(folder, viewer=viewer, live=True)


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
                "SELECT id,job,direction,filename,content_type,size,sha256,stored FROM attachments WHERE job BETWEEN ? AND ? ORDER BY id",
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
    if disposition == '只读查询' and reply in ('未发送', '未知'):
        cats.append('查询回复' + reply)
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
    """Latest observable lifecycle stage; updated on every view request."""
    attempt = int(attempt or 0)
    if disposition == '只读查询':
        return '只读查询 · ' + (reply or '待回复')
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
        if any(x in ('处理未知', '投递未知', '限流提醒未知', '查询回复未知') for x in categories):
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


# A completed pre-model notice is stored as 已有答复 with no session and
# the pending question cleared. Keep the stored state intact for audit.
_NOTICE_SQL = "(j.state='已有答复' AND j.sid IS NULL AND j.question IS NULL)"


def _attachment_warnings(db):
    warnings = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attachment_issues'").fetchone():
        for job, position, code in db.execute('SELECT job,position,code FROM attachment_issues ORDER BY job,position'):
            if isinstance(position, int):
                warnings.setdefault(job, []).append(dict(position=position, reason=ATTACHMENT_REASONS.get(code, '附件未发送')))
    return warnings


def _enrich_status(item, warnings=None):
    state = '未提交' if item.get('premodel') else item.get('state')
    attempt = item.get('attempt') or 0
    cats = _issue_categories(item.get('disposition'), state, item.get('delivery'),
                             attempt, item.get('reply'))
    if warnings:
        item['attachment_issues'] = warnings
        cats.append('附件未发送')
    item['categories'] = cats
    item['status'] = _derive_status(item.get('disposition'), state, item.get('delivery'),
                                    attempt, item.get('reply'), bool(item.get('result_ready')))
    if warnings:
        item['status'] += ' · 附件未发送'
    item['tone'] = _status_tone(item.get('disposition'), state, item.get('delivery'),
                                attempt, item.get('reply'), cats)
    return item


def _outcome(item):
    state = item.get('state')
    # The worker also uses 已有答复 for pre-model handling notices, but
    # explicitly clears their sid. A successful SMTP transfer proves neither
    # model execution nor receipt by the recipient.
    if state == '已有答复' and item.get('sid'):
        return '执行成功', '业务回信'
    execution = {'处理失败': '执行失败', '处理未知': '结果未知', '处理中': '执行中',
                 '已收到': '排队中'}.get(state, '未执行')
    if (item.get('exception') or {}).get('code', '').startswith('timeout'):
        execution = '执行超时 · ' + execution
    if item.get('disposition') == '只读查询':
        return '未调用模型', '查询回复'
    notice = state in ('已有答复', '未提交', '处理失败', '处理未知', '等待口令', '安全拦截') or (
        item.get('disposition') == '限流' and item.get('reply'))
    return execution, '处理提示' if notice else ''


def _recovery_links(db, tables):
    # Only application-written recovery events can link records. Never use a subject.
    links = {}
    if not {'intake_events', 'intake', 'jobs'} <= tables:
        return links
    for iid, job, stamp, detail in db.execute("""SELECT e.intake,i.job,e.stamp,e.detail
            FROM intake_events e JOIN intake i ON i.id=e.intake
            WHERE e.stage='人工恢复' AND i.job IS NOT NULL ORDER BY e.seq"""):
        if detail == f'任务 #{job} · 请求重投已有结果':
            record = links.setdefault(job, {})
            record.update(resends=record.get('resends', 0) + 1, resent_at=stamp)
            continue
        match = re.fullmatch(r'重排自流水 #([1-9][0-9]{0,17})', detail or '')
        if not match:
            continue
        source = int(match[1])
        pair = db.execute("""SELECT old.job, j.state, j.delivery FROM intake old
            JOIN intake child ON child.account=old.account AND child.owner=old.owner
            JOIN jobs j ON j.rowid=child.job AND j.account=child.account AND j.owner=child.owner
            WHERE old.id=? AND child.id=? AND old.job IS NOT NULL AND old.id<child.id""",
            (source, iid)).fetchone()
        if pair and pair[0] != job:
            links.setdefault(pair[0], {}).update(next_job=job, next_intake=iid,
                                                  next_state=pair[1], next_delivery=pair[2])
            links.setdefault(job, {}).update(source=source, source_job=pair[0])
    return links


def _observations(db, tables):
    health = {k: dict(stamp='', text='未知') for k in ('imap', 'smtp', 'opencode')}
    diagnostics = {}
    poll = None
    for kind, table in LOG_TABLES.items():
        if table not in tables:
            continue
        for stamp, area, detail, level in db.execute(
                f'SELECT stamp,area,detail,level FROM {table} ORDER BY id DESC LIMIT 5000'):
            key = (area or '').lower()
            if kind == 'system' and key in health:
                if key == 'imap' and (detail or '').startswith(('轮询完成', '收信中断', '收信恢复')):
                    if not poll:
                        poll = dict(stamp=stamp, text=detail[:4])
                elif not health[key]['stamp']:
                    if key == 'opencode' and detail in ('本机检查通过', '本机通道恢复', '本机通道不可用 · 未提交任务保留排队'):
                        health[key] = dict(stamp=stamp, text=detail)
                    elif key == 'smtp' and detail in ('未发送', '投递未知', 'SMTP已接收'):
                        health[key] = dict(stamp=stamp, text=detail)
                    elif level == 'ERROR':
                        health[key] = dict(stamp=stamp, text='检查失败')
                    elif re.fullmatch(r'通过 · [0-9]+ ms', detail or ''):
                        health[key] = dict(stamp=stamp, text='自检通过')
            if not (detail or '').startswith(('#', '任务 #', '流水 #')):
                continue
            row = diagnostic_row(kind, stamp, area, detail, level)
            field = 'job' if 'job' in row else 'intake'
            if field in row:
                diagnostics.setdefault((field, row[field]), []).append(row)
    check = health['imap']
    if poll:
        health['imap'] = poll
        if check['stamp']:
            poll['text'] += f" · {check['stamp']} {check['text']}"
    elif check['stamp']:
        check['text'] = '轮询未知 · ' + check['text']
    return health, diagnostics


def _timing_sources(db):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    attempts, windows, polls = {}, {}, []
    if 'delivery_times' in tables:
        for row in db.execute('SELECT job,attempt,started,finished,kind,outcome FROM delivery_times ORDER BY job,attempt'):
            attempts.setdefault(row['job'], []).append(row)
    if 'timeline' in tables:
        for job, stamp, stage in db.execute("SELECT job,stamp,stage FROM timeline ORDER BY seq"):
            state = (stage or '').split(' / ')[0]
            if state == '处理中':
                windows.setdefault(job, [_parse_stamp(stamp), None])
            elif job in windows and state in ('已有答复','处理失败','处理未知') and not windows[job][1]:
                # A recovery or timeout is not an observed model completion.
                if state != '处理未知':
                    windows[job][1] = _parse_stamp(stamp)
    if 'ops' in tables:
        polls = [_parse_stamp(r[0]) for r in db.execute(
            "SELECT stamp FROM ops WHERE area='IMAP' AND detail LIKE '轮询完成%' ORDER BY id")]
    return attempts, windows, polls


def _elapsed(begin, end):
    if begin is not None and end is not None and end >= begin:
        return round((end-begin).total_seconds()*1000)


def _stages(selected, polls, threshold):
    groups = {}
    def add(name, begin, end, ref, outcome=''):
        group = groups.setdefault(name, dict(counts=[0]*5, hours=[0]*5, samples=[], total=0))
        group['hours'][begin.hour//6 if begin else 4] += 1
        ms = _elapsed(begin, end)
        bucket = 4 if ms is None else 0 if ms < 30000 else 1 if ms < 120000 else 2 if ms < 600000 else 3
        group['counts'][bucket] += 1
        group['total'] += ms or 0
        if group['counts'][bucket] <= 5:
            group['samples'].append(dict(ref=ref, begin=str(begin or '未知'), end=str(end or '未知'),
                                         ms=ms, outcome=outcome))

    for n in reversed(range(len(polls))):
        if not threshold or polls[n] and polls[n]>=threshold:
            add('轮询间隔', polls[n-1] if n else None, polls[n], '相邻轮询完成')
    for item in reversed(selected):
        ref = item['ref']
        if item['disp']=='已建任务':
            begin,end = item['window']
            add('排队', item['queued'], begin, ref)
            add('模型执行', begin, end, ref, item['execution'])
        for attempt,begin,end,kind,outcome in item['sends']:
            label = '首次投递' if attempt==1 else '重试投递'
            add(kind+' · '+label, begin, end, ref+f' · 第 {attempt} 次', outcome)
        if item['kind']:
            if not item['sends']:
                add(item['kind']+' · 投递次数未知', None, None, ref)
            add(item['kind']+' · 端到端', item['start'], item['sent'], ref, item['execution'])
    for group in groups.values():
        n = sum(group['counts'][:4])
        total = group.pop('total')
        group['avg_ms'] = round(total/n) if n else None
    return groups


def _stats(db, now=None, *, _cache=None):
    import datetime
    now = now or datetime.datetime.now()
    console_stage('stats_timings')
    attempts, windows, polls = _timing_sources(db)
    console_stage('stats_rows')
    def local_time(seconds):
        try:
            return datetime.datetime.fromtimestamp(seconds)
        except (TypeError,ValueError,OverflowError,OSError):
            return None
    try:
        rows = db.execute(f"""
            SELECT i.id,i.stamp,i.disposition,i.code,i.reply,i.replied,a.received,
                   j.rowid AS job,j.state,j.delivery,j.attempt,j.sid,s.sent,{_NOTICE_SQL} premodel
            FROM intake i
            LEFT JOIN jobs j ON j.rowid=i.job
            LEFT JOIN archive a ON a.job=j.rowid
            LEFT JOIN (SELECT job,MIN(stamp) sent FROM timeline WHERE stage LIKE '%SMTP已接收%' GROUP BY job) s ON s.job=j.rowid
            ORDER BY i.id""").fetchall()
    except sqlite3.Error as exc:
        console_failure(exc)
        rows = []

    console_stage('stats_status')
    outcomes = dict(tasks=0, success=0, business=0, sent=0, notices=0, notified=0)
    exceptions = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='exceptions'").fetchone():
        exceptions = {job: dict(code=code or '') for job, code in db.execute('SELECT job,code FROM exceptions')}
    warnings = _attachment_warnings(db)
    blocks = set(r[0] for r in db.execute('SELECT job FROM outbound_blocks')) if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='outbound_blocks'").fetchone() else set()
    console_stage('stats_prepare')
    prepared = []
    for r in rows:
        start = _parse_stamp(r['stamp'])
        disp = r['disposition'] or ''
        reply_ok = (disp in ('已建任务', '安全拦截') and r['delivery'] == 'SMTP已接收') or (
            disp in ('限流', '只读查询') and r['reply'] == 'SMTP已接收')
        execution, kind = _outcome(dict(r, exception=exceptions.get(r['job'])))
        if r['job'] in blocks:
            kind = '处理提示'
        outcomes['tasks'] += disp == '已建任务'
        outcomes['success'] += execution == '执行成功'
        if kind == '业务回信':
            outcomes['business'] += 1
            outcomes['sent'] += reply_ok
        elif kind == '处理提示':
            outcomes['notices'] += 1
            outcomes['notified'] += reply_ok
        errors = (_issue_categories(disp, '未提交' if r['premodel'] else r['state'], r['delivery'], r['attempt'], r['reply'])
                  if r['job'] is not None else
                  (_issue_categories(disp, None, None, 0, r['reply']) if disp in ('限流', '只读查询') else []))
        job = r['job']
        if job in blocks:
            errors.append('外发安全拦截')
        if job in warnings:
            errors.append('附件未发送')
        sends = [(t['attempt'],local_time(t['started']),local_time(t['finished']),
                  {'business':'业务回信','notice':'处理提示'}.get(t['kind'],'类型未知'), t['outcome'])
                 for t in attempts.get(job,())]
        sent = None
        if reply_ok:
            sent = next((finish for _,_,finish,k,status in sends if k==kind and status=='SMTP已接收'), None)
            if not sends:
                sent = _parse_stamp(r['sent'] if job is not None else r['replied'])
        duration = _elapsed(start, sent)
        prepared.append(dict(
            ref=f'任务 #{job}' if job else f"流水 #{r['id']}", kind=kind, execution=execution,
            queued=_parse_stamp(r['received']), window=windows.get(job,(None,None)), sends=sends, sent=sent,
            stamp=r['stamp'], start=start, disp=disp,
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
                    by_disposition=[], by_security=[], by_error=[])
        disp = {'已建任务': 0, '安全拦截': 0, '限流': 0, '只读查询': 0}
        security = {}
        errors = {}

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

        expected = sum(disp.values())
        data['reply_rate'] = round(data['replied'] * 100.0 / expected, 1) if expected else 0.0
        data['blocked_rate'] = round(data['blocked'] * 100.0 / data['total'], 1) if data['total'] else 0.0
        data['avg_ms'] = round(sum(durations) / len(durations)) if durations else None
        data['by_disposition'] = [{'name': k, 'n': v} for k, v in disp.items() if v]
        data['by_security'] = [
            {'code': code, 'category': cat, 'n': n}
            for (code, cat), n in sorted(security.items(), key=lambda kv: (-kv[1], kv[0]))[:20]
        ]
        data['by_error'] = [{'name': k, 'n': v} for k, v in sorted(errors.items(), key=lambda kv: -kv[1])]

        return data

    console_stage('stats_scopes')
    result = {'scopes': {}, 'daily': []}
    for name, threshold in scopes:
        selected = [x for x in prepared if threshold is None or (x['start'] and x['start'] >= threshold)]
        result['scopes'][name] = summarize(selected)
        result['scopes'][name]['stages'] = _stages(selected, polls, threshold)

    console_stage('stats_daily')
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
    result['outcomes'] = outcomes
    result['daily'] = list(days.values())
    if _cache is not None:
        # Rolling windows change without writes as rows/polls age past their
        # inclusive boundary. Expire at that exact instant, not just at midnight.
        from itertools import chain
        stamps = chain((item['start'] for item in prepared), polls)
        expiry = None
        for stamp in stamps:
            if stamp is None:
                continue
            for span in (7, 30):
                try:
                    end = stamp + datetime.timedelta(days=span, microseconds=1)
                except OverflowError:
                    continue
                if end > now and (expiry is None or end < expiry):
                    expiry = end
        _cache.expires = expiry
    return result


def _intake_dict(row):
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


def labels(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='session_labels'").fetchone():
        return {}
    return {(a, s): dict(title=t, pinned=bool(p), favorite=bool(f)) for a,s,t,p,f in
            db.execute('SELECT account,sid,title,pinned,favorite FROM session_labels')}


def diag_page(folder, data, *, _db=None):
    """Read one log page; an internal caller may lend its read snapshot.

    Never commit, close or reconfigure a borrowed connection. Standalone pages
    open an existing database read-only, not a writer or a schema initializer.
    """
    from datetime import date
    if not isinstance(data, dict):
        raise ValueError('Invalid diag selection')
    kind = data.get('kind', 'task')
    page = data.get('page', 1)
    if kind not in LOG_TABLES or type(page) is not int or not 1 <= page <= 999999999:
        raise ValueError('Invalid diag selection')
    q, level, job = (data.get(k, '') for k in ('q', 'level', 'job'))
    start, end = data.get('start', ''), data.get('end', '')
    bad, category = data.get('bad', False), data.get('category', 'default')
    if (not all(isinstance(x, str) and len(x) <= 512 for x in (q, level, job, start, end))
            or level not in ('', *LOG_LEVELS) or type(bad) is not bool or category not in DIAG_CATEGORIES):
        raise ValueError('Invalid diag selection')
    for day in (start, end):
        if day and date.fromisoformat(day).isoformat() != day:
            raise ValueError('Invalid date')
    if start and end and start > end:
        raise ValueError('Invalid interval')
    if job != '' and not re.fullmatch(r'#?[1-9][0-9]{0,17}', str(job)):
        raise ValueError('Invalid job')
    rows = []
    uri = (folder / 'queue.db').resolve().as_uri() + '?mode=ro'
    with (nullcontext(_db) if _db is not None else
          closing(sqlite3.connect(uri, uri=True, timeout=2))) as db:
        table = LOG_TABLES[kind]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
            rows = [dict(id=i, stamp=s, area=a, detail=d, level=l) for i, s, a, d, l in db.execute(
                f'SELECT id,stamp,area,substr(detail,1,512),level FROM {table} ORDER BY id DESC')]
    if kind == 'system':
        rows += [dict(id=0, stamp=t, area=a, detail=d, level=l)
                 for t, a, d, l in storage_records(folder)]
    rows.sort(key=lambda r: (r.get('stamp') or '', r.get('id') or 0), reverse=True)
    query = q.strip().lower()
    job_number = str(job).lstrip('#')
    selected = []
    for row in rows:
        stamp, detail = row.get('stamp') or '', row.get('detail') or ''
        area = row.get('area') or ''
        row_level = row.get('level') or ''
        if level and row_level != level:
            continue
        if bad and row_level == 'INFO':
            continue
        row_category = diag_category(area)
        if category == 'default':
            if row_category == 'ui':
                continue
        elif category != 'all' and row_category != category:
            continue
        if start and stamp[:10] < start:
            continue
        if end and stamp[:10] > end:
            continue
        if job_number:
            match = re.match(r'(?:任务 )?#([0-9]+)(?: |$)', detail)
            if not match or match[1] != job_number:
                continue
        if query and query not in f'{area} · {detail}'.lower():
            continue
        selected.append(row)
    total = len(selected)
    pages = max(1, (total + DIAG_PAGE - 1) // DIAG_PAGE)
    if page > pages:
        raise ValueError('页码超出范围')
    begin = (page - 1) * DIAG_PAGE
    return dict(kind=kind, page=page, pages=pages, total=total, size=DIAG_PAGE,
                items=selected[begin:begin + DIAG_PAGE])


def _render(folder, *, viewer=None, live=False, round_id=None, page=1, _stats_cache=None):
    from datetime import datetime

    now = datetime.now()
    console_stage('db_connect')
    uri = (folder / 'queue.db').resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db, db:
        db.execute('PRAGMA query_only=ON')
        if live:
            deadline = time.monotonic() + 10
            db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        console_stage('snapshot')
        db.execute('BEGIN')
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        db.row_factory = sqlite3.Row

        def rows(sql, args=()):
            return [dict(row) for row in db.execute(sql, args)]

        console_stage('query')
        if live and round_id is None:
            cost = total = 0
            for table, fields, allowance in (
                    ('intake', ('email_text', 'question'), 1000),
                    ('archive', ('question', 'answer'), 1000),
                    ('timeline', (), 120), ('intake_events', (), 500), ('attachments', (), 1000)):
                if table not in tables:
                    continue
                console_stage('budget_' + table)
                sizes = ''.join(f' + 2*coalesce(length(cast({name} as blob)),0)' for name in fields)
                count, size = db.execute(f'SELECT count(*),sum({allowance}{sizes}) FROM {table}').fetchone()
                if table in ('intake', 'archive'):
                    total = max(total, count)
                cost += size or 0
                if cost > LIVE_BODY_LIMIT:
                    return {'error': '流水较多，已切换为分页查看。'}
        console_stage('statistics')
        stats = {} if round_id else (_stats_cache.stats(db, now) if _stats_cache else _stats(db, now))
        console_stage('assembly')
        console_stage('labels')
        prefs = labels(db)
        console_stage('changes')
        files_root = folder / 'attachments'
        payload = dict(
            full=True, page_kind='records',
            ops={kind: [] for kind in LOG_TABLES},
            diag={},
            changes=rows('SELECT id,stamp,substr(detail,1,2048) detail FROM changes ORDER BY id DESC LIMIT 100') if not live and 'changes' in tables else [],
            stamp=now.strftime('%Y-%m-%d %H:%M:%S'),
            stats=stats,
            issues=[],
        )
        console_stage('logs')
        if not live:
            # A rollback-journal writer waiting to commit blocks NEW readers.
            # Reopening here while this snapshot holds SHARED creates a lock
            # cycle: the writer needs us to finish, the new reader needs it.
            payload['diag'] = {kind: diag_page(folder, dict(kind=kind, page=1), _db=db) for kind in LOG_TABLES}
            payload['ops'] = {kind: payload['diag'][kind]['items'] for kind in LOG_TABLES}
        console_stage('health')
        payload['health'], diagnostics = _observations(db, tables)
        console_stage('query_assembly')
        exceptions = {e['job']: e for e in rows('SELECT job,code,elapsed,minutes FROM exceptions')} if 'exceptions' in tables else {}

        console_stage('challenges')
        challenges = dict(db.execute('SELECT job,consumed FROM envelopes WHERE waiting=1')) if 'envelopes' in tables else {}
        console_stage('resolutions')
        resolutions = {i: dict(status=s, note=n) for i, s, n in db.execute(
            'SELECT intake,status,note FROM resolutions')} if 'resolutions' in tables else {}

        console_stage('recovery_links')
        recoveries = _recovery_links(db, tables)
        console_stage('outbound_blocks')
        outbound_blocks = {r['job']: r for r in rows('SELECT * FROM outbound_blocks')} if 'outbound_blocks' in tables else {}

        def describe(item, job, iid=None):
            if iid:
                item['resolution'] = resolutions.get(iid, dict(status='open', note=''))
            item['waiting'] = item.get('state') == '等待口令' and challenges.get(job) == 0
            if item.get('state') == '等待口令' and challenges.get(job):
                item['status'] = item['status'].replace('等待补充口令', '补口令请求已响应')
                item['retryable'] = False
            if job in recoveries:
                item['recovery'] = recoveries[job]
            item['exception'] = exc = exceptions.get(job)
            item['diagnostics'] = diagnostics.get(('job', job), []) + diagnostics.get(('intake', iid), [])
            if exc and exc['code'].startswith('timeout'):
                item['status'] = '执行超时 · ' + item['status']
            item['execution'], item['reply_kind'] = _outcome(item)
            if job in outbound_blocks:
                item['outbound'] = outbound_blocks[job]
                item['reply_kind'] = '外发拦截提示'
                phase = item.get('delivery') or '待投递'
                item['status'] = '外发安全拦截／后续处理已暂停 · 提示' + phase
                item['tone'] = 'blocked'
                item['categories'] = list(dict.fromkeys(item.get('categories', []) + ['外发安全拦截']))
                item['retryable'] = False

        if viewer and not live:
            from copy import deepcopy
            payload['viewer'] = deepcopy(viewer.info)
        has_crypto = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='crypto_history'").fetchone()
        def add_crypto(items, field):
            console_stage('crypto')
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
                    if viewer and record['available']:
                        record['ticket'] = viewer.ticket(record['job'], rid)
                    records[record['job']] = record
            for item in items:
                item['crypto'] = records.get(item.get(field))
        has_jobs = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='jobs'").fetchone())
        has_intake = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='intake'").fetchone())
        console_stage('attachment_warnings')
        warnings = _attachment_warnings(db)
        rejected = 'OR j.rowid IN (SELECT job FROM attachment_issues)' if warnings else ''
        if outbound_blocks:
            rejected += ' OR j.rowid IN (SELECT job FROM outbound_blocks)'
        console_stage('issues')
        if not round_id:
            issues = []
            if has_jobs:
                for issue in rows(f"""SELECT j.rowid AS id,j.rowid AS job,i.id AS intake_id,{_NOTICE_SQL} premodel,
                    j.account,j.owner,substr(j.subject,1,256) subject,j.state,j.delivery,j.attempt,j.sid,
                    i.disposition,i.reply,COALESCE(a.received,i.stamp) received,
                    (j.result IS NOT NULL) result_ready
                    FROM jobs j LEFT JOIN archive a ON a.job=j.rowid
                    LEFT JOIN intake i ON i.id=(SELECT MAX(i2.id) FROM intake i2 WHERE i2.job=j.rowid)
                    WHERE {_NOTICE_SQL} OR j.state IN ('处理失败','处理未知','未提交','已撤销')
                       OR j.delivery IN ('投递失败','投递未知')
                       OR (j.delivery='待投递' AND j.attempt>0) {rejected}
                    ORDER BY j.rowid DESC"""):
                    _enrich_status(issue, warnings.get(issue['job']))
                    issue['retryable'] = issue.get('delivery') == '投递失败' and bool(issue.get('result_ready'))
                    issues.append(issue)
            if has_intake:
                for issue in rows("""SELECT i.id AS intake_id,i.account,i.owner,
                    substr(i.subject,1,256) subject,i.stamp AS received,i.disposition,i.reply
                    FROM intake i LEFT JOIN jobs j ON j.rowid=i.job
                    WHERE j.rowid IS NULL AND i.disposition IN ('限流','只读查询') AND i.reply IN ('未发送','未知')"""):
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
            for issue in issues:
                describe(issue, issue['job'], issue['intake_id'])
            payload['issues'] = issues
        task_sql = f"""SELECT j.rowid AS id,j.account,j.owner,substr(j.subject,1,256) subject,
            j.sid,j.state,j.delivery,j.attempt,{_NOTICE_SQL} premodel,substr(j.mid,1,255) mid,substr(j.rid,1,255) rid,
            substr(j.parent,1,255) parent,a.received,a.question,a.answer,
            (SELECT email_text FROM intake i WHERE i.job=j.rowid ORDER BY i.id DESC LIMIT 1) email_text,
            (j.result IS NOT NULL) result_ready,
            (j.delivery='投递失败' AND j.result IS NOT NULL) retryable
            FROM jobs AS j CROSS JOIN archive AS a ON a.job=j.rowid
            WHERE j.rowid<=? AND j.state IS NOT '安全拦截' ORDER BY j.rowid DESC LIMIT ? OFFSET ?"""

        def page_events(jids, iids):
            console_stage('event_rows')
            if live:
                return _event_rows(db, jids, iids, files_root)
            # _event_rows uses BETWEEN. Split gaps so a late link to an old
            # job cannot fetch the entire intervening timeline and file list.
            from itertools import groupby
            timeline, details, files = [], [], []
            for _, group in groupby(enumerate(sorted(set(jids))), lambda pair: pair[1] - pair[0]):
                events, _, batch = _event_rows(db, [job for _, job in group], [], files_root)
                timeline.extend(events)
                files.extend(batch)
            for start in range(0, len(iids), 500):
                _, batch, _ = _event_rows(db, [], iids[start:start + 500], files_root)
                details.extend(batch)
            timeline.sort(key=lambda e: e['seq'], reverse=True)
            details.sort(key=lambda e: e['seq'], reverse=True)
            return timeline, details, files

        def task_page(limit, offset, where_end=None):
            if not has_jobs:
                return [], []
            console_stage('task_rows')
            items = rows(task_sql, (where_end if where_end is not None else 9223372036854775807, limit, offset))
            jids = [j['id'] for j in items]
            timeline, _, files = page_events(jids, [])
            for job in items:
                job['attachments'] = [f for f in files if f['job'] == job['id']]
                _enrich_status(job, warnings.get(job['id']))
                describe(job, job['id'])
                job['label'] = prefs.get((job['account'],job['sid']))
            add_crypto(items, 'id')
            return items, timeline

        if round_id:
            items, timeline = task_page(1, 0, round_id)
            if not items or items[0]['id'] != round_id:
                raise ValueError()
            return dict(job=items[0], events=timeline)

        intake_sql = f"""SELECT i.*,j.state,j.delivery,j.attempt,j.sid,{_NOTICE_SQL} premodel,
            (j.result IS NOT NULL) result_ready,
            a.question AS full_question,a.answer AS full_answer
            FROM intake i LEFT JOIN jobs j ON j.rowid=i.job
            LEFT JOIN archive a ON a.job=i.job
            ORDER BY i.id DESC LIMIT ? OFFSET ?"""

        def intake_page(limit, offset):
            if not has_intake:
                return [], [], []
            console_stage('intake_rows')
            items = [_intake_dict(r) for r in rows(intake_sql, (limit, offset))]
            iids = [x['id'] for x in items]
            jids = [x['job'] for x in items if x.get('job')]
            timeline, intake_events, files = page_events(jids, iids)
            sent = {e['job']: e['stamp'] for e in timeline if 'SMTP已接收' in (e['stage'] or '')}
            for item in items:
                if item.get('job') in sent:
                    item['replied'] = sent[item['job']]
                item['attachments'] = [f for f in files if f.get('job') == item.get('job')]
                _enrich_status(item, warnings.get(item.get('job')))
                describe(item, item.get('job'), item['id'])
            add_crypto(items, 'job')
            return items, timeline, intake_events

        if live:
            # One read transaction for both ledgers; bound SQL variable counts even
            # on older SQLite. The initial view is paged independently.
            payload.update(jobs=[], intakes=[], events=[], intake_events=[], more=False, older=None, newer=None)
            events = {}
            for offset in range(0, total, 500):
                if time.monotonic() > deadline:
                    return {'error': '流水较多，已切换为分页查看。'}
                flows, flow_events, details = intake_page(500, offset)
                jobs, job_events = task_page(500, offset)
                payload['intakes'].extend(flows)
                payload['jobs'].extend(jobs)
                payload['intake_events'].extend(details)
                events.update((e['seq'], e) for e in flow_events + job_events)
            payload['events'] = sorted(events.values(), key=lambda e: e['seq'], reverse=True)
            return payload

        payload['log_urls'] = {}
        for kind in LOG_TABLES:
            log_file = log_path(files_root.parent, kind)
            if log_file.is_file():
                payload['log_urls'][kind] = log_file.resolve().as_uri()

        # Unified console pages: each page carries both ledgers so tab
        # switches stay in-page (no reload, no scroll jump).
        # Size both columns before loading full bodies. Never split one row.
        from itertools import zip_longest
        console_stage('page_sizes')
        intake_sizes = db.execute("""SELECT length(coalesce(a.question,i.question,'')) +
            length(coalesce(a.answer,'')) + length(coalesce(i.email_text,'')) FROM intake i LEFT JOIN archive a ON a.job=i.job
            ORDER BY i.id DESC""") if has_intake else ()
        task_sizes = db.execute("""SELECT length(coalesce(a.question,'')) + length(coalesce(a.answer,''))
            FROM jobs j CROSS JOIN archive a ON a.job=j.rowid WHERE j.state IS NOT '安全拦截'
            ORDER BY j.rowid DESC""") if has_jobs else ()
        # Walk lengths only as far as the next page boundary. A single
        # oversized row still gets its own page, with both ledgers aligned.
        number = 1
        offset = count = chars = 0
        more = False
        for left, right in zip_longest(intake_sizes, task_sizes):
            size = (left[0] if left else 0) + (right[0] if right else 0)
            if count and (count >= PAGE_JOBS or chars + size > PAGE_CHARS):
                if number == page:
                    more = True
                    break
                offset += count
                number += 1
                count = chars = 0
            count += 1
            chars += size
        if number != page:
            console_stage('validation')
            raise ValueError('页码超出范围')
        intakes, intake_timeline, intake_events = intake_page(count, offset)
        items, job_timeline = task_page(count, offset)
        seen = {e['seq'] for e in job_timeline}
        timeline = job_timeline + [e for e in intake_timeline if e['seq'] not in seen]
        payload.update(intakes=intakes, jobs=items, events=timeline, intake_events=intake_events,
                       page=page, more=more, older=f'index.html?page={page + 1}' if more else None,
                       newer=f'index.html?page={page - 1}' if page > 1 else None)
        return payload


def settings(folder, old, new, mail_pw, api_pw):
    import getpass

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
            "concurrency", "timeout_minutes", "data_dir", "progress_notice", "autostart",
            "guard_words",
            "guard_prompt",
        )
        if old.get(k) != new.get(k)
    ]
    brief = ["保存成功"]
    if changed:
        brief.append("变更字段：" + ", ".join(changed))
    labels = {
        'account': '邮箱账号', 'login': '登录账号', 'imap': '收信服务器', 'imap_mode': '收信加密',
        'imap_port': '收信端口', 'poll_seconds': '轮询间隔秒', 'smtp': '发信服务器',
        'smtp_mode': '发信加密', 'smtp_port': '发信端口', 'workspace': '工程目录',
        'opencode_path': 'OpenCode 程序路径', 'key': '主题标记', 'mail_limit_mb': '附件上限MB',
        'rate_limit_pm': '发件人限流', 'encrypt_reply': '普通来信回信',
        'concurrency': '并发上限', 'timeout_minutes': '执行时限分钟', 'data_dir': '数据目录',
        'progress_notice': '进度提醒', 'autostart': '开机自启动',
    }
    wording = {
        'encrypt_reply': {'是': '附件和正文均加密', '否': '不加密', '仅附件': '仅附件加密'},
        'autostart': {'是': '开启', '否': '关闭'},
    }

    def _shown(key, value):
        if key in wording:
            return wording[key].get(value, str(value))
        from post import brief as _brief
        text = str(value) if value not in (None, "") else "（未设置）"
        return _brief(text, 200)

    details = [f"{labels.get(k, k)}「{_shown(k, old.get(k))}」→「{_shown(k, new.get(k))}」"
               for k in changed if k not in ('guard_words', 'guard_prompt')]
    if details:
        brief.append("变更明细：" + "；".join(details))
    if mail_pw:
        brief.append("邮箱密码已更新")
    if api_pw:
        brief.append("服务密码已更新")
    if old.get("guard_words", "") != new.get("guard_words", ""):
        def _words(value):
            return [x.strip() for x in str(value or "").splitlines() if x.strip()]
        before_w, after_w = _words(old.get("guard_words", "")), _words(new.get("guard_words", ""))
        added_w, removed_w = sorted(set(after_w) - set(before_w)), sorted(set(before_w) - set(after_w))
        def _word(value):
            return re.sub(r'[\x00-\x1f\x7f]+', ' ', str(value))[:64]
        brief.append(f"附加屏蔽词 {len(after_w)} 条（新增 {len(added_w)}，移除 {len(removed_w)}）")
        if added_w:
            brief.append("新增屏蔽词：" + "、".join(_word(w) for w in added_w))
        if removed_w:
            brief.append("移除屏蔽词：" + "、".join(_word(w) for w in removed_w))
    if old.get("guard_prompt") != new.get("guard_prompt"):
        brief.append(f"安全提示词模板已更新（{len(str(new.get('guard_prompt') or ''))} 字）")
    text = " · ".join(brief)
    info = f"{getpass.getuser()} · {new['account']} · {text}"
    with closing(sqlite3.connect(folder / "queue.db", timeout=10)) as db, db:
        init(db)
        db.execute(
            "INSERT INTO changes VALUES(NULL,strftime('%Y-%m-%d %H:%M:%f','now','localtime'),?)",
            (info,),
        )
    log(folder, "设置", text)