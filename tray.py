import ctypes
from ctypes import wintypes
import threading
from typing import Callable

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)

WM_NULL = 0x0000
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_TRAYICON = 0x0401
WM_UPDATE_TIP = 0x0402

NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIM_ADD = 0x00
NIM_MODIFY = 0x01
NIM_DELETE = 0x02

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
IDI_APPLICATION = 32512

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
TPM_RIGHTALIGN = 0x0008
TPM_BOTTOMALIGN = 0x0020
TPM_RETURNCMD = 0x0100

CMD_SHOW = 1001
CMD_TOGGLE = 1002
CMD_EXIT = 1003


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON),
        ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", wintypes.HICON),
    ]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128),
        ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD),
        ("szInfo", wintypes.WCHAR * 256),
        ("uTimeoutOrVersion", wintypes.UINT),
        ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD),
    ]


def _setup_win32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, ctypes.c_int, ctypes.c_int, wintypes.UINT
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, WPARAM, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, ctypes.c_void_p,
    ]
    user32.TrackPopupMenu.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    return user32, shell32, kernel32


class Win32TrayIcon:
    """Native Win32 system tray icon running its own message pump on a daemon thread."""

    def __init__(
        self,
        icon_path: str,
        tip: str,
        on_show: Callable[[], None],
        on_toggle: Callable[[], None],
        on_exit: Callable[[], None],
        is_running: Callable[[], bool],
    ) -> None:
        self._icon_path = icon_path
        self._tip = tip[:127]
        self._on_show = on_show
        self._on_toggle = on_toggle
        self._on_exit = on_exit
        self._is_running = is_running
        self._user32, self._shell32, self._kernel32 = _setup_win32()
        self._hwnd: int | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._started = False
        self._wndproc_ref = None

    def start(self, timeout: float = 3.0) -> bool:
        if self._thread is not None:
            return self._started
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(timeout)
        return self._started

    def update_tip(self, tip: str) -> None:
        self._tip = tip[:127]
        if self._hwnd:
            self._user32.PostMessageW(self._hwnd, WM_UPDATE_TIP, 0, 0)

    def stop(self) -> None:
        if self._hwnd:
            self._user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._hwnd = None

    def _load_icon(self) -> tuple[int, bool]:
        hicon = 0
        if self._icon_path:
            hicon = self._user32.LoadImageW(
                None, self._icon_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
            )
        if hicon:
            return hicon, True
        return self._user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wintypes.LPCWSTR)), False

    def _show_menu(self, hwnd: int) -> None:
        menu = self._user32.CreatePopupMenu()
        if not menu:
            return
        cmd = 0
        try:
            self._user32.AppendMenuW(menu, MF_STRING, CMD_SHOW, "Hiện cửa sổ")
            toggle_text = "Dừng theo dõi" if self._is_running() else "Bắt đầu theo dõi"
            self._user32.AppendMenuW(menu, MF_STRING, CMD_TOGGLE, toggle_text)
            self._user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            self._user32.AppendMenuW(menu, MF_STRING, CMD_EXIT, "Thoát")
            pt = wintypes.POINT()
            self._user32.GetCursorPos(ctypes.byref(pt))
            self._user32.SetForegroundWindow(hwnd)
            cmd = self._user32.TrackPopupMenu(
                menu,
                TPM_RIGHTALIGN | TPM_BOTTOMALIGN | TPM_RETURNCMD,
                pt.x,
                pt.y,
                0,
                hwnd,
                None,
            )
            self._user32.PostMessageW(hwnd, WM_NULL, 0, 0)
        finally:
            self._user32.DestroyMenu(menu)

        if cmd == CMD_SHOW:
            self._on_show()
        elif cmd == CMD_TOGGLE:
            self._on_toggle()
        elif cmd == CMD_EXIT:
            self._on_exit()

    def _run(self) -> None:
        hinst = self._kernel32.GetModuleHandleW(None)
        cls_name = f"ClipboardAISolverTray_{id(self)}"
        hicon, owns_icon = self._load_icon()
        taskbar_msg = self._user32.RegisterWindowMessageW("TaskbarCreated")
        nid_box: list[NOTIFYICONDATAW] = []

        def wndproc(hwnd, msg, wparam, lparam):
            if msg == WM_TRAYICON:
                event = lparam & 0xFFFF
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self._on_show()
                elif event == WM_RBUTTONUP:
                    self._show_menu(hwnd)
                return 0
            if msg == WM_UPDATE_TIP and nid_box:
                nid_box[0].szTip = self._tip
                self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid_box[0]))
                return 0
            if taskbar_msg and msg == taskbar_msg and nid_box:
                self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid_box[0]))
                return 0
            if msg == WM_CLOSE:
                self._user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self._user32.PostQuitMessage(0)
                return 0
            return self._user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wndproc_ref = WNDPROC(wndproc)
        wc = WNDCLASSEXW(
            cbSize=ctypes.sizeof(WNDCLASSEXW),
            lpfnWndProc=self._wndproc_ref,
            hInstance=hinst,
            lpszClassName=cls_name,
        )
        atom = self._user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            if owns_icon and hicon:
                self._user32.DestroyIcon(hicon)
            self._ready.set()
            return

        hwnd = self._user32.CreateWindowExW(
            0, cls_name, "ClipboardAISolverTray", 0, 0, 0, 0, 0, None, None, hinst, None
        )
        if not hwnd:
            self._user32.UnregisterClassW(cls_name, hinst)
            if owns_icon and hicon:
                self._user32.DestroyIcon(hicon)
            self._ready.set()
            return

        nid = NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(NOTIFYICONDATAW),
            hWnd=hwnd,
            uID=1,
            uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP,
            uCallbackMessage=WM_TRAYICON,
            hIcon=hicon,
            szTip=self._tip,
        )
        nid_box.append(nid)
        self._started = bool(self._shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        self._hwnd = hwnd
        self._ready.set()

        msg = wintypes.MSG()
        while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            self._user32.TranslateMessage(ctypes.byref(msg))
            self._user32.DispatchMessageW(ctypes.byref(msg))

        self._shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        if owns_icon and hicon:
            self._user32.DestroyIcon(hicon)
        self._user32.UnregisterClassW(cls_name, hinst)
