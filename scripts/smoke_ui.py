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
            assert app.download_button.cget('text') == 'Scarica audio'
            assert not app.activity_card.winfo_ismapped()

            def inside(widget):
                assert widget.winfo_ismapped(), str(widget)
                assert app.winfo_rootx() <= widget.winfo_rootx()
                assert widget.winfo_rootx() + widget.winfo_width() <= app.winfo_rootx() + app.winfo_width()
                assert app.winfo_rooty() <= widget.winfo_rooty()
                assert widget.winfo_rooty() + widget.winfo_height() <= app.winfo_rooty() + app.winfo_height()

            for width, height in ((app.winfo_width(), app.winfo_height()), (app.px(620), app.px(390))):
                app.geometry(f'{width}x{height}')
                app.video_title.set('Un titolo molto lungo con parole e dettagli ' * 5)
                app.video_detail.set('Canale di esempio\nFile: ' + 'Nome lungo del file ' * 12)
                app.set_busy(True)
                app.update()
                for widget in (app.download_button, app.preview_button, app.transcript_button,
                               app.cancel_button, app.auth_button, app.activity_button):
                    inside(widget)
                assert str(app.quality_box.cget('state')) == 'disabled'
                app.set_busy(False)
                app.update()
                assert not app.cancel_button.winfo_ismapped()
                assert str(app.quality_box.cget('state')) == 'readonly'
                app.log_message('Dettaglio di prova. Nessun accesso alla rete.')
                app.show_activity()
                app.update()
                assert app.log.winfo_ismapped()
                viewport = app.content_panel.canvas
                assert viewport.winfo_rooty() <= app.log.winfo_rooty()
                assert app.log.winfo_rooty() + app.log.winfo_height() <= viewport.winfo_rooty() + viewport.winfo_height()
                app.show_activity(False)
                app.update()
                app.content_panel.canvas.yview_moveto(0)
                app.url_entry.event_generate('<MouseWheel>', delta=-120)
                app.update()
                assert app.content_panel.canvas.yview()[0] > 0
                app.content_panel.reveal(app.url_entry)
                app.update()
                inside(app.url_entry)

            app.url.set('https://www.youtube.com/watch?v=3tBKAIkmDyg')
            with patch('app.Engine.download', side_effect=DownloadForbidden('Errore 403 di prova')), patch('app.messagebox.showerror') as popup:
                app.start('download')
                deadline = time.monotonic() + 5
                while app.worker is not None and time.monotonic() < deadline:
                    app.update()
                    time.sleep(.01)
                assert app.worker is None
                popup.assert_called_once_with('Download non completato', 'Errore 403 di prova')
                assert app.activity_visible
                inside(app.download_button)
            print(f'UI OK at {app.ui_scale:.2f}x: work area, resize, long titles, controls, activity, wheel, error recovery')
        finally:
            app.destroy()


if __name__ == '__main__':
    main()
