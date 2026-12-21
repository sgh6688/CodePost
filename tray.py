"""Windows notification area, hosted on Tk's own message thread."""
import ctypes as c
import os
from pathlib import Path


def _icon_size(user, hwnd, small):
    # SM_CXSMICON / SM_CYSMICON or SM_CXICON / SM_CYICON.
    x, y = (49, 50) if small else (11, 12)
    if hasattr(user, 'GetDpiForWindow') and hasattr(user, 'GetSystemMetricsForDpi'):
        user.GetDpiForWindow.argtypes = (c.c_void_p,)
        dpi = user.GetDpiForWindow(hwnd)
        if dpi:
            metric = user.GetSystemMetricsForDpi
            return metric(x, dpi), metric(y, dpi)
    return user.GetSystemMetrics(x), user.GetSystemMetrics(y)


def enable_dpi_awareness():
    """Call before Tk creates any HWND. Keep Tk's system-wide font scaling."""
    if os.name == 'nt':
        c.windll.user32.SetProcessDPIAware()


def _load_icon(user, path, size):
    load = user.LoadImageW
    load.restype = c.c_void_p
    load.argtypes = (c.c_void_p, c.c_wchar_p, c.c_uint, c.c_int, c.c_int, c.c_uint)
    return load(None, str(path), 1, *size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE


def bind_window_icon(root, icon):
    """Supplement Tk's default iconbitmap with native small and large icons."""
    if os.name == 'nt':
        _bind_icons(root, icon, c.WinDLL('user32', use_last_error=True))


def _bind_icons(root, icon, user):
    user.GetAncestor.argtypes = (c.c_void_p, c.c_uint)
    user.GetAncestor.restype = c.c_void_p
    user.SendMessageW.argtypes = (c.c_void_p, c.c_uint, c.c_size_t, c.c_ssize_t)
    user.SendMessageW.restype = c.c_ssize_t
    user.DestroyIcon.argtypes = (c.c_void_p,)
    owned = {}

    def refresh(event):
        if event.widget is not root:
            return
        hwnd = user.GetAncestor(root.winfo_id(), 2)  # GA_ROOT: Tk wrapper
        if not hwnd:
            return
        for kind in (0, 1):  # ICON_SMALL, ICON_BIG
            size = _icon_size(user, hwnd, small=kind == 0)
            previous = owned.get(kind)
            if previous and previous[:2] == (hwnd, size):
                continue
            handle = _load_icon(user, icon, size)
            if handle:
                user.SendMessageW(hwnd, 0x80, kind, handle)  # WM_SETICON
                owned[kind] = (hwnd, size, handle)
                # WM_SETICON may return a Tk-owned handle. Never free that.
                if previous:
                    user.DestroyIcon(previous[2])

    def release(event):
        if event.widget is root:
            for hwnd, size, handle in owned.values():
                user.DestroyIcon(handle)
            owned.clear()

    root.bind('<Map>', refresh, add='+')
    root.bind('<Configure>', refresh, add='+')
    root.bind('<Destroy>', release, add='+')


class Tray:
    def __init__(self, icon):
        self.events = []
        self.secondary = self.available = False
        self.hwnd = self.icon = self.original = None
        if os.name == 'nt':
            try:
                self.install(icon)
            except Exception:
                self.close()

    def install(self, icon):
        from ctypes import wintypes as w
        u = self.u = c.WinDLL('user32', use_last_error=True)
        shell = c.WinDLL('shell32', use_last_error=True)
        P, U, S = c.c_void_p, c.c_size_t, c.c_ssize_t
        W, I = c.c_wchar_p, c.c_int
        def fn(lib, name, ret, *args):
            f = getattr(lib, name)
            f.restype, f.argtypes = ret, args
            return f
        class Info(c.Structure):
            _fields_ = [('size',w.DWORD),('window',P),('id',w.UINT),('flags',w.UINT),
                        ('message',w.UINT),('image',P),('tip',c.c_wchar*128),('state',w.DWORD),
                        ('mask',w.DWORD),('text',c.c_wchar*256),('timeout',w.UINT),
                        ('title',c.c_wchar*64),('infoflags',w.DWORD),('guid',c.c_byte*16),('balloon',P)]
        self.notify = fn(shell,'Shell_NotifyIconW',I,w.DWORD,c.POINTER(Info))
        self.destroy = fn(u,'DestroyWindow',I,P)
        self.drop_icon = fn(u,'DestroyIcon',I,P)
        self.swap = fn(u,'SetWindowLongPtrW' if c.sizeof(P)==8 else 'SetWindowLongW',P,P,I,P)
        self.previous = fn(u,'CallWindowProcW',S,P,P,w.UINT,U,S)
        self.foreground = fn(u,'SetForegroundWindow',I,P)
        register = fn(u,'RegisterWindowMessageW',w.UINT,W)
        taskbar = register('TaskbarCreated')
        show = register('CodePost.Reopen.v1')
        title = 'CodePost.Tray:' + os.path.normcase(str(Path(icon).resolve()))
        prior = fn(u,'FindWindowW',P,W,W)('Static',title)
        if prior and show and fn(u,'PostMessageW',I,P,w.UINT,U,S)(prior,show,0,0):
            self.secondary = True
            return
        self.hwnd = fn(u,'CreateWindowExW',P,w.DWORD,W,W,w.DWORD,I,I,I,I,P,P,P,P)(0x80,'Static',title,0x80000000,0,0,0,0,None,None,None,None)
        if not self.hwnd:
            return
        self.icon = _load_icon(u, icon, _icon_size(u, self.hwnd, small=True))
        if not self.icon:
            self.close()
            return
        self.data = Info(c.sizeof(Info),self.hwnd,1,7,0x8001,self.icon,'CodePost 飞笺 | 左键打开，右键退出')
        @c.WINFUNCTYPE(S,P,w.UINT,U,S)
        def dispatch(hwnd,msg,wp,lp):
            if msg == 0x8001:
                if lp in (0x202,0x203):
                    self.events.append('show')
                elif lp == 0x205:
                    self.foreground(hwnd)
                    self.events.append('menu')
                return 0
            if show and msg == show:
                self.events.append('show')
                return 0
            if taskbar and msg == taskbar:
                self.available = bool(self.notify(0,c.byref(self.data)))
                if not self.available:
                    self.events.append('show')
                return 0
            return self.previous(self.original,hwnd,msg,wp,lp)
        self.callback = dispatch
        self.original = self.swap(self.hwnd,-4,c.cast(dispatch,P))
        self.available = bool(self.original and self.notify(0,c.byref(self.data)))
        if not self.available:
            self.close()

    def close(self):
        if self.hwnd:
            if self.available:
                self.notify(2,c.byref(self.data))
            if self.original:
                self.swap(self.hwnd,-4,self.original)
            self.destroy(self.hwnd)
            self.hwnd = None
        if self.icon:
            self.drop_icon(self.icon)
            self.icon = None
        self.available = False