import sqlite3
import imaplib
import smtplib
import socket
import ssl
import time
import uuid
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import post as p


STARTUP_HINTS = {
    'EADDRINUSE': '端口已占用，请检查监听冲突',
    'permission': '检查工程目录权限、端口限制和安全软件',
    'CLI': '用同一程序执行 serve --help，核对 --hostname 和 --port，勿选桌面版',
    'config': '检查用户及工程的 opencode.json / opencode.jsonc 和插件设置',
    'runtime': '执行 where.exe opencode 和 node --version，检查 CLI 安装和 PATH',
    'database': '检查 OpenCode 数据目录权限、磁盘空间和数据库锁',
    'auth': '核对 CLI 是否支持 OPENCODE_SERVER_PASSWORD 和 Basic 认证',
}


def reason(e):
    if isinstance(e, p.NotSent) and e.__context__:
        e = e.__context__
    hint = "请核对服务状态、接口版本和参数"
    if isinstance(e, p.ChannelError):
        return str(e)
    if isinstance(e, p.ServiceExit):
        hint = STARTUP_HINTS.get(getattr(e, 'category', None),
                                 '请在工程目录检查同一程序的 --version 和 serve --help')
        return f'OpenCode 服务提前退出 · 退出码 {e.code} · {hint}'
    if isinstance(e, RuntimeError) and e.args in [('健康检查未就绪',), ('API版本不兼容',)]:
        return 'OpenCode · ' + e.args[0]
    if isinstance(e, p.UIDError):
        return str(e)
    if isinstance(e, FileNotFoundError) and e.args == ('opencode',):
        return '未找到 OpenCode CLI，请在「服务器与 OpenCode」选择桌面版 resources 下的 opencode-cli.exe 或独立 opencode.exe、opencode.cmd'
    if isinstance(e, PermissionError):
        hint = '检查程序、工程目录权限和安全软件限制'
    elif isinstance(e, TimeoutError):
        hint = "超时，请检查网络和端口"
    elif isinstance(e, socket.gaierror):
        hint = "主机名无法解析，请检查 DNS"
    elif isinstance(e, ConnectionRefusedError):
        hint = "连接被拒绝，请检查服务及端口"
    elif isinstance(e, ssl.SSLError):
        hint = "检查 TLS 模式、证书及系统时间"
    elif isinstance(e, (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error)):
        hint = "检查登录名、密码及协议权限"
    elif isinstance(e, smtplib.SMTPResponseException):
        hint = "SMTP 状态 " + str(e.smtp_code)
    elif isinstance(e, p.HttpFailure):
        hint = f"HTTP {e.code}，请检查服务密码或接口版本"
    elif isinstance(e, sqlite3.Error):
        hint = '检查数据库占用、目录写权限和剩余空间'
    elif isinstance(e, smtplib.SMTPRecipientsRefused):
        codes = sorted({str(value[0]) for value in e.recipients.values() if value and isinstance(value[0],int)})
        hint = '收件地址被拒绝 · SMTP ' + ','.join(codes) + '，请检查地址和转发权限'
    elif isinstance(e, OSError):
        hint = '检查文件占用、目录权限、磁盘空间或网络状态'
    codes = []
    for name in ('errno','winerror','smtp_code','sqlite_errorcode','verify_code'):
        value = getattr(e,name,None)
        if type(value) is int:
            codes.append(f'{name}={value}')
    return ' · '.join([type(e).__name__, *codes, hint])


def run(c, pw, token, emit):
    p.validate(c)
    api = p.API(c, token) if isinstance(token, str) else token
    for name in ["IMAP", "SMTP", "OpenCode"]:
        start = time.monotonic()
        stage = "连接"

        def mark(step):
            nonlocal stage
            stage = step
            emit(name, step + " …", "INFO")

        try:
            if name == "IMAP":
                with p.inbox(c, pw, mark) as box:
                    mark("只读打开成功，检查 UID")
                    p.mailbox_ids(box, mark)
            elif name == "SMTP":
                p.smtp(c, pw, mark=mark)
            else:
                api.check(mark)
            emit(name, f"通过 · {round((time.monotonic() - start) * 1000)} ms", "INFO")
        except Exception as e:
            emit(name, stage + " 失败 · " + reason(e), "ERROR")


def loopback(c, pw, emit):
    tag = "CodePost-" + uuid.uuid4().hex
    m = EmailMessage()
    m["To"] = m["From"] = c["account"]
    m["Subject"] = tag
    m["Date"] = formatdate()
    m["Message-ID"] = make_msgid(domain=c["account"].split("@")[1])
    m["Auto-Submitted"] = "auto-generated"
    m.set_content(p.sign(tag))
    emit("回环", "开始：仅发至通道自身", "INFO")
    p.smtp(c, pw, m)
    emit("回环", "SMTP 已接收，等待 INBOX", "INFO")
    for i in range(7):
        if i:
            time.sleep(5)
        emit('回环', f'IMAP 验收 · 第 {i+1} 轮', 'INFO')
        with p.inbox(c, pw) as box:
            code, data = box.uid("SEARCH", None, "HEADER", "Subject", tag)
            if code != "OK":
                raise RuntimeError()
            for uid in data[0].split():
                got = p.fetch(box, uid)
                if (
                    got
                    and got["Subject"] == tag
                    and tag in got.get_body(preferencelist=("plain",)).get_content()
                ):
                    emit("回环", "收件箱已验证 · 自发自收通过", "INFO")
                    return
    emit("回环", "SMTP 已接收但未检索到，检查延迟、归档规则或垃圾箱", "WARN")
