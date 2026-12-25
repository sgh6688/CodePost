"""Authenticated console commands. Keep mailbox credentials on the desktop."""
from contextlib import closing
from datetime import timezone
import json
import secrets
import sqlite3
import re
import os
from threading import Event, Lock

import post
import sealed
from diagnostics import is_diagnostic
import audit
import desk


class Console:
    def __init__(self, folder):
        self.folder = folder
        self.lock = Lock()
        self.reading = Lock()
        self.viewer = None
        self.closed = Event()
        self.tickets = {}

    def attachment(self, number):
        import scheduler
        if type(number) is not int or not 0 < number < 2**63:
            raise ValueError()
        with closing(scheduler.connect(self.folder)) as db:
            row = db.execute('SELECT stored FROM attachments WHERE id=?', (number,)).fetchone()
        if not row:
            raise ValueError()
        root = self.folder.resolve() / 'attachments'
        path = (root / row[0]).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError()
        return path

    def dispatch(self, action, data):
        if self.closed.is_set():
            raise RuntimeError()
        folder = self.folder
        if action in ('search', 'round', 'label'):
            import scheduler
            if action == 'search':
                with closing(scheduler.connect(folder)) as db:
                    return self.search(db, data)
            job = data.get('id')
            if type(job) is not int or not 0 < job < 2**63:
                raise ValueError()
            if action == 'round':
                return audit._render(folder, viewer=self.viewer,
                                     live=True, round_id=job)
            with closing(scheduler.connect(folder)) as db, db:
                return self.label(db, job, data)
        if action == 'recover' and data.get('action') == 'retry' and data.get('confirmed') is True:
            import scheduler
            iid = data.get('intake')
            if type(iid) is not int or not 0 < iid < 2**63:
                raise ValueError()
            if not self.lock.acquire(blocking=False):
                return {'error': '正在收取或重排邮件，请稍后重试。'}
            try:
                with closing(scheduler.connect(folder)) as db:
                    if not db.execute('SELECT 1 FROM intake WHERE id=?', (iid,)).fetchone():
                        raise ValueError()
                    return self.recover(db, iid, data)
            finally:
                self.lock.release()
        if action == 'diag':
            return audit.diag_page(folder, data)
        if action in ('resolution', 'recover'):
            import scheduler
            iid = data.get('intake')
            if type(iid) is not int or not 0 < iid < 2**63:
                raise ValueError()
            with closing(scheduler.connect(folder)) as db, db:
                db.execute('BEGIN IMMEDIATE')
                if not db.execute('SELECT 1 FROM intake WHERE id=?', (iid,)).fetchone():
                    raise ValueError()
                if action == 'resolution':
                    return self.resolve(db, iid, data)
                return self.recover(db, iid, data)
        if action == 'facts':
            if data:
                raise ValueError()
            if not self.reading.acquire(blocking=False):
                return {'error': '正在读取流水，请稍后刷新。'}
            try:
                return audit._render(folder, viewer=self.viewer, live=True)
            finally:
                self.reading.release()
        if action in ('scan', 'preview', 'enqueue'):
            if not self.lock.acquire(blocking=False):
                raise ValueError()
            try:
                return self.mail(action, data)
            finally:
                self.lock.release()
        if action in ('folder', 'log'):
            if action == 'folder':
                path = self.attachment(data.get('id')).parent
            else:
                kind = data.get('kind')
                if kind not in ('task','system'):
                    raise ValueError()
                path = audit.log_path(folder,kind)
                if path.is_symlink() or not path.is_file():
                    raise ValueError()
            os.startfile(path.resolve())
            return {'ok':True}
        if action == 'export':
            if data.get('kind') not in ('', 'task','system'):
                raise ValueError('Invalid log category')
            return ''.join(audit.log_line(row) + '\r\n' for row in audit.export_logs(folder, data))
        if action == 'cancel':
            import scheduler
            if data.get('confirmed') is not True or not str(data.get('id')).isdecimal():
                raise ValueError()
            return {'ok': bool(scheduler.cancel(folder, int(data['id'])))}
        if action == 'status':
            import scheduler
            c = desk.load(folder / 'settings.json') if (folder / 'settings.json').exists() else {}
            return scheduler.status(folder, c)
        raise ValueError()

    @staticmethod
    def label(db, job, data):
        field, value = data.get('field'), data.get('value')
        if field == 'title':
            if (not isinstance(value, str) or len(value) > 80 or not value.isprintable()
                    or sealed.redact_controls(value) != value):
                raise ValueError()
            value = value.strip()
        elif field not in ('pinned','favorite') or type(value) is not bool:
            raise ValueError()
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("SELECT account,sid FROM jobs WHERE rowid=? AND state IS NOT '安全拦截'", (job,)).fetchone()
        if not row or not row['sid']:
            raise ValueError()
        db.execute("""CREATE TABLE IF NOT EXISTS session_labels(account TEXT,sid TEXT,title TEXT DEFAULT '',
            pinned INTEGER DEFAULT 0,favorite INTEGER DEFAULT 0,PRIMARY KEY(account,sid))""")
        db.execute(f"""INSERT INTO session_labels(account,sid,{field}) VALUES(?,?,?)
            ON CONFLICT(account,sid) DO UPDATE SET {field}=excluded.{field}""", (*row,value))
        return audit.labels(db)[tuple(row)]

    @staticmethod
    def search(db, data):
        import time
        before = data.get('before', 2**63-1)
        q, owner, start, end = (data.get(k, '') for k in ('q','owner','start','end'))
        if (type(before) is not int or not 0 < before < 2**63 or
                not all(isinstance(x,str) and len(x)<=512 for x in (q,owner,start,end))):
            raise ValueError()
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        deadline = time.monotonic()+10
        db.set_progress_handler(lambda: int(time.monotonic()>deadline), 5000)
        if data.get('ownersOnly') is True:
            return dict(owners=[row[0] for row in db.execute("""SELECT DISTINCT owner FROM jobs
                WHERE state IS NOT '安全拦截' AND owner IS NOT NULL AND owner<>'' ORDER BY owner""")])
        warnings = audit._attachment_warnings(db) if q or data.get('bad') else {}
        prefs = audit.labels(db)
        items = []
        needle = q.casefold()
        # Filter-only searches need no archived bodies or per-row text lookups.
        texts = """,a.question,a.answer,
                (SELECT email_text FROM intake WHERE job=j.rowid ORDER BY id DESC LIMIT 1) original,
                (SELECT group_concat(filename) FROM attachments WHERE job=j.rowid) files""" if needle else ''
        for row in db.execute(f"""SELECT j.rowid id,j.account,j.sid,j.owner,j.subject,j.mid,j.rid,
                j.state,j.delivery,j.attempt,{audit._NOTICE_SQL} premodel,j.result IS NOT NULL result_ready,
                a.received{texts}
                FROM jobs j CROSS JOIN archive a ON a.job=j.rowid
                WHERE j.rowid<? AND j.state IS NOT '安全拦截' AND (?='' OR j.owner=?)
                AND (?='' OR substr(a.received,1,10)>=?) AND (?='' OR substr(a.received,1,10)<=?)
                ORDER BY j.rowid DESC""", (before,owner,owner,start,start,end,end)):
            item = audit._enrich_status(dict(row), warnings.get(row['id']))
            label = prefs.get((row['account'],row['sid']), {})
            if data.get('favorite') and not label.get('favorite') or data.get('bad') and not item['categories']:
                continue
            if needle and needle != '#'+str(row['id']) and not any(needle in str(x or '').casefold() for x in
                       (label.get('title'), str(row['id']), item['status'], *item['categories'],
                        *(row[k] for k in ('subject','owner','question','answer','original','files','mid','rid','sid')))):
                continue
            if len(items) == 30:
                return dict(items=items,before=items[-1]['id'])
            items.append(dict(id=row['id'], owner=row['owner'], received=row['received'],
                              subject=label.get('title') or (row['subject'] or '')[:256]))
        return dict(items=items,before=None)

    def recover(self, db, iid, data):
        action = data.get('action')
        if data.get('confirmed') is not True or action not in ('resend', 'fresh', 'retry'):
            raise ValueError()
        row = db.execute("""SELECT i.disposition,i.reply,i.job,j.state,j.delivery,j.owner,j.account,
            j.subject,j.sid,j.parent,j.result IS NOT NULL AS ready
            FROM intake i LEFT JOIN jobs j ON j.rowid=i.job AND j.account=i.account
            AND j.mid=i.mid AND j.owner=i.owner WHERE i.id=?""", (iid,)).fetchone()
        state, delivery, job = row['state'], row['delivery'], row['job']
        if state == '未提交' and action == 'retry':
            paused = audit.capacity(self.folder)
            if paused:
                return {'error': paused}
            return self.retry_unsubmitted(db, iid, data)
        if delivery == '投递未知' or row['reply'] == '未知':
            return {'error': '投递未知，请先核对 SMTP 记录及收件人反馈，不自动重发。'}
        if state == '处理未知':
            return {'error': '执行结果未知，请先核对会话和产物，避免重复操作。'}
        if state == '安全拦截' or row['disposition'] != '已建任务':
            return {'error': '安全拦截或未建任务，不允许从控制台重新执行或投递。'}
        if (action != 'resend' or delivery != '投递失败' or not row['ready'] or
                state not in ('已有答复', '处理失败', '等待口令', '未提交')):
            # The archive is not the original MIME message: no trustworthy
            # References, complete attachments or one-time password to re-admit.
            if state == '等待口令':
                return {'error': '请用原邮箱回复最新补口令提示；不要在控制台输入口令。'}
            if state == '处理失败':
                return {'error': '先核对会话和产物，确认无重复风险后由原邮箱重新发信。'}
            if state == '未提交' or (state == '已有答复' and not row['sid']):
                return {'error': '归档无法还原原始引用、附件及单次口令。请核对提示，使用原邮箱新建邮件，保留主题标记并补全正文和原附件。'}
            return {'error': '只支持明确投递失败且保留结果的任务，请核对当前状态，不重复执行。'}

        if state == '等待口令' and not db.execute(
                'SELECT 1 FROM envelopes WHERE job=? AND waiting=1 AND consumed=0', (job,)).fetchone():
            return {'error': '补口令提示已响应或记录不完整，请核对最新流水。'}
        c = desk.load(self.folder / 'settings.json')
        post.validate(c)
        if (row['account'] != c['account'] or row['owner'] not in c['allow'] or
                c['key'] not in (row['subject'] or '')):
            return {'error': '当前账号、发件人授权或主题标记不匹配，未重投。'}
        if state == '已有答复' and row['sid'] and row['parent']:
            sid, _, _ = post.resolve_parent(db, c, row['owner'], row['parent'], row['subject'])
            if sid != row['sid']:
                return {'error': '会话关联或跨邮箱授权已变化，未重投。'}
        if db.execute('SELECT 1 FROM claims WHERE job=?', (job,)).fetchone():
            return {'error': '任务仍被占用，请稍后核对投递状态。'}
        # post.retry commits the existing IMMEDIATE transaction. Its guarded
        # transition and the audit entry must become visible together.
        db.execute('INSERT INTO intake_events(intake,stamp,stage,detail) VALUES(?,?,?,?)',
                   (iid, post.stamp_now(), '人工恢复', f'任务 #{job} · 请求重投已有结果'))
        if not post.retry(db, c, job):
            return {'error': '状态或授权已变化，未重投。'}
        return {'ok': True}

    def retry_unsubmitted(self, db, iid, data):
        """Re-admit the original message into one deterministically linked new task.

        Only an ordinary, never-dispatched reference miss is recoverable.  The
        original intake, job and archive remain byte-for-byte unchanged.
        """
        import copy
        import hashlib
        from email import message_from_bytes, policy
        row = db.execute('''SELECT i.account,i.owner,i.mid,i.subject,i.box,i.uid,
            i.disposition,i.reply,i.job,j.state,j.delivery,j.attempt,j.sid,j.parent,
            coalesce(a.answer,j.result) AS result,j.result AS pending_result,j.rid,
            i.question AS saved_question,j.question AS pending_question
            FROM intake i JOIN jobs j ON
            j.rowid=i.job AND j.account=i.account AND j.mid=i.mid AND j.owner=i.owner
            LEFT JOIN archive a ON a.job=j.rowid WHERE i.id=?''', (iid,)).fetchone()
        anchor = data.get('anchor')
        if anchor is not None and (type(anchor) is not int or not 0 < anchor < 2**63):
            raise ValueError()
        def refuse(why, exc=None):
            # The caller supplies fixed classifications, never raw IMAP replies.
            reason = post.reason(exc) if exc is not None else ''
            detail = f'流水 #{iid} 重新排队失败 · ' + (reason + ' · ' if reason else '') + why
            try:
                self.emit('会话', detail, 'WARN')
            except (OSError, sqlite3.Error):
                pass  # Logging failure must not obscure the actual refusal.
            return {'error': why + (' · ' + reason if reason else '')}

        if (not row or row['disposition'] != '已建任务' or row['reply'] not in (None, '')
                or row['state'] != '未提交' or row['delivery'] != 'SMTP已接收'
                or row['attempt'] != 0 or row['sid'] or row['pending_question'] is not None
                or not row['box'] or type(row['uid']) is not int
                or not row['parent'] or row['parent'] == '?'
                or (row['pending_result'] is not None and not row['pending_result'].startswith(
                    '已收到你的邮件，但本次任务未执行。'))
                or not (row['result'] or '').startswith('已收到你的邮件，但本次任务未执行。')
                or '飞笺找不到这封邮件对应的可用会话' not in (row['result'] or '')
                or db.execute('SELECT 1 FROM claims WHERE job=?', (row['job'],)).fetchone()
                or db.execute('SELECT 1 FROM envelopes WHERE job=? AND waiting=1', (row['job'],)).fetchone()):
            return refuse('仅支持明确从未执行、因引用未匹配而未提交的普通追问；无法保证还原时请新建邮件重新发送。')
        timeline = {r[0] for r in db.execute('SELECT stage FROM timeline WHERE job=?', (row['job'],))}
        if any(stage.startswith(('处理中', '处理未知', '处理失败')) for stage in timeline):
            return refuse('任务可能已执行，不重新排队。')
        try:
            c = desk.load(self.folder / 'settings.json')
            post.validate(c)
        except Exception:
            return refuse('当前配置无效，未重新排队。')
        if row['account'] != c['account'] or row['owner'] not in c['allow']:
            return refuse('当前账号或发件人授权不匹配，未重新排队。')
        try:
            saved = json.loads(row['box'])
        except (TypeError, ValueError):
            return refuse('原收件位置不完整，无法重取原信。')
        try:
            context = post.inbox(c, desk.credential(c['account']))
            with context as box:
                try:
                    validity, _ = post.mailbox_ids(box, defer_search=True)
                except Exception as exc:
                    return refuse('无法核对原邮箱，未重新排队。', exc)
                if (saved != [c['account'], c['imap'], validity] or c['key'] not in row['subject']):
                    return refuse('邮箱世代或主题标记已变化，无法确认原信，未重新排队。')
                try:
                    original = post.fetch(box, str(row['uid']).encode(), c)
                except Exception as exc:
                    return refuse('原信无法只读重取，未重新排队。', exc)
        except Exception as exc:
            return refuse('无法只读连接原邮箱，未重新排队。', exc)
        if (not original or post.admit(original, c) != row['owner']
                or post._message_id(original) != row['mid']
                or str(original['Subject']) != row['subject']):
            return refuse('原信身份、发件人或主题与流水不一致，未重新排队。')
        parent, candidates = post._reply_reference(db, c['account'], row['owner'], original,
                                                    row['subject'], lambda *a: None)
        if candidates != {row['parent']} or parent != row['parent']:
            return refuse('原信引用已变化或存在冲突，请核对后由原邮箱重发。')
        try:
            raw = post.body(original)
            q, supplied, mode = sealed.controls(raw)
        except (ValueError, LookupError):
            return refuse('原信正文无法可靠还原，未重新排队。')
        if supplied or mode is not None or sealed.unparsed_key(raw):
            return refuse('原信包含口令或加密控制，不能从控制台重排。')
        if (q or '')[:2000] != row['saved_question']:
            return refuse('原信正文与存档不一致，未重新排队。')
        if db.execute('SELECT 1 FROM intake WHERE account=? AND rid=?',
                      (c['account'], row['rid'])).fetchone():
            return refuse('原流水关联信息已被占用，未重新排队。')
        if post.QUERY.fullmatch(raw.strip()) or post.FRESH_TASK.match(q):
            return refuse('只有普通追问可重新排队；新建会话或只读查询请直接重新发送。')
        if db.execute("SELECT 1 FROM jobs j JOIN envelopes e ON e.job=j.rowid WHERE j.account=?"
                      " AND j.rid=? AND e.waiting=1", (c['account'], parent)).fetchone():
            return refuse('原引用涉及待补口令会话，不能从控制台重排。')
        if post.guard.check(q, post.guard_words(c)):
            return refuse('原信命中安全拦截规则，不能重新排队。')
        if (row['owner'],) == (c['account'],) and not db.execute(
                'SELECT 1 FROM jobs WHERE account=? AND rid=?', (c['account'], parent)).fetchone():
            return refuse('单邮箱防回环检查未通过，未重新排队。')
        goal = None
        if anchor is not None:
            goal = db.execute('''SELECT rowid,rid,sid FROM jobs WHERE rowid=? AND account=?
                AND owner=? AND state='已有答复' AND delivery='SMTP已接收' AND sid<>''
                AND sid IS NOT NULL AND rid IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM envelopes e WHERE e.job=jobs.rowid AND e.waiting=1)
                AND NOT EXISTS (SELECT 1 FROM claims c WHERE c.job=jobs.rowid)
                AND NOT EXISTS (SELECT 1 FROM exceptions x WHERE x.job=jobs.rowid)''',
                (anchor, c['account'], row['owner'])).fetchone()
            if not goal or post.session_owner(db, c['account'], goal['sid']) != row['owner']:
                return refuse('只能选择本人已完成投递的普通任务作为会话锚点。')
            goal = goal['rid']
        else:
            sid, _, refusal = post.resolve_parent(db, c, row['owner'], parent, row['subject'])
            if refusal:
                return refuse('会话授权或引用检查未通过，未重新排队。')
            if not sid:
                ref = post.reference_state(db, c, row['owner'], parent, row['job'])
                if ref and ref[0] == 'waiting':
                    pred = db.execute('SELECT rid FROM jobs WHERE rowid=? AND account=? AND owner=?',
                                      (ref[1], c['account'], row['owner'])).fetchone()
                    if not pred or not pred['rid']:
                        return refuse('前序任务缺少回复标识，暂时无法自动续接。')
                    goal = pred['rid']
                elif ref:
                    labels = {'failed': '前序任务处理失败', 'unknown': '前序任务结果未知',
                              'cancelled': '前序任务已取消', 'incomplete': '前序任务尚未完成',
                              'unusable': '前序邮件未形成可续接的会话'}
                    return refuse(labels.get(ref[0], '前序任务不可用') + '，无法重新排队；请先处理前序任务。')
                else:
                    return refuse('原引用仍未匹配可用会话，未重新排队。')
        # Reconstruct only from the verified live IMAP message, never from
        # archived plaintext or attachments. Ordinary attachments and normal
        # reply-encryption envelopes are handled by the usual admission path.
        try:
            _, issues = post.mail_attachments(original, post.mail_bytes(c))
        except Exception:
            issues = ['附件解析异常']
        if issues:
            return refuse('原信附件异常，请由原邮箱重新发送以便完整校验附件。')
        since = post.stamp_now(post.timedelta(seconds=60))
        count = db.execute('''SELECT COUNT(*) FROM intake WHERE account=? AND owner=? AND stamp>?
            AND (disposition IS NULL OR disposition IN ('已建任务','安全拦截','限流','只读查询'))''',
            (c['account'], row['owner'], since)).fetchone()[0]
        if count >= post.rate_limit(c):
            return refuse('当前发件人已达限流窗口，未重新排队。')
        tag = hashlib.sha256(f"{iid}\0{row['mid']}".encode()).hexdigest()[:32]
        prior = db.execute('SELECT id,job FROM intake WHERE account=? AND mid GLOB ?',
                           (c['account'], f'<retry22-{tag}*')).fetchall()
        if any(item['job'] for item in prior):
            return refuse('该流水已关联重试任务，不重复排队。')
        derived = f"<retry22-{tag}{'-' + str(len(prior) + 1) if prior else ''}@codepost.invalid>"
        m = copy.deepcopy(original)
        for key in ('Message-ID', 'In-Reply-To', 'References'):
            del m[key]
        m['Message-ID'] = derived
        reference = goal or parent
        m['In-Reply-To'] = reference
        m['References'] = reference
        meta = dict(uid=row['uid'], box=row['box'], manual=True)
        try:
            post.enqueue(db, m, c, meta=meta)
            created = db.execute('''SELECT id,job,disposition FROM intake WHERE account=? AND mid=?''',
                                 (c['account'], derived)).fetchone()
            if not created or created['disposition'] != '已建任务' or not created['job']:
                return refuse('重新准入未形成可执行任务，请核对流水；不会自动再次排队。')
            job = created['job']
            post.intake_note(db, created['id'], '人工恢复', f'重排自流水 #{iid}')
            post.intake_note(db, iid, '人工恢复', f'任务 #{job} · 原引用未匹配 · 人工锚点 #{anchor}' if anchor else
                             f'任务 #{job} · 原引用未匹配 · 重查原引用')
            self.emit('会话', f"流水 #{iid} 人工重新排队 · 新流水 #{created['id']} · 新任务 #{job} · 原记录保留")
            return {'ok': True, 'job': job, 'message': f'已重新排队 · 新任务 #{job}，请查看新任务进度。'}
        finally:
            if 'reserved' in meta:
                with db:
                    db.execute("DELETE FROM claims WHERE job=? AND phase='intake'", (meta.pop('reserved'),))

    @staticmethod
    def resolve(db, iid, data):
        statuses = {'resolved': '已处理', 'deferred': '暂不处理', 'open': '恢复待处理'}
        status, note = data.get('status'), data.get('note')
        if (not isinstance(status, str) or status not in statuses or not isinstance(note, str)
                or len(note) > 1000 or re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]', note)
                or re.search(r'(?i)(?:密码|口令|授权码|令牌|password|token|secret|api[_-]?key)\s*(?:[:：=]|为|是)|Bearer\s+\S+', note)):
            raise ValueError()
        db.execute('CREATE TABLE IF NOT EXISTS resolutions(intake INTEGER PRIMARY KEY,status TEXT,note TEXT)')
        updated = db.execute('''INSERT INTO resolutions VALUES(?,?,?) ON CONFLICT(intake) DO UPDATE
            SET status=excluded.status,note=excluded.note
            WHERE status<>excluded.status OR note<>excluded.note''', (iid, status, note))
        if updated.rowcount:
            post.intake_note(db, iid, '人工处置', statuses[status] + (' · 有备注' if note else ''))
        return {'ok': True}

    def emit(self, area, text, level='INFO'):
        audit.log(self.folder, area, text, level)

    def mail(self, action, data):
        if action == 'enqueue':
            ids = data.get('selected')
            if (not isinstance(ids, list) or not 1 <= len(ids) <= 30 or
                    any(not isinstance(i, str) or i not in self.tickets for i in ids) or len(set(ids)) != len(ids)):
                raise ValueError()
            selected = sorted(self.tickets[i] for i in ids)
            if audit.capacity(self.folder):
                raise RuntimeError()
        if action == 'preview':
            ticket = data.get('ticket')
            if not isinstance(ticket, str) or ticket not in self.tickets:
                raise ValueError()
            uid, saved, expected = self.tickets[ticket]
        c = desk.load(self.folder / 'settings.json')
        pw = desk.credential(c['account'])
        if not pw:
            raise ValueError()
        self.emit('IMAP', '只读查看邮件' if action == 'preview' else '手动扫描收件箱' if action == 'scan' else f'手动收取所选 {len(ids)} 封')
        import scheduler
        with closing(scheduler.connect(self.folder)) as db, post.inbox(c, pw) as box:
            # Fresh desktop installs can have an empty DB. open_db also performs
            # crash recovery, so never run it on a live worker's connection.
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='claims'").fetchone():
                lock = desk.lock_open(self.folder)
                if lock is None:
                    raise RuntimeError()
                try:
                    with closing(post.open_db(self.folder / 'queue.db')):
                        pass
                finally:
                    desk.lock_close(lock)
            validity, _ = post.mailbox_ids(box, defer_search=True)
            key = json.dumps([c['account'], c['imap'], validity])
            if action == 'scan':
                return self.scan(db, c, box, key, data.get('before', 4294967296),
                                 data.get('preview') is True, data.get('searchable') is True)
            if action == 'preview':
                if saved != key:
                    raise ValueError()
                try:
                    body, _ = self.preview(db, box, uid, c, expected)
                except Exception:
                    self.emit('IMAP', '只读查看失败', 'WARN')
                    return {'error': '正文无法读取或邮件已变化，请在邮箱核对。'}
                self.emit('IMAP', '只读查看完成')
                return {'body': body}
            if any(saved != key for _, saved, _ in selected):
                raise ValueError()
            accepted = 0
            for uid, _, expected in selected:
                if self.closed.is_set():
                    raise RuntimeError()
                iid = post.receive_uid(db, c, pw, box, key, str(uid).encode(), self.emit,
                                       lambda text: self.emit('IMAP', text), expected)
                accepted += int(bool(iid))
            self.emit('IMAP', f'手动收取完成 · 新增流水 {accepted} 条')
            return {'accepted': accepted}

    @staticmethod
    def preview(db, box, uid, c, expected):
        msg = post.fetch(box, str(uid).encode(), c)  # bounded BODY.PEEK, never STORE
        if (not msg or is_diagnostic(msg) or
                (post.admit(msg, c), post._message_id(msg)) != expected):
            raise ValueError()
        files = sum(1 for x in msg.walk() if x.is_attachment() or x.get_filename())
        # A reply to a password prompt can be a bare key, even when quoted
        # history makes the preview look multiline. Never consume it here.
        _, candidates = post._reply_reference(db, c['account'], expected[0], msg,
                                              str(msg['Subject']), lambda *args: None)
        if post.mentions_key_prompt(db, c['account'], candidates):
            return '（口令回复的明文内容已隐藏）', files
        parts = post._content_parts(msg, 'text/plain') or post._content_parts(msg, 'text/html')
        if len(parts) != 1 or parts[0].defects:
            raise ValueError()
        part = parts[0]
        text = post._part_text(part)
        if part.get_content_type() == 'text/html':
            text = post.html_text(text)
        elif str(part.get_param('format')).lower() == 'flowed':
            text = post.flowed_text(text, str(part.get_param('delsp')).lower() == 'yes')
        text = re.sub(r'(?m)^([ \t>]*>[ \t>]*)', '', text)
        return sealed.redact_controls(text), files

    @staticmethod
    def sent_time(header):
        try:
            dates = header.get_all('Date', [])
            if len(dates) == 1 and dates[0].datetime and dates[0].datetime.tzinfo:
                return dates[0].datetime.astimezone(timezone.utc).isoformat()
        except (ValueError, OverflowError, IndexError, TypeError):
            pass  # A malformed optional date must not discard a candidate.
        return None

    def scan(self, db, c, box, key, before, preview=False, searchable=False):
        if type(before) is not int or not 0 < before <= 4294967296:
            raise ValueError()
        status, rows = box.uid('SEARCH', None, 'ALL')
        if status != 'OK':
            raise RuntimeError()
        uids = sorted((int(u) for u in rows[0].split() if 0 < int(u) < before), reverse=True)
        failed = 0
        # Bound the local filter payload separately from the per-message PEEK.
        # Omit entire bodies that do not fit; the UI reports incomplete coverage.
        remaining = 8 * 1024 * 1024
        items, tickets, seen = [], {}, set()
        for uid in uids[:30]:
            if self.closed.is_set():
                raise RuntimeError()
            try:
                header = post.fetch_headers(box, str(uid).encode())
                if not header:
                    failed += 1
                    continue
                if is_diagnostic(header):
                    continue
                owner = post.admit(header, c)
                mid = post._message_id(header)
            except Exception:
                failed += 1
                continue
            if not owner or db.execute('SELECT 1 FROM intake WHERE account=? AND owner=? AND mid=?',
                                       (c['account'], owner, mid)).fetchone():
                continue
            if db.execute('SELECT 1 FROM jobs WHERE account=? AND (rid=? OR (owner=? AND mid=?))',
                          (c['account'], mid, owner, mid)).fetchone():
                continue
            if (owner, mid) in seen:
                continue
            if owner == c['account']:
                parent, _ = post._reply_reference(db, owner, owner, header, str(header['Subject']), lambda *args: None)
                if parent and not db.execute('SELECT 1 FROM jobs WHERE account=? AND rid=?', (owner, parent)).fetchone():
                    continue
            seen.add((owner, mid))
            ticket = secrets.token_urlsafe(24)
            tickets[ticket] = uid, key, (owner, mid)
            item = dict(uid=uid, ticket=ticket, sender=owner, sent=self.sent_time(header),
                        subject=post.brief(sealed.redact_controls(str(header['Subject'])),
                                           65536 if searchable else 140))
            if preview:
                try:
                    body, item['files'] = self.preview(db, box, uid, c, (owner, mid))
                    if searchable and len(body) <= remaining:
                        item['searchText'] = body
                        remaining -= len(body)
                    flat = ' '.join(body.split())
                    item['summary'] = flat[:160] + ('…' if len(flat) > 160 else '')
                except Exception:
                    item['summary'] = '摘要读取失败，请查看详情或核对邮箱。'
            items.append(item)
        self.tickets = tickets
        self.emit('IMAP', f'手动扫描完成 · 可选 {len(items)} 封 · 邮件头失败 {failed} 封')
        return {'items': items, 'failed': failed, 'scanned': min(len(uids), 30),
                'before': uids[29] if len(uids) > 30 else None}
