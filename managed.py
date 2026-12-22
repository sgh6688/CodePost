"""Private on-demand OpenCode instance. Serialize lifecycle transitions, not requests."""
import os, secrets, shutil, signal, socket, subprocess, sys, time
from pathlib import Path
from threading import Thread, RLock
from contextlib import contextmanager
import checks
import post


def windows_job(proc):
    # The launcher waits for a byte, so no descendants escape before assignment.
    import ctypes as c
    from ctypes import wintypes as w
    k = c.WinDLL('kernel32', use_last_error=True)
    k.CreateJobObjectW.restype = w.HANDLE
    h = w.HANDLE(k.CreateJobObjectW(None, None))
    if not h.value:
        raise c.WinError(c.get_last_error())
    try:
        class Basic(c.Structure):
            _fields_ = [('user', c.c_longlong), ('job', c.c_longlong), ('flags', w.DWORD),
                        ('min', c.c_size_t), ('max', c.c_size_t), ('count', w.DWORD),
                        ('mask', c.c_size_t), ('priority', w.DWORD), ('sched', w.DWORD)]
        class Extended(c.Structure):
            _fields_ = [('base', Basic), ('io', c.c_ulonglong * 6), ('memory', c.c_size_t * 4)]
        info = Extended()
        info.base.flags = 0x2000  # KILL_ON_JOB_CLOSE
        if not k.SetInformationJobObject(h, 9, c.byref(info), c.sizeof(info)) or not k.AssignProcessToJobObject(h, w.HANDLE(int(proc._handle))):
            raise c.WinError(c.get_last_error())
        return lambda: k.CloseHandle(h)
    except BaseException:
        k.CloseHandle(h)
        raise


def desktop_cli(target):
    target = Path(target)
    if target.name.lower() == 'opencode.exe' and target.parent.name.lower() in (
        'ai.opencode.desktop','ai.opencode.desktop.beta','ai.opencode.desktop.dev'
    ):
        return target.parent / 'resources' / 'opencode-cli.exe'
    return None


def locate(explicit='', windows=os.name == 'nt'):
    if explicit:
        target = Path(explicit)
        if not target.is_absolute() or not target.is_file():
            return None
        bundled = desktop_cli(target)
        if bundled is not None:
            return str(bundled) if bundled.is_file() else None
        if target.name.lower() not in ('opencode.exe','opencode-cli.exe','opencode.cmd','opencode.bat','opencode'):
            return None
        if target.suffix.lower() in ('.cmd','.bat') and any(c in explicit for c in '&|<>^%!()"\r\n'):
            return None
        return str(target) if target.is_file() else None
    if not windows:
        return shutil.which('opencode', path=os.environ.get('PATH',''))
    dirs = [Path(v.strip('"')) for v in os.environ.get('PATH','').split(';') if v]
    for var, sub in [('APPDATA','npm'), ('USERPROFILE','.opencode/bin'), ('USERPROFILE','scoop/shims'), ('LOCALAPPDATA','Programs/OpenCode'), ('ProgramFiles','nodejs'), ('LOCALAPPDATA','Programs/ai.opencode.desktop/resources'), ('ProgramFiles','ai.opencode.desktop/resources')]:
        if os.environ.get(var):
            dirs.append(Path(os.environ[var])/sub)
    for folder in dirs:
        if folder.is_absolute():
            for name in ('opencode.exe','opencode.cmd','opencode.bat','opencode-cli.exe'):
                found = locate(str(folder/name), windows=True)
                if found:
                    return found
    return None


# Only fixed labels cross the logging boundary, never child text or exceptions.
_PATTERNS = {
    'EADDRINUSE': ('eaddrinuse', 'address already in use', 'port already in use', '端口被占用'),
    'permission': ('eacces', 'eperm', 'permission denied', 'access is denied', 'winerror 5', '拒绝访问'),
    'runtime': ('enoent', 'not recognized', 'cannot find module', 'module_not_found', 'winerror 2]', '不是内部或外部命令'),
    'CLI': ('unknown flag', 'unknown argument', 'unknown option', 'unknown command', 'unrecognized option', 'usage: opencode'),
    'config': ('invalid config', 'configinvalid', 'config is invalid', 'configuration is invalid', 'config file', 'opencode.json', 'plugin error'),
    'database': ('sqlite', 'database is locked', 'enospc'),
    'auth': ('unauthorized', 'authentication failed'),
}


def _drain(stream, result, name):
    # Bounded overlap for split keywords. Continue draining after readiness so
    # a verbose server can never stall on a full stdout/stderr pipe.
    previous = b''
    with stream:
        while True:
            block = stream.read1(8192)
            if not isinstance(block, bytes) or not block:
                return
            if result[name] in _PATTERNS:
                continue
            data = previous + block
            previous = data[-96:]
            try:
                text = data.decode('utf8')
            except UnicodeDecodeError:
                text = data.decode('gb18030', errors='replace')
            text = text.lower()
            result[name] = next((key for key, words in _PATTERNS.items()
                                 if any(word in text for word in words)), '未识别')


def _path(value):
    text = str(value)
    if '@' in text or not text.isprintable() or '://' in text:
        return '[路径已隐藏]'
    return text[:320]


def _windows_args(args):
    # Pass one raw command line through the Python job gate for batch shims.
    # list2cmdline uses CRT quoting, not cmd /s /c's outer quote pair.
    exe, *options = args
    if not exe.lower().endswith(('.cmd', '.bat')):
        return args
    if any(c in exe for c in '&|<>^%!()"\r\n') or not all(
            (item in ('{}','limit=1') or item.replace('-', '').replace('.', '').replace('_','').isalnum()) for item in options):
        raise ValueError('不安全的批处理路径或参数')
    cmd = os.environ['SystemRoot'] + r'\System32\cmd.exe'
    return [f'"{cmd}" /d /v:off /s /c ""{exe}" {" ".join(options)}"']


_GATE = """
import subprocess, sys
if sys.stdin.buffer.read(1) != b'1':
    sys.exit(1)
args = sys.argv[1] if len(sys.argv) == 2 else sys.argv[1:]
sys.exit(subprocess.call(args, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW))
"""


class Service:
    def __init__(self, directory, emit, pure=False, executable=""):
        self.directory = Path(directory)
        self.emit = emit
        self.executable = executable
        self.pure = pure
        self.proc = self.release = self.api = None
        self.last = 0
        self._lock = RLock()
        self._active = 0
        self._probing = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        p = self.proc
        if p is None:
            return
        if self.release:
            self.release()
            self.release = None
        elif os.name == 'nt':
            p.kill()
        else:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            if os.name != 'nt':
                os.killpg(p.pid, signal.SIGKILL)
            else:
                p.kill()
            p.wait(5)
        self.proc = self.api = None
        self.emit('OpenCode', '托管实例已释放', 'INFO')

    def tick(self, now=None):
        if not self._lock.acquire(blocking=False):
            return
        try:
            if not self._active and self.proc and (self.proc.poll() is not None or
                    (time.monotonic() if now is None else now) - self.last >= 900):
                self.close()
        finally:
            self._lock.release()

    def start(self):
        started = time.monotonic()
        stage = '准备工程目录'
        output = {'stderr': '未启动', 'stdout': '未启动'}
        readers = []

        def mark(step):
            nonlocal stage
            stage = step

        try:
            api = self._launch(mark, output, readers)
        except Exception as error:
            if isinstance(error, post.ServiceExit):
                for reader in readers:
                    reader.join(.2)
                error.category = next((v for v in output.values() if v in _PATTERNS), None)
            detail = checks.reason(error)
            if isinstance(error, OSError):
                number = getattr(error, 'winerror', None) or error.errno
                if number is not None:
                    detail += f' · 系统错误码 {number}'
            elapsed = round((time.monotonic() - started) * 1000)
            self.emit('OpenCode', f'{stage}失败 · {elapsed} ms · {detail} · '
                      f'stderr={output["stderr"]} · stdout={output["stdout"]}',
                      'INFO' if self._probing else 'ERROR')
            raise
        self.api = api
        self.last = time.monotonic()
        self.emit('OpenCode', f'健康及会话 API 就绪 · {round((self.last-started)*1000)} ms', 'INFO')
        return api

    def _launch(self, mark, output, readers):
        self.directory.mkdir(parents=True, exist_ok=True)
        mark('定位 CLI')
        exe = locate(self.executable)
        if not exe:
            raise FileNotFoundError('opencode')
        mark('分配回环端口')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        secret = secrets.token_urlsafe(32)
        env = dict(os.environ, OPENCODE_SERVER_PASSWORD=secret, OPENCODE_SERVER_USERNAME='opencode')
        args = [exe, 'serve'] + (['--pure'] if self.pure else []) + ['--hostname','127.0.0.1','--port',str(port)]
        kw = dict(cwd=self.directory, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.emit('OpenCode', f'正在启动本机专用实例 · {_path(exe)} · cwd={_path(self.directory)} · '
                  f'{" ".join(args[1:])}', 'INFO')
        mark('创建进程')
        if os.name == 'nt':
            self.proc = subprocess.Popen([sys.executable, '-I', '-c', _GATE, *_windows_args(args)],
                                         stdin=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW, **kw)
            with self.proc.stdin as stream:
                mark('绑定 Windows Job')
                self.release = windows_job(self.proc)
                mark('放行 CLI')
                stream.write(b'1')
        else:
            self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, start_new_session=True, **kw)
        for name in output:
            output[name] = '无输出'
            thread = Thread(target=_drain, args=(getattr(self.proc, name), output, name), daemon=True)
            thread.start()
            readers.append(thread)
        api = post.API(dict(api_port=port), secret)
        mark('等待服务监听')
        deadline = time.monotonic() + 30
        while True:
            code = self.proc.poll()
            if code is not None:
                raise post.ServiceExit(code)
            if time.monotonic() >= deadline:
                raise TimeoutError()
            try:
                api.check(mark)
                return api
            except OSError:
                pass
            except RuntimeError as error:
                if error.args != ('健康检查未就绪',):
                    raise
            time.sleep(.2)

    def ready(self):
        self.tick()
        if self.proc:
            try:
                self.api.check()
                return self.api
            except Exception:
                self.close()
        for attempt in range(2):
            try:
                return self.start()
            except FileNotFoundError:
                self.close()
                raise
            except Exception:
                self.close()
                if attempt:
                    raise
                self.emit('OpenCode', '启动未成功，重试一次', 'INFO' if self._probing else 'WARN')

    def probe(self):
        with self._lock:
            # Pool owns the outage alert, not each nested launch attempt.
            self._probing = True
            try:
                if self._active and self.api:
                    self.api.check()
                else:
                    self.ready()
            finally:
                self._probing = False

    def check(self, mark):
        mark('检查自动启动及认证')
        self.ready().check(mark)

    @contextmanager
    def _request(self):
        import scheduler
        with self._lock:
            execution = scheduler.current()
            if execution:
                execution.check()
            try:
                api = self.api if self._active and self.api else self.ready()
            except Exception as exc:
                if execution:
                    raise post.Unavailable() from exc
                raise
            self._active += 1
        try:
            if execution:
                execution.check()
            yield api
        finally:
            with self._lock:
                self._active -= 1
                self.last = time.monotonic()

    def create(self):
        with self._request() as api:
            return api.create()

    def ask(self, sid, text):
        with self._request() as api:
            return api.ask(sid, text)