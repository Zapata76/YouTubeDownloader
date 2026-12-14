"""Exercise work-area limits, compact layouts, scrolling and GUI state without downloads."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import App
from channels import Video
from channel_dialog import ChannelDialog
from download_queue import DownloadQueue
from core import AUDIO_QUALITY, DownloadForbidden
from ui_layout import window_bounds, work_area


def main():
    for area in ((0, 0, 1920, 1030), (0, 0, 1366, 728), (0, 0, 1280, 680), (-1920, 0, 0, 1040)):
        for scale in (1, 1.25, 1.5, 2):
            width, height, x, y, minimum_width, minimum_height = window_bounds(area, scale)
            assert area[0] <= x and x + width + round(16 * scale) <= area[2]
            assert area[1] <= y and y + height + round(40 * scale) <= area[3]
            assert minimum_width <= width and minimum_height <= height

    scratch = ROOT / '.test-output'
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch) as temporary:
        settings = Path(temporary) / 'settings.json'
        settings.write_text(json.dumps({'folder': temporary, 'quality': next(iter(AUDIO_QUALITY)), 'transcript': True}), encoding='utf-8')
        original_init = tk.Tk.__init__

        def scaled_init(window, *args, **kwargs):
            original_init(window, *args, **kwargs)
            if len(sys.argv) > 1:
                window.tk.call('tk', 'scaling', float(sys.argv[1]) * 96 / 72)

        with patch.object(tk.Tk, '__init__', scaled_init):
            app = App(settings)
        try:
            app.attributes('-alpha', 0)
            app.update()
            area = work_area(app)
            rect = wintypes.RECT()
            ctypes.windll.user32.GetWindowRect(wintypes.HWND(int(app.frame(), 16)), ctypes.byref(rect))
            assert area[0] <= rect.left and rect.right <= area[2], (area, rect.left, rect.right)
            assert area[1] <= rect.top and rect.bottom <= area[3], (area, rect.top, rect.bottom)
            assert app.quality.get() in AUDIO_QUALITY
            assert not app.activity_card.winfo_ismapped()

            def inside(widget):
                assert widget.winfo_ismapped(), str(widget)
                assert app.winfo_rootx() <= widget.winfo_rootx()
                assert widget.winfo_rootx() + widget.winfo_width() <= app.winfo_rootx() + app.winfo_width()
                assert app.winfo_rooty() <= widget.winfo_rooty()
                assert widget.winfo_rooty() + widget.winfo_height() <= app.winfo_rooty() + app.winfo_height()

            links = ['https://youtu.be/' + v for v in ['video-00001', 'video-00002', 'video-00003']]
            app.url_entry.insert('1.0', '\n'.join(links[:2]))
            app.enqueue()
            first, second = app.queue.jobs
            first.title = 'Titolo molto lungo ' * 25
            app.refresh()
            for width, height in ((app.winfo_width(), app.winfo_height()), (app.px(620), app.px(390))):
                app.geometry(f'{width}x{height}')
                app.set_busy(True)
                app.update()
                for widget in (app.download_button, app.preview_button, app.transcript_button,
                               app.cancel_button, app.auth_button, app.update_button,
                               app.activity_button, app.tree, app.pause_button):
                    inside(widget)
                bounds = app.tree.bbox(str(id(first)))
                assert bounds and bounds[1]+bounds[3] <= app.tree.winfo_height(), (bounds, app.tree.winfo_height())
                app.set_busy(False)
                app.update()
                assert not app.cancel_button.winfo_ismapped()
                assert str(app.quality_box.cget('state')) == 'readonly'
                app.show_activity()
                app.update()
                assert app.log.winfo_ismapped()
                app.show_activity(False)

            def wait():
                deadline = time.monotonic() + 5
                while app.worker is not None and time.monotonic() < deadline:
                    app.update()
                    time.sleep(.01)
                assert app.worker is None

            with patch('app.Engine.download', side_effect=[DownloadForbidden('Errore 403 di prova'), None, None]) as run, patch('app.messagebox.showerror') as popup:
                app.toggle_queue()
                app.url_entry.insert('1.0', links[2])
                app.enqueue()
                third = app.queue.jobs[2]
                wait()
                assert [c.args[0] for c in run.call_args_list] == [first.url,second.url,third.url]
                assert [j.state for j in app.queue.jobs] == ['error','ok','ok']
                assert 'Errore 403 di prova' in app.detail.get('1.0','end')
                popup.assert_not_called()
            app.close()
            with patch('app.Engine.download') as run:
                app = App(settings)
                app.attributes('-alpha', 0)
                wait()
                assert run.call_count == 1 and run.call_args.args[0] == first.url
                assert len(app.queue.jobs) == 1 and app.queue.jobs[0].state == 'ok'
                app.remove(True)
                assert not app.queue.jobs
                app.url_entry.insert('1.0', '\n'.join(links))
                app.enqueue()
                app.toggle_queue()
                app.toggle_queue()
                wait()
                assert [j.state for j in app.queue.jobs] == ['ok','waiting','waiting']
                app.toggle_queue()
                wait()
                assert run.call_count == 4
            app.remove(True)
            app.url_entry.insert('1.0', 'https://www.youtube.com/@nome_canale')
            app.update()
            assert 'canale' in app.download_button.cget('text')
            videos = [Video(j.url, 'Esempio ' + str(i), 'Canale di esempio', 'Video' if i else 'Shorts',
                            None, 600 + i * 60) for i, j in enumerate((first, second, third))]

            def loaded(win):
                deadline = time.monotonic() + 4
                while (win.loading or win.timer) and time.monotonic() < deadline:
                    app.update()
                    time.sleep(.02)
                app.update()
                assert not win.loading and not win.timer

            with patch('channel_dialog.read_channel', return_value=(videos, '')), patch('app.Engine.download') as run:
                app.download_button.invoke()
                win = next(w for w in app.winfo_children() if isinstance(w, ChannelDialog))
                loaded(win)
                assert len(win.checked) == 3 and not app.queue.jobs
                win.geometry(f'{app.px(724)}x{app.px(430)}')
                win.kind.set('Video')
                win.order.set('Più lunghi')
                loaded(win)
                assert win.rows == [videos[2],videos[1]]
                assert win.confirm.winfo_rootx() + win.confirm.winfo_width() <= win.winfo_rootx() + win.winfo_width()
                assert win.tree.bbox('0')
                x, y, w, h = win.tree.bbox('0')
                win.tree.event_generate('<Button-1>', x=x+6, y=y+6)
                app.update()
                assert win.checked == {1}, win.checked
                win.select(True)
                win.confirm.invoke()
                app.update()
                assert [j.url for j in app.queue.jobs] == [third.url,second.url]
                assert app.queue.jobs[0].title == 'Esempio 2'
                assert [j.url for j in DownloadQueue(app.queue.path).jobs] == [third.url,second.url]
                assert not app.worker
                run.assert_not_called()
                app.url_entry.insert('1.0', 'https://www.youtube.com/@nome_canale')
                app.enqueue()
                win = next(w for w in app.winfo_children() if isinstance(w, ChannelDialog))
                loaded(win)
                assert win.rows == [videos[0]]
                win.close()
                assert len(app.queue.jobs) == 2
            print(f'UI OK at {app.ui_scale:.2f}x: controls, FIFO, error recovery, restart, pause, channel selection')
        finally:
            app.destroy()


if __name__ == '__main__':
    main()
