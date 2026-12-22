"""One-shot diagnostics; never use the job queue or advance its IMAP cursor."""
import secrets, sqlite3, time, json, re
from contextlib import closing, contextmanager
from copy import copy
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import post
from checks import reason

_PREFIX = 'CodePost-Diag-'
_HEADER = 'X-CodePost-Diagnostic'
_ROUNDS = 13
_PROMPT = '这是 CodePost 通信诊断。不要调用工具、访问文件或执行命令。请只回复两个字：收到'
_ACK = '收到'


def is_diagnostic(m):
    return _HEADER in m or any(_PREFIX.lower() in str(s).lower()
                               for s in m.get_all('Subject', []))


def _message(c, target):
    m = EmailMessage()
    m['From'] = c['account']
    m['To'] = target
    m['Subject'] = _PREFIX + secrets.token_hex(16)
    m[_HEADER] = '1'
    m['Date'] = formatdate()
    m['Message-ID'] = make_msgid(domain=c['account'].split('@')[1])
    if target == c['account']:
        m.set_content(post.sign(str(m['Subject'])))
    else:
        m.set_content(post.sign('您好！这是 CodePost 飞笺的通信测试邮件。\n\n请直接回复本邮件，保留完整主题和编号，正文顶部仅写“收到”（纯文本）。本次通信测试不调用 AI 模型。'))
    return m


def _matches(c, sent, m, stage):
    subject = str(sent['Subject'])
    if (m.defects or len(m.get_all('Auto-Submitted', [])) > 1
            or 'Cc' in m or 'Bcc' in m):
        return False
    if stage == '回信':
        # post.reply intentionally marks automated replies; require both headers
        # before removing only these two for the usual address checks.
        if (m.get_all('Auto-Submitted') != ['auto-replied']
                or m.get_all('X-Auto-Response-Suppress') != ['All']
                or m.get_all('In-Reply-To') != [sent['In-Reply-To']]):
            return False
        m = copy(m)
        del m['Auto-Submitted'], m['X-Auto-Response-Suppress']
    elif m.get_all('In-Reply-To', []) not in ([], [sent['Message-ID']]):
        return False
    rules = c if stage else dict(c, key=subject)
    if post.admit(m, rules) != sent['To'] or m['To'].defects or m['Message-ID'].defects:
        return False
    if sent['To'] != c['account']:
        return (m['Message-ID'] != sent['Message-ID'] and str(m['Subject']).endswith(subject)
                and post.body(m).strip() == _ACK)
    expected = {'提问': _PROMPT, '回信': _ACK}.get(stage, subject)
    return (m['Subject'] == subject and m['Message-ID'] == sent['Message-ID']
            and post.body(m) == expected)


def _scope(c):
    return json.dumps([c['account'],c.get('login',''),c['imap'],c['imap_port'],c['imap_mode']])


@contextmanager
def _store(path):
    with closing(sqlite3.connect(path,timeout=1)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS probes(scope TEXT, target TEXT, subject TEXT, mid TEXT, created REAL, PRIMARY KEY(scope,target))')
        db.execute('DELETE FROM probes WHERE created < ?', (time.time()-7*86400,))
        yield db


def _records(c,path):
    if not path.exists():
        return {}
    with _store(path) as db:
        return {t:(s,m) for t,s,m in db.execute('SELECT target,subject,mid FROM probes WHERE scope=?',(_scope(c),)) if t in c['allow'] and t!=c['account']}


def pending_targets(c,path):
    return set(_records(c,path))


def verify(c,pw,targets,emit,cancel,store):
    post.validate(c)
    if not targets or any(t not in c['allow'] or t==c['account'] for t in targets):
        raise ValueError('请选择待校验的其他授权邮箱')
    rows=_records(c,store)
    pending={}
    for t in targets:
        if t not in rows:
            emit('通信',t+' · 没有待校验的测试信','WARN')
            continue
        subject,mid=rows[t]
        if not re.fullmatch(_PREFIX+'[0-9a-f]{32}',subject):
            raise post.ChannelError('测试编号异常，请重新发送测试信')
        sent=EmailMessage()
        sent['Subject'],sent['Message-ID'],sent['To']=subject,mid,t
        pending[t]=sent
    def verified(t):
        with _store(store) as db:
            db.execute('DELETE FROM probes WHERE scope=? AND target=? AND subject=?',(_scope(c),t,rows[t][0]))
    _wait(c,pw,pending,emit,cancel,verified=verified)


def _wait(c, pw, pending, emit, cancel, stage='', verified=None):
    area = '全链路' if stage else '通信'
    for i in range(1 if verified else _ROUNDS):
        if not pending or cancel.is_set() or (i and cancel.wait(5)):
            return
        emit(area,f'{stage} IMAP 查询 · 第 {i+1} 轮 · 待验 {len(pending)} 封','INFO')
        with post.inbox(c, pw) as box:
            for target, sent in list(pending.items()):
                if cancel.is_set():
                    return
                token = str(sent['Subject']).split()[-1]
                status, data = box.uid('SEARCH', None, 'HEADER', 'Subject', token)
                if status != 'OK':
                    raise RuntimeError()
                for uid in data[0].split():
                    if cancel.is_set():
                        return
                    emit(area, f'读取候选邮件 UID {int(uid)}','INFO')
                    m = post.fetch(box, uid)
                    try:
                        matched = m and _matches(c, sent, m, stage)
                    except (ValueError, LookupError, TypeError, AttributeError) as exc:
                        emit(area, f'候选邮件无法核验 · {type(exc).__name__}', 'WARN')
                        continue
                    if matched:
                        if stage:
                            return m
                        if verified:
                            verified(target)
                        emit(area, target + ' · 收件验证通过', 'INFO')
                        del pending[target]
                        break
    for target in pending:
        tail = (stage + '待确认') if stage or not verified else '待确认 · 尚未收到合格回复，请对方回复后再点「校验回复」'
        emit(area, target + ' · ' + tail, 'WARN')


def _chain(c, pw, service_factory, emit, cancel):
    me = c['account']
    question = _message(c, me)
    question.replace_header('Subject', c['key'] + ' ' + question['Subject'])
    question.set_content(post.sign(_PROMPT))
    emit('全链路','开始提交测试提问','INFO')
    post.smtp(c, pw, question)
    emit('全链路', '测试提问已提交，等待收件', 'INFO')
    got = _wait(c, pw, {me: question}, emit, cancel, '提问')
    if not got or cancel.is_set():
        return
    with service_factory(c, emit) as service:
        if cancel.is_set():
            return
        emit('全链路', '检查 OpenCode 通道', 'INFO')
        service.check(lambda step: emit('全链路', step, 'INFO'))
        if cancel.is_set():
            return
        emit('全链路','创建独立测试会话','INFO')
        sid = service.create()
        if cancel.is_set():
            return
        emit('全链路', '提问已验收，提交固定问题', 'INFO')
        answer = service.ask(sid, post.body(got)).strip()
    if cancel.is_set():
        return
    if answer != _ACK:
        emit('全链路', '模型未按要求回答，已阻止回信', 'ERROR')
        return
    reply = post.reply(dict(account=me, owner=me, mid=got['Message-ID'], result=answer,
                            rid=make_msgid(domain=me.split('@')[1]),
                            subject=c['key'] + ' ' + _PREFIX + secrets.token_hex(16)))
    reply[_HEADER] = '1'
    emit('全链路','开始提交测试回信','INFO')
    post.smtp(c, pw, reply)
    emit('全链路', '回信已提交，等待收件', 'INFO')
    if _wait(c, pw, {me: reply}, emit, cancel, '回信'):
        emit('全链路', '回信已验证 · 全链路通过', 'INFO')


def run(c, pw, targets, full, service_factory, emit, cancel, store=None):
    """Reject invalid requests before I/O. Report operational outcomes via emit only."""
    post.validate(c)
    targets = list(dict.fromkeys(targets))
    if type(full) is not bool or not (targets or full):
        raise ValueError('请选择通信邮箱或明确启用全链路测试')
    if any(t not in c['allow'] for t in targets):
        raise ValueError('仅可选择允许通信的邮箱')
    if full and c['account'] not in c['allow']:
        raise ValueError('全链路测试需先允许通道自身邮箱')

    if full and targets and targets != [c['account']]:
        raise ValueError('全链路测试仅可发送至通道自身邮箱')
    if cancel.is_set():
        return
    if full:
        try:
            _chain(c, pw, service_factory, emit, cancel)
        except post.NotSent as exc:
            emit('全链路', '邮件未发出，请检查 SMTP 配置和权限 · '+reason(exc), 'ERROR')
        except Exception as exc:
            emit('全链路', '诊断中断 · '+reason(exc)+' · 执行状态未知，请核对收件箱和会话，不自动重试', 'WARN')
        return

    if any(t!=c['account'] for t in targets):
        if store is None:
            raise ValueError('缺少通信测试记录位置')
        with _store(store):
            pass
    pending = {}
    for target in targets:
        if cancel.is_set():
            return
        sent = _message(c, target)
        try:
            emit('通信', target+' · SMTP 开始提交测试信','INFO')
            post.smtp(c, pw, sent)
        except post.NotSent as exc:
            emit('通信', target + ' · 未发出，请检查 SMTP 配置和权限 · '+reason(exc), 'ERROR')
        except Exception as exc:
            emit('通信', target + ' · SMTP 提交状态未知，不自动重发 · '+reason(exc), 'WARN')
        else:
            if target == c['account']:
                pending[target]=sent
                emit('通信',target+' · SMTP 已接收，等待自收','INFO')
            else:
                try:
                    with _store(store) as db:
                        db.execute('INSERT OR REPLACE INTO probes VALUES(?,?,?,?,?)',
                                   (_scope(c),target,str(sent['Subject']),str(sent['Message-ID']),time.time()))
                except sqlite3.Error as exc:
                    emit('通信',target+' · SMTP 已接收，但无法保存本次编号，请人工核对，不自动重发 · '+reason(exc),'ERROR')
                else:
                    emit('通信',target+' · SMTP 已接收，请在对方回复后点击「校验回复」','INFO')
    try:
        _wait(c, pw, pending, emit, cancel)
    except Exception as exc:
        for target in pending:
            emit('通信', target + ' · 收件待确认，请检查 IMAP · '+reason(exc), 'WARN')
