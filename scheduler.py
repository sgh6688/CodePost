"""Durable claims. Only the exclusive worker bootstrap calls post.open_db (recovery)."""
from contextlib import closing
from datetime import datetime
from threading import Thread, Event, Lock, local
from pathlib import Path
import sqlite3
import time

import post


def connect(folder):
    db = sqlite3.connect(Path(folder) / 'queue.db', timeout=10)
    db.row_factory = sqlite3.Row
    return db


def _sid(db, c, j):
    if j['sid'] or j['result']:
        return j['sid']
    return post.resolve_parent(db, c, j['owner'], j['parent'], j['subject'])[0]


def _wait(db, j, phase):
    import audit
    audit.console_stage(phase)
    trace = audit._console_trace.get()
    if trace:
        try:
            row = db.execute("SELECT max(0,(julianday('now')-julianday(received))*86400000) FROM archive WHERE job=?", (j['rowid'],)).fetchone()
            wait_ms = round(row[0], 3) if row and row[0] is not None else 0
        except sqlite3.Error:
            wait_ms = None  # Diagnostic enrichment must not change claim behavior.
        audit._write_diagnostic(trace.folder, dict(action='execution', request_id=trace.request_id,
            job=j['rowid'], stage=phase, result='ok', ms=0, wait_ms=wait_ms, stamp=audit._diagnostic_stamp()))


def claim(db, c, lane=None, through=None):
    """Reserve under a short write transaction; never hold it across I/O."""
    with db:
        if not db.in_transaction:
            db.execute('BEGIN IMMEDIATE')
        active = db.execute("SELECT sid FROM claims WHERE phase IN ('model','finishing')").fetchall()
        room = lane != 'send' and len(active) < int(c.get('concurrency', 3))
        if not room and lane == 'model':
            import audit
            audit.console_stage('capacity_wait')
            return None
        busy = {r[0] for r in active if r[0]}
        # An earlier manual intake can still be unpacking files on the GUI connection.
        reserved = {}
        for pending in db.execute("""SELECT j.rowid,j.* FROM claims x JOIN jobs j ON x.job=j.rowid
                WHERE x.phase='intake' AND j.account=? ORDER BY j.rowid""", (c['account'],)):
            sid = post.resolve_parent(db, c, pending['owner'], pending['parent'], pending['subject'])[0]
            if sid:
                reserved.setdefault(sid, pending['rowid'])
        rows = db.execute("""SELECT rowid,* FROM jobs WHERE account=? AND rowid<=?
            AND (state='已收到' OR delivery='待投递') AND rowid NOT IN (SELECT job FROM claims)
            AND ((? AND state='已收到') OR (? AND delivery='待投递' AND due<=?)) ORDER BY rowid""",
            (c['account'], through if through is not None else 2**63-1, room, lane != 'model', time.time()))
        for j in rows:
            import audit
            trace = audit._console_trace.get()
            if trace:
                trace.job = j['rowid']
            audit.console_stage('claim')
            model = j['state'] == '已收到'
            if not model and j['sid'] and db.execute("""SELECT 1 FROM jobs
                    WHERE account=? AND sid=? AND rowid<? AND delivery IN ('待投递','发送中') LIMIT 1""",
                    (j['account'], j['sid'], j['rowid'])).fetchone():
                import audit
                _wait(db, j, 'delivery_wait')
                continue
            sid = _sid(db, c, j) if model else None
            if sid and (sid in busy or reserved.get(sid, j['rowid']) < j['rowid']):
                import audit
                _wait(db, j, 'session_wait')
                continue
            if model:
                reference = post.reference_state(db, c, j['owner'], j['parent'], j['rowid'])
                if reference and reference[0] == 'waiting':
                    import audit
                    _wait(db, j, 'reference_wait')
                    continue
            db.execute('INSERT INTO claims(job,phase,sid,started,minutes) VALUES(?,?,?,?,?)',
                       (j['rowid'], 'model' if model else 'send', sid, time.time(), int(c.get('timeout_minutes', 60))))
            return j


def release(db, job):
    with db:
        db.execute('DELETE FROM claims WHERE job=?', (job,))


def status(folder, c):
    limit = int(c.get('concurrency', 3))
    items = []
    info: dict = dict(running=0, limit=limit, queued=0, items=items)
    if not c.get('account') or not (Path(folder) / 'queue.db').is_file():
        return info
    with closing(connect(folder)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone():
            return info
        rows = db.execute("""SELECT j.rowid,j.*,a.received,x.phase,x.started,x.minutes,x.cancelled,x.sid as active_sid
            FROM jobs j LEFT JOIN archive a ON a.job=j.rowid LEFT JOIN claims x ON x.job=j.rowid
            WHERE j.account=? AND (j.state='已收到' OR j.state='处理中') ORDER BY j.rowid""", (c['account'],)).fetchall()
        busy = {j['active_sid'] for j in rows if j['active_sid']}
        info['running'] = sum(j['started'] is not None for j in rows)
        now = time.time()
        for j in rows:
            running = j['started'] is not None
            if running:
                reason = '正在终止' if j['cancelled'] else '运行中'
                start = j['started']
            else:
                intake = j['phase'] == 'intake'
                sid = (post.resolve_parent(db, c, j['owner'], j['parent'], j['subject'])[0]
                       if intake else _sid(db, c, j))
                reference = post.reference_state(db, c, j['owner'], j['parent'], j['rowid'])
                reason = ('收件检查中' if intake else
                          f'等待同会话前序任务：前序 #{reference[1]} {reference[2]}'
                          if reference and reference[0] == 'waiting' else
                          '等待同会话前序任务' if sid and sid in busy else
                          '并发已满' if info['running'] >= limit else '等待调度')
                busy.add(sid)
                info['queued'] += 1
                start = datetime.fromisoformat(j['received']).timestamp() if j['received'] else now
            items.append(dict(id=j['rowid'], reason=reason, running=running,
                              position=0 if running else info['queued'], elapsed=max(0, int(now-start)),
                              limit_minutes=j['minutes'] or int(c.get('timeout_minutes', 60))))
    return info


def cancel(folder, job_id):
    if not (Path(folder) / 'queue.db').is_file():
        return False
    with closing(connect(folder)) as db, db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone():
            return False
        return db.execute("""UPDATE claims SET cancelled=1 WHERE job=? AND phase='model'
            AND cancelled=0 AND EXISTS(SELECT 1 FROM jobs WHERE rowid=? AND state IN ('处理中','已收到'))""",
            (job_id, job_id)).rowcount == 1


_context = local()


def current():
    return getattr(_context, 'execution', None)


class Stopped(Exception):
    pass


class Execution:
    """The invocation thread owns no queue connection. Late results cannot commit."""
    def __init__(self, job, minutes, emit):
        self.job, self.minutes, self.emit = job, minutes, emit
        self.started = time.monotonic()
        self.seconds = minutes * 60
        self.next_log = 60
        self.lock = Lock()
        self.kill = None
        self.stopped = False
        self.terminated = False

    def elapsed(self):
        return time.monotonic() - self.started

    def check(self):
        if self.stopped or self.elapsed() >= self.seconds:
            raise TimeoutError()

    def invoke(self, db, func, *args, final=False):
        if db.execute('SELECT cancelled FROM claims WHERE job=?', (self.job,)).fetchone()[0]:
            raise Stopped('cancel')
        done = Event()
        def call():
            nonlocal result, error
            _context.execution = self
            try:
                self.check()
                result = func(*args)
            except BaseException as exc:
                error = exc
            finally:
                done.set()
        result = error = None
        Thread(target=call, daemon=True).start()
        while True:
            finished = done.wait(.2)
            if finished and (final or error is not None):
                with db:
                    db.execute("UPDATE claims SET phase='finishing' WHERE job=?", (self.job,))
            cancelled = db.execute('SELECT cancelled FROM claims WHERE job=?', (self.job,)).fetchone()[0]
            elapsed = self.elapsed()
            if self.next_log <= elapsed < self.seconds:
                self.emit('OpenCode', f'#{self.job} 运行中 · 已耗时 {int(elapsed)} 秒 · 上限 {self.minutes} 分钟', 'INFO')
                self.next_log += 60
            if cancelled or elapsed >= self.seconds or isinstance(error, TimeoutError):
                with self.lock:
                    self.stopped = True
                    if self.kill:
                        try:
                            self.terminated = self.kill()
                        except OSError:
                            pass
                raise Stopped('cancel' if cancelled else 'timeout')
            if finished:
                if error is not None:
                    raise error
                return result


_REASONS = {'timeout':'执行超时', 'cancel':'手动终止', 'restart':'服务曾中断',
            'model':'模型报告错误', 'error':'服务通信或结果处理异常', 'blocked':'前序会话状态异常',
            'create':'会话创建失败'}


def summary(job, code, elapsed, minutes):
    reason = _REASONS[code.split('-')[0]]
    duration = f'{elapsed} 秒' if elapsed is not None else '中断后无法确认'
    limit = f'{minutes} 分钟' if minutes else '无法确认'
    return f'任务 #{job} · {reason}。实际耗时：{duration}；上限：{limit}。'


def notice(job, code, elapsed, minutes):
    text = summary(job, code, elapsed, minutes)
    if code in ('create','blocked','cancel-before','timeout-before'):
        return text + '本次任务未提交执行，请先核对会话后再提交。'
    if code.startswith(('cancel','timeout')):
        action = ('已终止专用进程' if code.endswith('-killed') else '仅停止等待，不能确认服务端已终止')
        text += action + '。'
    return text + '任务已进入执行阶段，未收到完整结果，执行结果未知，可能已有部分操作生效。请先核对会话和产物，再决定是否重新提交。'


def defer_rate():
    return getattr(_context, 'polling', False)


def _rate(db, c, send, emit):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT * FROM intake WHERE account=? AND reply='待提醒' ORDER BY id LIMIT 1",
                         (c['account'],)).fetchone()
        if not row:
            return False
        db.execute("UPDATE intake SET reply='提醒发送中' WHERE id=?", (row['id'],))
    if row['disposition'] == '只读查询':
        post._query_notice(db, c, row, send, emit)
        return True
    allowed = row['owner'] == c['account'] and c['key'] in row['subject']
    post._rate_notice(db, c, row['id'], row['owner'], row['subject'], row['mid'], row['rid'],
                      send if allowed else None, emit)
    return True


def _progress(db, c, send, emit, stop):
    # Only live model claims qualify. Never drain a backlog after interruption.
    thresholds = {'5分钟': (5,), '5和30分钟': (5, 30)}.get(c.get('progress_notice'), ())
    if not thresholds:
        return False
    active = """SELECT x.job,x.started,x.minutes,j.account,j.owner,j.subject,j.mid,j.question
        FROM claims x JOIN jobs j ON j.rowid=x.job WHERE x.phase='model' AND x.cancelled=0
        AND j.state='处理中' AND j.account=?"""
    for row in db.execute(active, (c['account'],)).fetchall():
        if row['owner'] != c['account'] or c['key'] not in row['subject']:
            continue
        elapsed = int(time.time() - row['started'])
        if elapsed >= row['minutes'] * 60 or elapsed // 60 not in thresholds:
            continue
        job, minute = row['job'], elapsed // 60
        def still_due():
            live = db.execute(active + ' AND x.job=? AND x.started=?',
                              (c['account'], job, row['started'])).fetchone()
            return bool(live and not stop.is_set() and (time.time()-row['started']) // 60 == minute)
        msg = post.ProgressMessage(row, elapsed, still_due)
        with db:
            db.execute('BEGIN IMMEDIATE')
            if not still_due() or not db.execute('INSERT OR IGNORE INTO progress_notices VALUES(?,?,?,?)',
                    (job, minute, msg['Message-ID'], '发送中')).rowcount:
                continue
        outcome = '未发送'
        try:
            if still_due():
                send(msg)
                outcome = 'SMTP已接收'
        except post.NotSent:
            pass
        except Exception:
            outcome = '未知'
        with db:
            db.execute('UPDATE progress_notices SET outcome=? WHERE job=? AND threshold=?',
                       (outcome, job, minute))
        emit('投递', f'#{job} 进度提醒 · {minute} 分钟 · {outcome}', 'INFO' if outcome == 'SMTP已接收' else 'WARN')
        return True
    return False


class Pool:
    """Admission commits in several steps. Publish a high-water mark only between polls."""
    def __init__(self, folder, c, api, send, emit):
        self.folder, self.c, self.api = folder, c, api
        self.send, self.emit = send, emit
        self.stop = Event()
        self.threads = []
        self.through = 0
        self.error = None
        self.health_lock = Lock()
        self.outage_generation = 0
        self.down = False
        self.smtp_down = False
        self.retry_at = 0
        self.recheck_requested = Event()

    def start(self, db):
        _context.polling = True
        self.publish(db)
        lanes = ['model'] * int(self.c.get('concurrency', 3)) + ['send', 'send', 'rate', 'idle']
        if self.c.get('progress_notice', '关闭') != '关闭':
            lanes.append('progress')
        for lane in lanes:
            thread = Thread(target=self._run, args=(lane,), daemon=True)
            thread.start()
            self.threads.append(thread)

    def recheck(self):
        with self.health_lock:
            self.retry_at = 0
            self.recheck_requested.set()

    def probe(self):
        with self.health_lock:
            generation = self.outage_generation
        try:
            self.api.probe()
        except Exception as exc:
            raise post.Unavailable('probe') from exc
        with self.health_lock:
            if generation != self.outage_generation:
                return generation
            if not self.down:
                self.emit('OpenCode', '本机检查通过', 'INFO')
            elif self.down == 'probe':
                self._recovered()
        return generation

    def unavailable(self, *, probe=False):
        with self.health_lock:
            self.outage_generation += 1
            self.retry_at = time.monotonic() + 30
            self.emit('OpenCode', '本机通道不可用 · 未提交任务保留排队', 'INFO' if self.down else 'ERROR')
            # A passing probe alone cannot clear repeated create/launch failures.
            if not self.down or not probe:
                self.down = 'probe' if probe else 'submit'

    def _recovered(self):
        self.emit('OpenCode', '本机通道恢复', 'INFO')
        self.down = False
        self.retry_at = 0

    def available(self, generation):
        with self.health_lock:
            if self.down and generation == self.outage_generation:
                self._recovered()

    def send_answer(self, message):
        outcome = '投递未知'
        try:
            self.send(message)
            outcome = 'SMTP已接收'
        except post.NotSent:
            outcome = '未发送'
            raise
        finally:
            with self.health_lock:
                failed = outcome != 'SMTP已接收'
                level = 'ERROR' if failed and not self.smtp_down else 'INFO'
                self.smtp_down = failed
                self.emit('SMTP', outcome, level)

    def work(self, db, lane):
        if lane == 'model' and time.monotonic() < self.retry_at:
            return False
        return post.step(db, self.c, self.api.create, self.api.ask, self.send_answer, self.emit,
                         lane=lane, through=self.through, channel=self)

    def publish(self, db):
        if self.error:
            raise self.error
        self.through = db.execute('SELECT coalesce(max(rowid),0) FROM jobs').fetchone()[0]

    def close(self):
        _context.polling = False
        self.stop.set()
        for thread in self.threads:
            thread.join()

    def _run(self, lane):
        import audit
        with audit.Diagnostic(self.folder, 'worker') as trace:
            trace.stage('pool')
            return self._run_observed(lane)

    def _run_observed(self, lane):
        try:
            with closing(connect(self.folder)) as db:
                while not self.stop.is_set():
                    if lane == 'idle':
                        self.api.tick()
                        if self.recheck_requested.is_set() or (
                                self.down == 'probe' and time.monotonic() >= self.retry_at):
                            self.recheck_requested.clear()
                            try:
                                self.probe()
                            except post.Unavailable:
                                self.unavailable(probe=True)
                        self.stop.wait(3)
                        continue
                    if lane == 'progress':
                        if not _progress(db, self.c, self.send, self.emit, self.stop):
                            self.stop.wait(1)
                        continue
                    if lane == 'rate':
                        worked = _rate(db, self.c, self.send, self.emit)
                    else:
                        worked = self.work(db, lane)
                    if not worked:
                        self.stop.wait(.25)
        except Exception as exc:
            import audit
            audit.console_failure(exc)
            if lane == 'progress':
                self.emit('投递', f'进度提醒中断 · {type(exc).__name__}', 'WARN')
                return
            self.error = exc
            self.stop.set()
            self.emit('队列', f'调度中断 · {type(exc).__name__}', 'ERROR')