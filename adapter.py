"""Version-selected OpenCode channel. No prompt or model output in arguments or logs."""
import json
import os
import re
import signal
import subprocess
import sys
import time

import managed
import post
import scheduler

# Only the gate can return 125. Never infer non-submission from CLI diagnostics.
_GATE = '''import os, subprocess, sys
if sys.stdin.buffer.read(1) != b'1': sys.exit(1)
body = sys.stdin.buffer.read()
target = sys.argv[1]
args = sys.argv[2] if target.lower().endswith(('.cmd', '.bat')) else sys.argv[2:]
if isinstance(args, str) and not os.path.isfile(target): sys.exit(125)
try:
    proc = subprocess.Popen(args, stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
except OSError:
    sys.exit(125)
proc.communicate(body)
sys.exit(1 if proc.returncode & 255 == 125 else proc.returncode)
'''


def parse_answer(raw, sid):
    parts = []
    done = False
    try:
        for line in raw.splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            kind = event['type']
            if kind == 'error':
                raise post.ChannelError('模型返回错误，请在同一工程核对模型、授权与服务可用性；勿自动重发')
            if event.get('sessionID') != sid:
                raise post.ChannelError('会话标识不一致，已阻止回信正文串线')
            if kind == 'step_start':
                done = False
                parts.clear()
            elif kind == 'text':
                parts.append(event['part']['text'])
            elif kind == 'step_finish':
                done = event['part']['reason'] == 'stop'
        answer = '\n'.join(parts).strip()
    except (ValueError, KeyError, TypeError, AttributeError):
        raise post.ChannelError('run 输出不是有效 JSON 事件，请核对 CLI 版本及插件') from None
    if not done or not answer:
        raise post.ChannelError('未收到完整结束事件或回答为空，执行状态未知，请核实会话')
    return answer


class Channel(managed.Service):
    v2 = False

    def __init__(self, directory, emit, pure=False, executable=''):
        def safe_emit(area, text, level):
            # The legacy service announces its executable and working directory.
            if text.startswith('正在启动本机专用实例'):
                text = '正在启动本机专用实例'
            emit(area, text, level)
        super().__init__(directory, safe_emit, pure, executable)

    def call(self, stage, args, body=b'', timeout=30):
        execution = scheduler.current() if stage == 'run' else None
        if execution:
            execution.check()
        started = time.monotonic()
        command = [self.executable, *args]
        release = None
        win = os.name == 'nt'
        opts = dict(start_new_session=True)
        if win:
            command = [sys.executable, '-I', '-c', _GATE, self.executable, *managed._windows_args(command)]
            opts = dict(creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            process = subprocess.Popen(command, cwd=self.directory, stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts)
        except OSError as exc:
            if execution:
                raise post.Unavailable() from exc
            raise
        with process as proc:
            def kill():
                nonlocal release
                if proc.poll() is not None:
                    return False
                if release:
                    release()  # KILL_ON_JOB_CLOSE also stops CLI descendants.
                    release = None
                elif win:
                    proc.kill()
                else:
                    os.killpg(proc.pid, signal.SIGKILL)
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    return False
                return True

            try:
                if win:
                    try:
                        release = managed.windows_job(proc)
                    except OSError as exc:
                        if execution:
                            raise post.Unavailable() from exc
                        raise
                if execution:
                    with execution.lock:
                        execution.check()
                        execution.kill = kill
                out, err = proc.communicate((b'1' if win else b'') + body, timeout=timeout)
            except BaseException as exc:
                if execution:
                    with execution.lock:
                        execution.terminated = execution.terminated or kill()
                else:
                    kill()
                if isinstance(exc, subprocess.TimeoutExpired):
                    if execution:
                        raise TimeoutError() from None
                    raise post.ChannelError(f'{stage} 超过 {timeout} 秒，已请求终止专用进程；请核对模型响应和插件') from None
                raise
            finally:
                if execution:
                    with execution.lock:
                        execution.kill = None
                if release:
                    release()
        elapsed = round((time.monotonic()-started)*1000)
        info = f'{stage} · 退出码 {proc.returncode} · {elapsed} ms'
        if proc.returncode:
            if win and execution and proc.returncode == 125:
                raise post.Unavailable()
            error = (err[:8192]+out[:2048]).lower()
            hint = '请在同一工程核对 opencode --version、api --help 和 run --help'
            for pattern, tip in [(b'401|403|unauthorized|api.key','核对模型认证与权限'),
                (b'econn|timed? ?out|proxy|certificate','核对模型服务地址、代理、证书与超时'),
                (b'config|plugin','核对工程配置、插件与用户配置'),
                (b'not found|cannot find|not recognized','核对程序路径、Node.js 和 PATH'),
                (b'permission|access denied|eacces','核对工程、数据目录权限或安全软件')]:
                if re.search(pattern,error):
                    hint=tip
                    break
            raise post.ChannelError(f'{info} · stderr {len(err)} 字节 · {hint}')
        self.emit('OpenCode', info, 'INFO')
        return out

    def check(self, mark):
        self.directory.mkdir(parents=True,exist_ok=True)
        exe = managed.locate(self.executable)
        if self.executable:
            from pathlib import Path
            selected = Path(self.executable)
            bundled = managed.desktop_cli(selected)
            if not selected.is_absolute() or not selected.is_file():
                raise post.ChannelError('所选程序文件不存在或不是绝对路径 · ' + managed._path(selected) + ' · 请选程序文件而非目录')
            if bundled is not None:
                if not exe:
                    raise post.ChannelError('已选桌面主程序，但未找到随附 CLI · ' + managed._path(bundled) + ' · 请核对 resources 下的 opencode-cli.exe 或选择独立 CLI')
                mark('识别到 OpenCode 桌面版，使用同一安装目录的 resources\\opencode-cli.exe')
            elif not exe:
                raise post.ChannelError('文件名或批处理路径不受支持 · 请选 opencode-cli.exe、opencode.exe 或 opencode.cmd，勿选快捷方式')
        if not exe:
            raise FileNotFoundError('opencode')
        self.executable = exe
        mark('检查 CLI')
        version = self.call('--version',['--version']).strip()
        match = re.fullmatch(rb'(?:opencode\s+)?v?([12])\.\d+\.\d+(?:[-+][\w.-]+)?',version,re.I)
        if not match:
            raise post.ChannelError('无法识别 CLI 版本，请选择 resources 下的 opencode-cli.exe 或独立 CLI，不选桌面主程序')
        self.v2 = match[1]==b'2'
        mark('版本 ' + match[1].decode() + (' · 独立 CLI，不调用模型' if self.v2 else ' · 本机服务'))
        if not self.v2:
            return super().check(mark)
        mark('验证独立进程和会话列表接口')
        self.probe()

    def probe(self):
        if not self.v2:
            return super().probe()
        try:
            data = json.loads(self.call('session.list',['api','--standalone','session.list','--param','limit=1']))
            if not isinstance(data['data'],list):
                raise ValueError()
        except (ValueError,TypeError,KeyError):
            raise post.ChannelError('session.list 返回格式异常，请核对 OpenCode CLI 版本') from None

    def create(self):
        if not self.v2:
            return super().create()
        try:
            sid = json.loads(self.call('session.create',['api','--standalone','session.create','--data','{}']))['data']['id']
            if not re.fullmatch(r'ses_[a-zA-Z0-9_-]+',sid):
                raise ValueError()
            return sid
        except (ValueError, KeyError,TypeError):
            raise post.ChannelError('session.create 未返回有效会话编号，未提交问题') from None

    def ask(self, sid, text):
        if not self.v2:
            return super().ask(sid,text)
        if not re.fullmatch(r'ses_[a-zA-Z0-9_-]+',sid):
            raise post.ChannelError('会话编号无效')
        execution = scheduler.current()
        timeout = execution.seconds if execution else 3600
        return parse_answer(self.call('run',['run','--standalone','--session',sid,'--format','json'],text.encode('utf8'),timeout),sid)
