"""Desktop work-area sizing and a keyboard-accessible scrolling content panel."""
import ctypes
from ctypes import wintypes
import os
import tkinter as tk
from tkinter import ttk


BACKGROUND = '#f3f6fb'


def enable_dpi_awareness():
    # Set before creating Tk. Also applies when running the Python source directly.
    if os.name == 'nt':
        ctypes.windll.user32.SetProcessDPIAware()


def work_area(window):
    if os.name == 'nt':
        class MonitorInfo(ctypes.Structure):
            _fields_ = [('size', wintypes.DWORD), ('monitor', wintypes.RECT),
                        ('work', wintypes.RECT), ('flags', wintypes.DWORD)]

        user32 = ctypes.windll.user32
        user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        user32.MonitorFromPoint.restype = wintypes.HANDLE
        user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MonitorInfo)]
        cursor = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(cursor))
        monitor = user32.MonitorFromPoint(cursor, 2)
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            rect = info.work
            return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, window.winfo_screenwidth(), window.winfo_screenheight()


def window_bounds(area, scale):
    """Return client geometry and minimum size, leaving space for window chrome/taskbar."""
    left, top, right, bottom = area
    margin = round(16 * scale)
    frame_width, frame_height = round(16 * scale), round(40 * scale)
    available_width = max(1, right - left - 2 * margin - frame_width)
    available_height = max(1, bottom - top - 2 * margin - frame_height)
    width = min(round(880 * scale), available_width)
    height = min(round(640 * scale), available_height)
    x = left + max(0, (right - left - width - frame_width) // 2)
    y = top + max(0, (bottom - top - height - frame_height) // 2)
    return width, height, x, y, min(round(620 * scale), width), min(round(390 * scale), height)


def checkbox_images(master, size):
    """Draw crisp checkboxes at the current display scale, without extra dependencies."""
    images = []
    scale = size / 18
    for selected, disabled in ((False, False), (True, False), (False, True), (True, True)):
        fill = ('#abc0e4' if disabled else '#2563eb') if selected else 'white'
        border = fill if selected else '#bfccdc'
        rows = []
        for y in range(size):
            row = []
            for x in range(size + round(7 * scale)):
                a, b = x / scale, y / scale
                distance = max(abs(a - 8.5) - 5, 0) ** 2 + max(abs(b - 8.5) - 5, 0) ** 2
                color = border if distance <= 2.5 ** 2 else 'white'
                if distance <= 1.4 ** 2:
                    color = fill
                if selected:
                    for x1, y1, x2, y2 in ((4.5, 8.5, 7.5, 11.5), (7.5, 11.5, 13, 5.8)):
                        t = max(0, min(1, ((a - x1) * (x2 - x1) + (b - y1) * (y2 - y1)) / ((x2 - x1) ** 2 + (y2 - y1) ** 2)))
                        if (a - x1 - t * (x2 - x1)) ** 2 + (b - y1 - t * (y2 - y1)) ** 2 < .9 ** 2:
                            color = 'white'
                row.append(color)
            rows.append('{' + ' '.join(row) + '}')
        image = tk.PhotoImage(master=master, width=size + round(7 * scale), height=size)
        image.put(' '.join(rows))
        images.append(image)
    return images


class ScrollPane(ttk.Frame):
    def __init__(self, parent, padding=0):
        super().__init__(parent)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=BACKGROUND, highlightthickness=0, borderwidth=0)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        self.bar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._scrollbar)
        self.content = ttk.Frame(self.canvas, padding=padding)
        self.item = self.canvas.create_window(0, 0, window=self.content, anchor='nw')
        self.content.bind('<Configure>', self._content_size)
        self.canvas.bind('<Configure>', self._viewport_size)
        parent.winfo_toplevel().bind('<MouseWheel>', self._wheel, add='+')
        parent.winfo_toplevel().bind('<FocusIn>', self._focus, add='+')

    def _content_size(self, event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def _viewport_size(self, event):
        self.canvas.itemconfigure(self.item, width=event.width)

    def _scrollbar(self, first, last):
        self.bar.set(first, last)
        if float(first) <= 0 and float(last) >= 1:
            self.bar.grid_remove()
        else:
            self.bar.grid(row=0, column=1, sticky='ns')

    def contains(self, widget):
        while widget is not None:
            if widget == self.content:
                return True
            widget = getattr(widget, 'master', None)
        return False

    def _wheel(self, event):
        if not self.contains(event.widget) and event.widget != self.canvas:
            return
        if isinstance(event.widget, (tk.Text, ttk.Combobox)):
            return
        if self.canvas.yview() != (0.0, 1.0) and event.delta:
            steps = max(1, abs(event.delta) // 120)
            self.canvas.yview_scroll(-steps if event.delta > 0 else steps, 'units')
            return 'break'

    def _focus(self, event):
        if self.contains(event.widget):
            self.reveal(event.widget)

    def reveal(self, widget):
        if not widget.winfo_ismapped():
            return
        top = widget.winfo_rooty() - self.content.winfo_rooty()
        bottom = top + widget.winfo_height()
        view_top = self.canvas.canvasy(0)
        view_height = self.canvas.winfo_height()
        content_height = max(1, self.content.winfo_height())
        if top < view_top:
            self.canvas.yview_moveto(max(0, top - 12) / content_height)
        elif bottom > view_top + view_height:
            self.canvas.yview_moveto(max(0, bottom - view_height + 12) / content_height)
