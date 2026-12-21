"""Isolated TLS mail integration test. Requires openssl 3. No external mailbox."""

import os
import shutil
import socketserver
import ssl
import subprocess
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import checks
from test_post import C


class Mail(socketserver.StreamRequestHandler):
    def reply(self, s):
        self.wfile.write(s.encode() + b"\r\n")

    def handle(self):
        if self.server.kind == "imap":
            self.imap()
        else:
            self.smtp()

    def imap(self):
        self.reply("* OK local")
        while True:
            line = self.rfile.readline().decode().strip()
            if not line:
                return
            tag, cmd, *params = line.split()
            if cmd == "CAPABILITY":
                self.reply("* CAPABILITY IMAP4rev1")
            elif cmd == "EXAMINE":
                self.reply("* 1 EXISTS")
                self.reply("* OK [UIDVALIDITY 50] valid")
                if not getattr(self.server, 'omit_next', False):
                    self.reply("* OK [UIDNEXT 2] next")
            elif cmd == 'STATUS':
                self.reply('* STATUS "INBOX" (UIDVALIDITY 50)' if getattr(self.server, 'omit_both', False)
                           else '* STATUS "INBOX" (UIDNEXT 2 UIDVALIDITY 50)')
            elif cmd == "UID" and params[0] == "SEARCH":
                ids = [str(i) for i,raw in enumerate(messages,1)
                       if params[-1] == 'ALL' or 'UID' in params or params[-1].encode() in raw]
                self.reply(('* SEARCH ' + ' '.join(ids)).rstrip())
            elif cmd == "UID" and params[0] == "FETCH":
                assert "BODY.PEEK[]" in line
                uid = int(params[1])
                body = messages[uid-1]
                self.reply(f"* {uid} FETCH (UID {uid} BODY[]<0> {{" + str(len(body)) + "}")
                self.wfile.write(body + b")\r\n")
            elif cmd == "LOGOUT":
                self.reply("* BYE closed")
                return
            elif cmd != "LOGIN":
                raise AssertionError(cmd)
            self.reply(tag + " OK done")

    def smtp(self):
        self.reply("220 local")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            cmd = line.split()[0].upper()
            if cmd == b"EHLO":
                self.reply("250-local")
                self.reply("250 AUTH PLAIN")
            elif cmd == b"AUTH":
                self.reply("235 OK")
            elif cmd == b"DATA":
                self.reply("354 enter")
                body = b""
                while True:
                    chunk = self.rfile.readline()
                    if not chunk or chunk == b".\r\n":
                        break
                    body += chunk
                messages.append(body)
                self.reply("250 accepted")
            else:
                self.reply("250 OK")


if __name__ == "__main__":
    messages = []
    servers = []
    events = []

    def record(*args):
        events.append(args)
        print(*args)

    with tempfile.TemporaryDirectory() as folder:
        cert = Path(folder) / "cert.pem"
        key = Path(folder) / "key.pem"
        subprocess.run(
            [
                shutil.which("openssl"),
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                str(key),
                "-out",
                str(cert),
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
            ],
            check=True,
            stderr=subprocess.PIPE,
        )
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        c = dict(C)
        try:
            for kind in ("imap", "smtp"):
                server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Mail)
                server.kind = kind
                server.socket = ctx.wrap_socket(server.socket, server_side=True)
                servers.append(server)
                threading.Thread(target=server.serve_forever, daemon=True).start()
                c[kind] = "127.0.0.1"
                c[kind + "_port"] = server.server_address[1]
            with (
                patch.dict(os.environ, SSL_CERT_FILE=str(cert)),

                patch("socket.getfqdn", return_value="localhost.localdomain"),
            ):
                checks.run(c, "fixture", type("Stub", (), {"check":lambda self,mark:None})(), record)
                assert not messages and all(e[2] == "INFO" for e in events)
                servers[0].omit_next = True
                checks.run(c, "fixture", type("Stub", (), {"check":lambda self,mark:None})(), record)
                assert all(e[2] == 'INFO' for e in events)
                import post
                db = post.open_db(':memory:')
                assert '已建立起点' in post.poll(db, c, 'fixture')
                assert db.execute('SELECT uid FROM cursor').fetchone()[0] == 1
                db.close()
                checks.loopback(c, "fixture", record)
                assert len(messages) == 1 and "收件箱已验证" in events[-1][1]
                servers[0].omit_both = True
                checks.run(c, "fixture", type("Stub", (), {"check":lambda self,mark:None})(), record)
                assert any('UID SEARCH ALL' in e[1] for e in events)
                assert all(e[2] == 'INFO' for e in events)
                db = post.open_db(':memory:')
                assert '已建立起点' in post.poll(db, c, 'fixture')
                assert db.execute('SELECT uid FROM cursor').fetchone()[0] == 1
                if os.getenv('CODEPOST_V2_TEST'):
                    import desk, fixture, email, email.policy
                    from test_post import mail
                    env = dict(PATH=os.environ['PATH'], HOME=folder,TMPDIR=folder,
                        XDG_DATA_HOME=folder,XDG_CONFIG_HOME=folder,XDG_CACHE_HOME=folder,
                        SSL_CERT_FILE=str(cert),OPENCODE_DISABLE_MODELS_FETCH='true',
                        OPENCODE_DISABLE_AUTOUPDATE='true',OPENCODE_CONFIG_CONTENT=fixture.start())
                    if os.getenv('CODEPOST_BUNDLE_TEST'):
                        app = Path(folder)/'安装 测试'/'ai.opencode.desktop'
                        (app/'resources').mkdir(parents=True)
                        (app/'OpenCode.exe').touch()
                        shutil.copy2(shutil.which('opencode'),app/'resources'/'opencode-cli.exe')
                        c['opencode_path'] = str(app/'OpenCode.exe')
                    c.update(allow=[c['account']],workspace=folder)
                    with patch.dict(os.environ,env,clear=True),desk.service(c,record) as api:
                        api.check(print)
                        parent = None
                        for n in range(1,4):
                            messages.append(mail(str(n), sender=c['account'], parent=parent,
                                text='中文 hello').as_bytes(policy=email.policy.SMTP))
                            post.poll(db,c,'fixture',record)
                            assert post.step(db,c,api.create,api.ask,lambda m:post.smtp(c,'fixture',m),record)
                            answer = email.message_from_bytes(messages[-1],policy=email.policy.default)
                            assert post.body(answer)==f'fixture-{n}',answer.get_content()
                            assert 'CodePost 飞笺' in answer.get_content().replace('\r\n','\n')
                            parent = answer['Message-ID']
                            post.poll(db,c,'fixture',record)
                            assert db.execute('select count(*) from jobs').fetchone()[0]==n
                        assert db.execute('select count(distinct sid) from jobs').fetchone()[0]==1
                        print('PASS TLS IMAP -> real v2 + fixture -> TLS SMTP, 3 rounds, no self-loop')
                        import diagnostics
                        start_count = len(messages)
                        cursor = db.execute('select uid from cursor').fetchone()[0]
                        with patch.object(diagnostics,'_ROUNDS',1):
                            diagnostics.run(c,'fixture',[c['account']],False,desk.service,record,threading.Event())
                            assert '收件验证通过' in events[-1][1],events[-1]
                            diagnostics.run(c,'fixture',[c['account']],True,desk.service,record,threading.Event())
                            assert '全链路通过' in events[-1][1],events[-1]
                        assert len(messages)==start_count+3
                        assert cursor == db.execute('select uid from cursor').fetchone()[0]
                        post.poll(db,c,'fixture',record)
                        assert db.execute('select count(*) from jobs').fetchone()[0]==3
                        print('PASS communication + full diagnostic, cursor unchanged, no queued diagnostic')
                db.close()
        finally:
            for server in servers:
                server.shutdown()
                server.server_close()