"""Smoke-test the packaged window and close only windows belonging to this executable."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
import sys
import time

root = Path(__file__).resolve().parents[1]
ctypes.windll.user32.SetProcessDPIAware()
executable = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root / 'Youtube Downloader.exe'
process = subprocess.Popen([str(executable)], creationflags=subprocess.CREATE_NO_WINDOW)
time.sleep(3)
user32 = ctypes.windll.user32
callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
windows = []
offscreen = []

class MonitorInfo(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('monitor', wintypes.RECT),
                ('work', wintypes.RECT), ('flags', wintypes.DWORD)]

user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HANDLE
user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
kernel32 = ctypes.windll.kernel32
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

def belongs_to_app(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return False
    try:
        size = wintypes.DWORD(32768)
        name = ctypes.create_unicode_buffer(size.value)
        return bool(kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size))) and Path(name.value) == executable
    finally:
        kernel32.CloseHandle(handle)

def text(hwnd):
    buffer = ctypes.create_unicode_buffer(user32.GetWindowTextLengthW(hwnd) + 1)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value

@callback
def child(hwnd, param):
    print(text(hwnd).encode('ascii', 'backslashreplace').decode(), flush=True)
    return True

@callback
def window(hwnd, param):
    title = text(hwnd)
    if title in ('Youtube Downloader', 'Unhandled exception in script') and belongs_to_app(hwnd):
        windows.append(title)
        print('Window: ' + title, flush=True)
        if title == 'Unhandled exception in script':
            user32.EnumChildWindows(hwnd, child, 0)
        else:
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            info = MonitorInfo()
            info.size = ctypes.sizeof(info)
            if user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info)):
                bounds = (rect.left, rect.top, rect.right, rect.bottom)
                print(f'Window bounds: {bounds}', flush=True)
                if not (info.work.left <= rect.left and rect.right <= info.work.right
                        and info.work.top <= rect.top and rect.bottom <= info.work.bottom):
                    offscreen.append(bounds)
        user32.PostMessageW(hwnd, 0x0010, 0, 0)
    return True

user32.EnumWindows(window, 0)
try:
    process.wait(timeout=10)
except subprocess.TimeoutExpired:
    process.kill()
    raise
assert 'Youtube Downloader' in windows and 'Unhandled exception in script' not in windows, windows
assert not offscreen, offscreen
print('Executable startup and desktop fit OK')
