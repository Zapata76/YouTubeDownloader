"""Youtube Downloader: a portable Windows desktop application in Italian."""
from __future__ import annotations

import ctypes
import sys
import json
import os
from pathlib import Path
import queue
import threading
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from authentication import AuthConfig, AuthenticationRequired, AuthenticationError, BROWSERS
from core import AUDIO_QUALITY, DOWNLOAD_CHOICES, Cancelled, DownloadForbidden, Engine, ROOT, filename_stem, normalize_url
from ui_layout import BACKGROUND, ScrollPane, checkbox_images, enable_dpi_awareness, window_bounds, work_area

SETTINGS = ROOT / 'data' / 'settings.json'
ASSETS = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'assets'


class App(tk.Tk):
    def __init__(self, settings_path=SETTINGS):
        enable_dpi_awareness()
        if os.name == 'nt':
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('YoutubeDownloader.Desktop')
        super().__init__()
        self.withdraw()
        self.ui_scale = float(self.tk.call('tk', 'scaling')) / (96 / 72)
        self.settings_path = Path(settings_path)
        self.title('Youtube Downloader')
        self.app_icon = tk.PhotoImage(file=str(ASSETS / 'youtube-downloader.png'))
        self.iconphoto(True, self.app_icon)
        if os.name == 'nt':
            self.iconbitmap(str(ASSETS / 'youtube-downloader.ico'))
        self.configure(bg=BACKGROUND)
        self.events = queue.Queue()
        self.worker = None
        self.engine = None
        self.auth_config = AuthConfig()
        self.auth_label = tk.StringVar(value='Accesso YouTube…')
        self.closing = False
        self.last_file = None
        self.records = []
        saved = self.load_settings()
        self.url = tk.StringVar()
        self.folder = tk.StringVar(value=saved.get('folder', str(ROOT / 'Video')))
        self.quality = tk.StringVar(value=saved.get('quality') if saved.get('quality') in DOWNLOAD_CHOICES else DOWNLOAD_CHOICES[0])
        self.format_hint = tk.StringVar()
        self.include_transcript = tk.BooleanVar(value=saved.get('transcript', True))
        self.status = tk.StringVar(value='Pronto. Incolla un link per iniziare.')
        self.video_title = tk.StringVar(value='Il prossimo download parte da qui.')
        self.video_detail = tk.StringVar(value='I file saranno salvati come Canale - Titolo.')
        self.activity_visible = False
        self.build_ui()
        self.quality.trace_add('write', self.refresh_format)
        self.refresh_format()
        width, height, x, y, minimum_width, minimum_height = window_bounds(work_area(self), self.ui_scale)
        self.minsize(minimum_width, minimum_height)
        self.geometry(f'{width}x{height}+{x}+{y}')
        self.deiconify()
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.poll_timer = self.after(100, self.poll)

    def load_settings(self):
        try:
            saved = json.loads(self.settings_path.read_text(encoding='utf-8'))
            if not isinstance(saved, dict):
                return {}
            return {key: value for key, value in saved.items() if (key != 'transcript' and isinstance(value, str)) or (key == 'transcript' and isinstance(value, bool))}
        except (OSError, ValueError):
            return {}

    def save_settings(self):
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.settings_path.with_suffix('.tmp')
        temporary.write_text(json.dumps({'folder': self.folder.get(), 'quality': self.quality.get(), 'transcript': self.include_transcript.get()},
                                        ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.settings_path)

    def px(self, value):
        return max(1, round(value * self.ui_scale))

    def build_ui(self):
        px = self.px
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('.', font=('Segoe UI', 10), foreground='#20324d')
        style.configure('TFrame', background=BACKGROUND)
        style.configure('Card.TFrame', background='white', bordercolor='#e0e6f0', relief='solid', borderwidth=1)
        style.configure('White.TFrame', background='white')
        style.configure('TLabel', background='white', foreground='#20324d')
        style.configure('Muted.TLabel', foreground='#64748b', font=('Segoe UI', 9))
        style.configure('Field.TLabel', font=('Segoe UI Semibold', 10))
        style.configure('TEntry', padding=px(8), fieldbackground='white', bordercolor='#cdd7e5',
                        lightcolor='white', darkcolor='white', insertcolor='#20324d')
        style.map('TEntry', bordercolor=[('focus', '#3873eb')], fieldbackground=[('disabled', '#f3f6fb')])
        style.configure('TCombobox', padding=px(7), fieldbackground='white', background='#f6f8fc',
                        bordercolor='#cdd7e5', lightcolor='white', darkcolor='white', arrowsize=px(12))
        style.map('TCombobox', fieldbackground=[('readonly', 'white'), ('disabled', '#f3f6fb')],
                  selectbackground=[('readonly', 'white')], selectforeground=[('readonly', '#20324d')],
                  bordercolor=[('focus', '#3873eb')])
        style.configure('TButton', padding=(px(12), px(8)), background='white', foreground='#30425e',
                        bordercolor='#d8e1ee', lightcolor='white', darkcolor='white', borderwidth=1,
                        relief='flat', focuscolor='#3873eb')
        style.map('TButton', background=[('disabled', '#f5f7fb'), ('pressed', '#e1eaf8'), ('active', '#edf3ff')],
                  foreground=[('disabled', '#97a4b7')], bordercolor=[('active', '#9bb8f5')])
        style.configure('Primary.TButton', background='#2563eb', foreground='white', bordercolor='#2563eb',
                        font=('Segoe UI Semibold', 10), focuscolor='white')
        style.map('Primary.TButton', background=[('disabled', '#a6bde9'), ('pressed', '#194cb8'), ('active', '#1d56d0')],
                  foreground=[('disabled', 'white')], bordercolor=[('disabled', '#a6bde9'), ('active', '#1d56d0')])
        style.configure('Quiet.TButton', background=BACKGROUND, bordercolor=BACKGROUND,
                        padding=(px(8), px(5)), font=('Segoe UI', 9))
        style.map('Quiet.TButton', background=[('active', '#e6edf8')], bordercolor=[('active', '#e6edf8')])
        style.configure('Inline.TButton', padding=(px(8), px(4)), font=('Segoe UI', 9), borderwidth=0, foreground='#315fbb')
        style.configure('TCheckbutton', background='white', foreground='#20324d', padding=0,
                        indicatorbackground='white', indicatorforeground='white', indicatormargin=(0, 0, px(7), 0))
        style.map('TCheckbutton', background=[('active', 'white')],
                  indicatorbackground=[('selected', '#2563eb')], foreground=[('disabled', '#97a4b7')])
        self.check_images = checkbox_images(self, px(18))
        off, on, disabled_off, disabled_on = self.check_images
        style.element_create('Modern.Check.indicator', 'image', off,
                             ('disabled', 'selected', disabled_on), ('disabled', disabled_off), ('selected', on))
        style.layout('TCheckbutton', [('Checkbutton.padding', {'sticky': 'nswe', 'children': [
            ('Modern.Check.indicator', {'side': 'left', 'sticky': ''}),
            ('Checkbutton.focus', {'side': 'left', 'sticky': 'w', 'children': [('Checkbutton.label', {'sticky': 'nswe'})]})
        ]})])
        style.configure('Horizontal.TProgressbar', background='#2563eb', troughcolor='#eaf0f8',
                        bordercolor='#eaf0f8', lightcolor='#2563eb', darkcolor='#2563eb',
                        borderwidth=0, thickness=px(5))
        style.configure('Vertical.TScrollbar', background='#cbd5e4', troughcolor=BACKGROUND,
                        borderwidth=0, arrowsize=px(11), relief='flat')
        self.option_add('*TCombobox*Listbox.font', ('Segoe UI', 10))
        self.option_add('*TCombobox*Listbox.background', 'white')
        self.option_add('*TCombobox*Listbox.selectBackground', '#e6efff')
        self.option_add('*TCombobox*Listbox.selectForeground', '#153f91')

        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        header = tk.Frame(self, bg='#122440', padx=px(22), pady=px(9))
        header.grid(row=0, column=0, sticky='ew')
        # Integer subsampling keeps the existing bundled icon sharp.
        self.header_icon = self.app_icon.subsample(max(1, round(self.app_icon.width() / px(40))))
        tk.Label(header, image=self.header_icon, bg='#122440').pack(side='left', padx=(0, px(12)))
        heading = tk.Frame(header, bg='#122440')
        heading.pack(side='left', fill='x', expand=True)
        tk.Label(heading, text='Youtube Downloader', font=('Segoe UI Semibold', 18),
                 fg='white', bg='#122440').pack(anchor='w')
        tk.Label(heading, text='Video e audio offline, nella tua cartella.', font=('Segoe UI', 9),
                 fg='#b5c7e2', bg='#122440').pack(anchor='w', pady=(px(2), 0))

        self.content_panel = ScrollPane(self, padding=(px(20), px(12)))
        self.content_panel.grid(row=1, column=0, sticky='nsew')
        body = self.content_panel.content
        body.columnconfigure(0, weight=1)
        card = ttk.Frame(body, style='Card.TFrame', padding=px(16))
        card.grid(row=0, column=0, sticky='ew')
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text='Link del video', style='Field.TLabel').grid(row=0, column=0, sticky='w')
        row = ttk.Frame(card, style='White.TFrame')
        row.grid(row=1, column=0, sticky='ew', pady=(px(6), px(12)))
        row.columnconfigure(0, weight=1)
        self.url_entry = ttk.Entry(row, textvariable=self.url, width=1)
        self.url_entry.grid(row=0, column=0, sticky='ew')
        self.url_entry.bind('<Return>', lambda event: self.start('download'))
        self.paste_button = ttk.Button(row, text='Incolla link', command=self.paste)
        self.paste_button.grid(row=0, column=1, padx=(px(8), 0))
        ttk.Label(card, text='Cartella di destinazione', style='Field.TLabel').grid(row=2, column=0, sticky='w')
        row = ttk.Frame(card, style='White.TFrame')
        row.grid(row=3, column=0, sticky='ew', pady=(px(6), px(14)))
        row.columnconfigure(0, weight=1)
        self.folder_entry = ttk.Entry(row, textvariable=self.folder, width=1)
        self.folder_entry.grid(row=0, column=0, sticky='ew')
        self.browse_button = ttk.Button(row, text='Sfoglia…', command=self.browse)
        self.browse_button.grid(row=0, column=1, padx=(px(8), 0))

        self.options_row = ttk.Frame(card, style='White.TFrame')
        self.options_row.grid(row=4, column=0, sticky='ew')
        self.options_row.columnconfigure(0, weight=1, uniform='options')
        self.options_row.columnconfigure(1, weight=1, uniform='options')
        self.format_panel = ttk.Frame(self.options_row, style='White.TFrame')
        self.format_panel.grid(row=0, column=0, sticky='new', padx=(0, px(20)))
        self.format_panel.columnconfigure(0, weight=1)
        ttk.Label(self.format_panel, text='Formato', style='Field.TLabel').grid(row=0, column=0, sticky='w')
        self.quality_box = ttk.Combobox(self.format_panel, textvariable=self.quality, values=DOWNLOAD_CHOICES,
                                       state='readonly', width=1)
        self.quality_box.grid(row=1, column=0, sticky='ew', pady=(px(6), px(6)))
        self.format_hint_label = ttk.Label(self.format_panel, textvariable=self.format_hint,
                                           style='Muted.TLabel', wraplength=px(350))
        self.format_hint_label.grid(row=2, column=0, sticky='ew')
        self.transcript_panel = ttk.Frame(self.options_row, style='White.TFrame')
        self.transcript_panel.grid(row=0, column=1, sticky='new')
        self.transcript_panel.columnconfigure(0, weight=1)
        ttk.Label(self.transcript_panel, text='Trascrizione', style='Field.TLabel').grid(row=0, column=0, sticky='w')
        self.transcript_check = ttk.Checkbutton(self.transcript_panel, text='Salva anche il testo originale',
                                                variable=self.include_transcript)
        self.transcript_check.grid(row=1, column=0, sticky='w', pady=(px(12), px(12)))
        self.transcript_hint = ttk.Label(self.transcript_panel, text='File TXT nella lingua originale, anche automatico. Senza traduzioni.',
                                         style='Muted.TLabel', wraplength=px(350))
        self.transcript_hint.grid(row=2, column=0, sticky='ew')

        self.progress_card = ttk.Frame(body, style='Card.TFrame', padding=px(16))
        self.progress_card.grid(row=1, column=0, sticky='ew', pady=(px(12), 0))
        self.progress_card.columnconfigure(0, weight=1)
        title_row = ttk.Frame(self.progress_card, style='White.TFrame')
        title_row.grid(row=0, column=0, sticky='ew')
        title_row.columnconfigure(0, weight=1)
        self.title_label = ttk.Label(title_row, textvariable=self.video_title, font=('Segoe UI Semibold', 11), wraplength=px(450), width=1)
        self.title_label.grid(row=0, column=0, sticky='ew')
        self.result_actions = ttk.Frame(title_row, style='White.TFrame')
        self.result_actions.grid(row=0, column=1, sticky='ne', padx=(px(8), 0))
        self.open_folder_button = ttk.Button(self.result_actions, text='Apri cartella', style='Inline.TButton', command=self.open_folder)
        self.open_folder_button.pack(side='left')
        self.play_button = ttk.Button(self.result_actions, text='Riproduci ultimo file', style='Inline.TButton', state='disabled', command=self.play)
        self.play_button.pack(side='left', padx=(px(6), 0))
        self.detail_label = ttk.Label(self.progress_card, textvariable=self.video_detail, style='Muted.TLabel', wraplength=px(750))
        self.detail_label.grid(row=1, column=0, sticky='ew', pady=(px(4), px(12)))
        progress_holder = ttk.Frame(self.progress_card, height=px(6))
        progress_holder.grid(row=2, column=0, sticky='ew')
        progress_holder.pack_propagate(False)
        self.progress = ttk.Progressbar(progress_holder, maximum=100)
        self.progress.pack(fill='both', expand=True)
        self.status_label = ttk.Label(self.progress_card, textvariable=self.status, style='Muted.TLabel', wraplength=px(750))
        self.status_label.grid(row=3, column=0, sticky='ew', pady=(px(8), px(8)))

        self.activity_card = ttk.Frame(body, style='Card.TFrame', padding=px(14))
        self.activity_card.grid(row=2, column=0, sticky='ew', pady=(px(12), 0))
        self.activity_card.columnconfigure(0, weight=1)
        ttk.Label(self.activity_card, text='Attività', style='Field.TLabel').grid(row=0, column=0, sticky='w', pady=(0, px(8)))
        self.log = tk.Text(self.activity_card, height=6, width=1, wrap='word', bg='#f7f9fc', fg='#52637b',
                           font=('Segoe UI', 9), relief='flat', borderwidth=0, highlightthickness=0,
                           padx=px(10), pady=px(8), state='disabled')
        self.log.grid(row=1, column=0, sticky='ew')
        log_scroll = ttk.Scrollbar(self.activity_card, orient='vertical', command=self.log.yview)
        log_scroll.grid(row=1, column=1, sticky='ns')
        self.log.configure(yscrollcommand=log_scroll.set)
        self.activity_card.grid_remove()

        dock = ttk.Frame(self, padding=(px(20), px(10), px(20), px(8)))
        dock.grid(row=2, column=0, sticky='ew')
        dock.columnconfigure(0, weight=1)
        actions = ttk.Frame(dock)
        actions.grid(row=0, column=0, sticky='ew')
        actions.columnconfigure(3, weight=1)
        self.download_button = ttk.Button(actions, text='Scarica video', style='Primary.TButton', command=lambda: self.start('download'))
        self.download_button.grid(row=0, column=0)
        self.preview_button = ttk.Button(actions, text='Anteprima nome', command=lambda: self.start('preview'))
        self.preview_button.grid(row=0, column=1, padx=px(8))
        self.transcript_button = ttk.Button(actions, text='Solo trascrizione', command=lambda: self.start('transcript'))
        self.transcript_button.grid(row=0, column=2)
        self.cancel_button = ttk.Button(actions, text='Annulla', state='disabled', command=self.cancel)
        self.cancel_button.grid(row=0, column=4, padx=(px(8), 0))
        self.cancel_button.grid_remove()
        tools_row = ttk.Frame(dock)
        tools_row.grid(row=1, column=0, sticky='ew', pady=(px(8), 0))
        tools_row.columnconfigure(2, weight=1)
        self.auth_button = ttk.Button(tools_row, textvariable=self.auth_label, style='Quiet.TButton', command=self.configure_auth)
        self.auth_button.grid(row=0, column=0)
        self.update_button = ttk.Button(tools_row, text='Aggiorna motore', style='Quiet.TButton', command=lambda: self.start('update'))
        self.update_button.grid(row=0, column=1, padx=(px(8), 0))
        self.activity_button = ttk.Button(tools_row, text='Mostra attività', style='Quiet.TButton', command=self.toggle_activity)
        self.activity_button.grid(row=0, column=3)
        self.content_panel.canvas.bind('<Configure>', self.layout_details, add='+')
        self.bind('<Control-Return>', lambda event: self.start('download'))
        self.url_entry.focus_set()

    def layout_details(self, event=None):
        width = self.content_panel.canvas.winfo_width()
        px = self.px
        content_width = max(px(200), width - px(76))
        stacked = width < px(700)
        if stacked:
            self.format_panel.grid_configure(row=0, column=0, columnspan=2, padx=0)
            self.transcript_panel.grid_configure(row=1, column=0, columnspan=2, pady=(px(14), 0))
            option_width = content_width
        else:
            self.format_panel.grid_configure(row=0, column=0, columnspan=1, padx=(0, px(20)))
            self.transcript_panel.grid_configure(row=0, column=1, columnspan=1, pady=0)
            option_width = content_width // 2 - px(20)
        self.format_hint_label.configure(wraplength=option_width)
        self.transcript_hint.configure(wraplength=option_width)
        self.title_label.configure(wraplength=max(px(120), content_width - self.result_actions.winfo_reqwidth() - px(8)))
        for label in (self.detail_label, self.status_label):
            label.configure(wraplength=content_width)

    def toggle_activity(self):
        self.show_activity(not self.activity_visible)

    def show_activity(self, visible=True):
        self.activity_visible = visible
        self.activity_button.configure(text='Nascondi attività' if visible else 'Mostra attività')
        if visible:
            self.activity_card.grid()
            self.update_idletasks()
            self.content_panel.reveal(self.activity_card)
        else:
            self.activity_card.grid_remove()


    def refresh_format(self, *args):
        quality = self.quality.get()
        audio_format = AUDIO_QUALITY.get(quality)
        self.download_button.configure(text='Scarica audio' if audio_format else 'Scarica video')
        if audio_format == 'best':
            hint = 'Migliore traccia audio, senza ricompressione. Formato originale, ad esempio Opus o M4A.'
        elif audio_format == 'mp3':
            hint = 'MP3 a 320 kbps, compatibile con più lettori. La conversione non migliora la sorgente.'
        elif quality == DOWNLOAD_CHOICES[1]:
            hint = 'H.264 + AAC per la compatibilità. La risoluzione può essere inferiore alla modalità MKV.'
        else:
            hint = 'Migliori tracce video e audio, senza ricompressione. Anche 4K/8K, se disponibili.'
        self.format_hint.set(hint)

    def log_message(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def paste(self):
        try:
            self.url.set(self.clipboard_get().strip())
        except tk.TclError:
            self.status.set('Gli appunti non contengono testo.')

    def browse(self):
        selected = filedialog.askdirectory(initialdir=self.folder.get() if Path(self.folder.get()).is_dir() else ROOT)
        if selected:
            self.folder.set(selected)
            try:
                self.save_settings()
            except OSError as error:
                self.log_message(f'Impossibile ricordare la cartella: {error}')

    def configure_auth(self):
        if self.worker is not None:
            return
        dialog = tk.Toplevel(self)
        dialog.withdraw()
        dialog.title('Accesso YouTube')
        dialog.transient(self)
        dialog.rowconfigure(0, weight=1)
        dialog.columnconfigure(0, weight=1)
        scroll = ScrollPane(dialog, padding=self.px(18))
        scroll.grid(row=0, column=0, sticky='nsew')
        panel = scroll.content
        ttk.Label(panel, text='Usa una sessione che può già riprodurre il video su YouTube.',
                  background=BACKGROUND, wraplength=self.px(510)).pack(anchor='w')
        ttk.Label(panel, text='Accedi e completa l’eventuale verifica dell’età direttamente su YouTube.\n'
                  'Se scegli un browser, autorizzi l’app a leggerne i cookie per questa sessione.\n'
                  'La scelta non viene ricordata alla chiusura dell’app.', background=BACKGROUND,
                  wraplength=self.px(510)).pack(anchor='w', pady=(8, 12))
        choices = ['Senza accesso', *BROWSERS, 'File cookies.txt']
        selected = next((label for label, code in BROWSERS.items() if code == self.auth_config.browser),
                        'File cookies.txt' if self.auth_config.cookies_file else 'Senza accesso')
        mode = tk.StringVar(value=selected)
        path = tk.StringVar(value=str(self.auth_config.cookies_file or ''))
        combo = ttk.Combobox(panel, textvariable=mode, values=choices, state='readonly', width=45)
        combo.pack(fill='x')
        file_row = ttk.Frame(panel)
        file_row.pack(fill='x', pady=10)
        entry = ttk.Entry(file_row, textvariable=path, state='readonly')
        entry.pack(side='left', fill='x', expand=True)
        def browse_file():
            chosen = filedialog.askopenfilename(parent=dialog, title='Seleziona i cookie della tua sessione YouTube',
                                               filetypes=[('Cookie Netscape', '*.txt'), ('Tutti i file', '*.*')])
            if chosen:
                path.set(chosen)
                mode.set('File cookies.txt')
                refresh()
        browse = ttk.Button(file_row, text='Scegli file…', command=browse_file)
        browse.pack(side='left', padx=(8, 0))
        def refresh(event=None):
            browse.configure(state='normal' if mode.get() == 'File cookies.txt' else 'disabled')
        combo.bind('<<ComboboxSelected>>', refresh)
        refresh()
        ttk.Label(panel, text='Il browser deve contenere la sessione del profilo corretto. Se la lettura dei cookie '
                  'è bloccata, puoi usare un file cookies.txt in formato Netscape. Il file contiene dati di accesso: '
                  'non condividerlo. L’originale viene lasciato invariato.', background=BACKGROUND, wraplength=self.px(510)).pack(anchor='w')
        links = ttk.Frame(panel)
        links.pack(fill='x', pady=(12, 0))
        def open_video():
            try:
                address = normalize_url(self.url.get())
            except ValueError:
                address = 'https://www.youtube.com/'
            webbrowser.open(address)
        ttk.Button(links, text='Apri video su YouTube', command=open_video).pack(side='left')
        ttk.Button(links, text='Guida ai cookie', command=lambda: webbrowser.open(
            'https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies')).pack(side='left', padx=8)
        def apply():
            if mode.get() in BROWSERS:
                self.auth_config = AuthConfig(browser=BROWSERS[mode.get()])
                label = mode.get()
            elif mode.get() == 'File cookies.txt':
                candidate = Path(path.get())
                if not path.get() or not candidate.is_file():
                    messagebox.showerror('Seleziona un file', 'Scegli un file cookies.txt esistente.', parent=dialog)
                    return
                self.auth_config = AuthConfig(cookies_file=candidate.resolve())
                label = 'file cookie'
            else:
                self.auth_config = AuthConfig()
                label = None
            self.auth_label.set('Accesso: ' + label if label else 'Accesso YouTube…')
            self.status.set('Accesso selezionato per questa sessione. Puoi riprovare il download.' if label
                            else 'Accesso disattivato. I prossimi download saranno senza account.')
            dialog.destroy()
        buttons = ttk.Frame(dialog, padding=(self.px(18), self.px(10)))
        buttons.grid(row=1, column=0, sticky='ew')
        ttk.Button(buttons, text='Annulla', command=dialog.destroy).pack(side='right')
        ttk.Button(buttons, text='Applica', command=apply).pack(side='right', padx=8)
        width, height, x, y, _, _ = window_bounds(work_area(dialog), self.ui_scale)
        dialog_width, dialog_height = min(self.px(580), width), min(self.px(500), height)
        dialog.minsize(min(self.px(480), dialog_width), min(self.px(300), dialog_height))
        dialog.geometry(f'{dialog_width}x{dialog_height}+{x + (width - dialog_width) // 2}+{y + (height - dialog_height) // 2}')
        def wrap_access(event):
            for widget in panel.winfo_children():
                if isinstance(widget, ttk.Label):
                    widget.configure(wraplength=max(self.px(200), event.width - self.px(40)))
        scroll.canvas.bind('<Configure>', wrap_access, add='+')
        dialog.deiconify()
        dialog.grab_set()

    def set_busy(self, busy):
        for widget in (self.download_button, self.preview_button, self.paste_button, self.browse_button,
                       self.url_entry, self.folder_entry, self.update_button, self.transcript_button, self.transcript_check, self.auth_button):
            widget.configure(state='disabled' if busy else 'normal')
        self.quality_box.configure(state='disabled' if busy else 'readonly')
        self.cancel_button.configure(state='normal' if busy else 'disabled')
        if busy:
            self.cancel_button.grid()
        else:
            self.cancel_button.grid_remove()

    def start(self, action):
        if self.worker is not None:
            return
        try:
            url = normalize_url(self.url.get()) if action != 'update' else ''
            if not self.folder.get().strip():
                raise ValueError('Scegli la cartella in cui salvare i file.')
            folder = Path(self.folder.get()).expanduser().resolve()
            quality = self.quality.get()
            include_transcript = self.include_transcript.get()
            if action != 'update':
                self.url.set(url)
            self.folder.set(str(folder))
            self.save_settings()
        except (ValueError, OSError) as error:
            messagebox.showerror('Controlla i dati', str(error))
            return
        self.engine = Engine(lambda kind, data: self.events.put((kind, data)), auth=self.auth_config)
        if url:
            self.log_message('Video: ' + url)
        engine = self.engine
        self.set_busy(True)
        self.progress.configure(mode='indeterminate', value=0)
        self.progress.start(12)
        self.status.set('Operazione in corso…')

        def work():
            try:
                if action == 'preview':
                    info = engine.inspect(url)
                    self.events.put(('video', {'title': info.get('title', 'Video'),
                                              'channel': info.get('channel') or info.get('uploader', 'Canale'),
                                              'filename': filename_stem(info, folder)}))
                    label = 'Scarica audio' if quality in AUDIO_QUALITY else 'Scarica video'
                    self.events.put(('status', f'Anteprima pronta. Premi {label} per salvare.'))
                elif action == 'transcript':
                    engine.transcript(url, folder)
                elif action == 'update':
                    engine.check_tools()
                    lines = engine.run([str(engine.tools / 'yt-dlp.exe'), '--ignore-config', '-U'], use_auth=False)
                    self.events.put(('log', '\n'.join(lines[-5:])))
                    self.events.put(('status', 'Aggiornamento del motore completato.'))
                else:
                    engine.download(url, folder, quality, include_transcript=include_transcript)
            except Cancelled:
                self.events.put(('status', 'Operazione annullata.'))
            except (AuthenticationRequired, AuthenticationError) as error:
                self.events.put(('auth_error', str(error)))
            except DownloadForbidden as error:
                self.events.put(('download_forbidden', str(error)))
            except Exception as error:
                self.events.put(('error', str(error)))
            finally:
                self.events.put(('idle', None))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == 'status':
                    self.status.set(data)
                elif kind == 'video':
                    self.video_title.set(data['title'])
                    self.video_detail.set(data['channel'] + '\nFile: ' + data['filename'])
                elif kind == 'progress':
                    self.progress.stop()
                    self.progress.configure(mode='determinate')
                    total = data.get('total_bytes') or data.get('total_bytes_estimate') or 0
                    downloaded = data.get('downloaded_bytes') or 0
                    if total:
                        self.progress['value'] = min(100, downloaded / total * 100)
                    speed = data.get('speed') or 0
                    eta = data.get('eta')
                    text = f'Download traccia: {downloaded / 1048576:.1f} MB'
                    if total:
                        text += f' / {total / 1048576:.1f} MB'
                    if speed:
                        text += f'  ·  {speed / 1048576:.1f} MB/s'
                    if eta is not None:
                        text += f'  ·  {int(eta)} s rimanenti'
                    self.status.set(text)
                elif kind in ('warning', 'log'):
                    self.log_message(data)
                elif kind == 'done':
                    self.last_file = Path(data)
                    self.progress.stop()
                    self.progress.configure(mode='determinate', value=100)
                    self.status.set('Completato. Il file è pronto per la riproduzione offline.')
                    self.play_button.configure(state='normal')
                    self.log_message('Salvato: ' + data)
                elif kind == 'transcript_done':
                    self.progress.stop()
                    self.progress.configure(mode='determinate', value=100)
                    self.status.set(f'Trascrizione salvata: {data["language"]}, {data["source"]}.')
                    self.log_message('Trascrizione: ' + data['path'] + f' ({data["language"]}, {data["source"]})')
                elif kind == 'transcript_warning':
                    self.status.set('File salvato. Trascrizione non scaricata; vedi Attività.')
                    self.log_message(data)
                    self.show_activity()
                elif kind == 'catalog_error':
                    self.status.set('File salvato. Attenzione: tabella non aggiornata.')
                    self.log_message(data)
                    self.show_activity()
                    if not self.closing:
                        messagebox.showwarning('Tabella non aggiornata', data)
                elif kind == 'auth_error':
                    self.progress.stop()
                    self.status.set('Accesso YouTube richiesto: verifica la sessione selezionata.')
                    self.log_message(data)
                    self.show_activity()
                    if not self.closing:
                        messagebox.showwarning('Accesso YouTube', data)
                elif kind in ('error', 'download_forbidden'):
                    self.progress.stop()
                    self.status.set('Operazione non completata. Consulta il dettaglio qui sotto.')
                    self.log_message(data)
                    self.show_activity()
                    if not self.closing:
                        hint = '' if kind == 'download_forbidden' else '\n\nSe YouTube ha cambiato il sito, prova Aggiorna motore.'
                        messagebox.showerror('Download non completato', data + hint)
                elif kind == 'idle':
                    self.progress.stop()
                    self.worker = None
                    self.engine = None
                    self.set_busy(False)
                    if self.closing:
                        self.destroy()
                        return
        except queue.Empty:
            pass
        self.poll_timer = self.after(100, self.poll)

    def destroy(self):
        if getattr(self, 'poll_timer', None):
            self.after_cancel(self.poll_timer)
            self.poll_timer = None
        super().destroy()

    def cancel(self):
        if self.engine:
            self.status.set('Annullamento in corso…')
            self.cancel_button.configure(state='disabled')
            # Process-tree termination must not block Tk's event loop.
            threading.Thread(target=self.engine.cancel, daemon=True).start()

    def open_folder(self):
        try:
            path = Path(self.folder.get()).resolve()
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(path)
        except OSError as error:
            messagebox.showerror('Cartella non disponibile', str(error))

    def play(self):
        if self.last_file:
            try:
                os.startfile(self.last_file)
            except OSError as error:
                messagebox.showerror('Riproduzione non disponibile', str(error))

    def close(self):
        if self.worker:
            self.closing = True
            self.cancel()
        else:
            self.destroy()


if __name__ == '__main__':
    App().mainloop()
