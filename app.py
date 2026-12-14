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

from channel_dialog import ChannelDialog
from channels import channel_url
from download_queue import DownloadQueue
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
        self.warnings = {}
        saved = self.load_settings()
        self.current = None
        self.running = self.cancelling = False
        self.queue_error = None
        try:
            self.queue = DownloadQueue(self.settings_path.with_name('coda.json'))
        except (ValueError, TypeError, OSError) as exc:
            self.queue_error = str(exc)
        self.folder = tk.StringVar(value=saved.get('folder', str(ROOT / 'Video')))
        self.quality = tk.StringVar(value=saved.get('quality') if saved.get('quality') in DOWNLOAD_CHOICES else DOWNLOAD_CHOICES[0])
        self.format_hint = tk.StringVar()
        self.include_transcript = tk.BooleanVar(value=saved.get('transcript', True))
        self.status = tk.StringVar(value='Pronto. Ctrl+Invio aggiunge i link e avvia la coda.')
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
        if self.queue_error is not None:
            self.withdraw()
            self.after_idle(self.invalid_queue)
        else:
            self.refresh()
            if self.queue.jobs:
                self.running = True
                self.advance()

    def invalid_queue(self):
        messagebox.showerror('Coda non leggibile', 'Per conservare i dati, l’app si chiuderà senza modificare data/coda.json.\n' + self.queue_error)
        self.destroy()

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

        style.configure('TButton', padding=(px(8), px(5)), font=('Segoe UI', 9))
        style.configure('TEntry', padding=px(5))
        style.configure('TCombobox', padding=px(5), font=('Segoe UI', 9))
        style.configure('Treeview', background='white', fieldbackground='white', borderwidth=0,
                        rowheight=px(39), font=('Segoe UI', 10))
        style.map('Treeview', background=[('selected', '#e7f0ff')], foreground=[('selected', '#153f91')])
        style.configure('Treeview.Heading', background='#f3f6fb', foreground='#526681',
                        font=('Segoe UI Semibold', 9), padding=px(4), relief='flat')
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        header = tk.Frame(self, bg='#132747', padx=px(16), pady=px(6))
        self.header = header
        header.grid(row=0, sticky='ew')
        self.header_icon = self.app_icon.subsample(max(1, round(self.app_icon.width() / px(36))))
        tk.Label(header, image=self.header_icon, bg='#132747').pack(side='left')
        tk.Label(header, text='Youtube Downloader', font=('Segoe UI Semibold', 15),
                 fg='white', bg='#132747').pack(side='left', padx=px(8))
        style.configure('Header.TButton', background='#132747', foreground='#deebff',
                        borderwidth=0, font=('Segoe UI', 9))
        style.map('Header.TButton', background=[('active', '#28446a')], foreground=[('disabled', '#8196b5')])
        self.play_button = ttk.Button(header, text='Riproduci ultimo file', style='Header.TButton',
                                      state='disabled', command=self.play)
        self.play_button.pack(side='right')
        ttk.Button(header, text='Apri cartella', style='Header.TButton', command=self.open_folder).pack(side='right')

        card = ttk.Frame(self, style='Card.TFrame', padding=px(9))
        card.grid(row=1, sticky='ew', padx=px(14), pady=px(9))
        card.columnconfigure(0, weight=1)
        row = ttk.Frame(card, style='White.TFrame')
        row.grid(row=0, sticky='ew')
        row.columnconfigure(0, weight=1)
        self.url_entry = tk.Text(row, height=2, width=1, wrap='none', font=('Segoe UI', 10),
                                 padx=px(7), pady=px(3), relief='flat', highlightthickness=1,
                                 highlightbackground='#cbd6e6', highlightcolor='#2563eb', undo=True)
        self.url_entry.grid(row=0, column=0, sticky='ew')
        scroll = ttk.Scrollbar(row, command=self.url_entry.yview)
        scroll.grid(row=0, column=1, sticky='ns')
        self.url_entry.configure(yscrollcommand=scroll.set)
        ttk.Button(row, text='Incolla link', style='Inline.TButton', command=self.paste).grid(row=0, column=2, padx=px(5))
        self.download_button = ttk.Button(row, text='+ Aggiungi alla coda', style='Primary.TButton', command=self.enqueue)
        self.download_button.grid(row=0, column=3)
        self.url_entry.bind('<<Modified>>', self.input_changed)
        row = ttk.Frame(card, style='White.TFrame')
        row.grid(row=1, sticky='ew', pady=(px(6), 0))
        row.columnconfigure(2, weight=1)
        self.quality_box = ttk.Combobox(row, textvariable=self.quality, values=DOWNLOAD_CHOICES,
                                       state='readonly', width=28, font=('Segoe UI', 9))
        self.quality_box.grid(row=0, column=0)
        ttk.Checkbutton(row, text='Trascrizione TXT', variable=self.include_transcript).grid(row=0, column=1, padx=px(9))
        ttk.Entry(row, textvariable=self.folder, width=1, font=('Segoe UI', 9)).grid(row=0, column=2, sticky='ew')
        ttk.Button(row, text='Sfoglia…', style='Inline.TButton', command=self.browse).grid(row=0, column=3)
        row = ttk.Frame(card, style='White.TFrame')
        row.grid(row=2, sticky='ew')
        self.preview_button = ttk.Button(row, text='Anteprima nome', style='Inline.TButton', command=lambda: self.start('preview'))
        self.preview_button.pack(side='right')
        self.transcript_button = ttk.Button(row, text='Solo trascrizione', style='Inline.TButton', command=lambda: self.start('transcript'))
        self.transcript_button.pack(side='right')
        ttk.Label(row, textvariable=self.format_hint, style='Muted.TLabel', width=1).pack(side='left', fill='x', expand=True)

        panel = ttk.Frame(self, style='Card.TFrame', padding=px(5))
        panel.grid(row=2, sticky='nsew', padx=px(14))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        bar = ttk.Frame(panel, style='White.TFrame')
        bar.grid(row=0, columnspan=3, sticky='ew', pady=(0, px(4)))
        ttk.Label(bar, text='Coda di download', font=('Segoe UI Semibold', 12)).pack(side='left', padx=px(6))
        self.remove_button = ttk.Button(bar, text='Rimuovi', command=self.remove)
        self.remove_button.pack(side='right')
        self.clean_button = ttk.Button(bar, text='Pulisci completati', style='Inline.TButton', command=lambda: self.remove(True))
        self.clean_button.pack(side='right')
        self.retry_button = ttk.Button(bar, text='Riprova errori', style='Inline.TButton', command=self.retry)
        self.retry_button.pack(side='right')
        self.tree = ttk.Treeview(panel, columns=('n','title','channel','format','state'), show='headings', height=1)
        for key, title, size in [('n','#',38), ('title','Video',180), ('channel','Canale',115),
                                 ('format','Formato',94), ('state','Stato',108)]:
            self.tree.heading(key, text=title, anchor='w')
            self.tree.column(key, width=px(size), stretch=key == 'title', minwidth=px(30))
        for state, color in [('ok','#067446'), ('error','#b31f34'), ('active','#1858cd'), ('waiting','#52647c')]:
            self.tree.tag_configure(state, foreground=color)
        self.tree.grid(row=1, column=0, columnspan=3, sticky='nsew', padx=(0, px(14)))
        scroll = ttk.Scrollbar(panel, command=self.tree.yview)
        scroll.grid(row=1, column=2, sticky='nse')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind('<<TreeviewSelect>>', self.details)
        self.detail = tk.Text(panel, height=2, width=1, wrap='word', font=('Segoe UI', 9), relief='flat',
                              bg='#f6f9ff', fg='#344964', padx=px(6), pady=px(3), state='disabled')
        self.detail.grid(row=2, column=0, sticky='ew')
        self.retry_one = ttk.Button(panel, text='Riprova', style='Inline.TButton',
                                    command=lambda: self.retry(self.selected()))
        self.retry_one.grid(row=2, column=2)
        self.retry_one.grid_remove()
        scroll = ttk.Scrollbar(panel, command=self.detail.yview)
        scroll.grid(row=2, column=1, sticky='ns')
        self.detail.configure(yscrollcommand=scroll.set)

        dock = ttk.Frame(self, padding=(px(14), px(5)))
        dock.grid(row=3, sticky='ew')
        dock.columnconfigure(0, weight=1)
        self.status_label = ttk.Label(dock, textvariable=self.status, width=1, style='Muted.TLabel', background=BACKGROUND)
        self.status_label.grid(row=0, sticky='ew')
        self.progress = ttk.Progressbar(dock, maximum=100)
        self.progress.grid(row=1, sticky='ew', pady=px(3))
        actions = ttk.Frame(dock)
        actions.grid(row=2, sticky='ew')
        self.pause_button = ttk.Button(actions, text='Avvia coda', style='Primary.TButton', command=self.toggle_queue)
        self.pause_button.pack(side='right')
        self.cancel_button = ttk.Button(actions, text='Annulla', command=self.cancel)
        self.more = ttk.Menubutton(actions, text='File')
        menu = tk.Menu(self.more, tearoff=False)
        menu.add_command(label='Apri cartella', command=self.open_folder)
        menu.add_command(label='Riproduci ultimo file', command=self.play)
        self.more.configure(menu=menu)
        self.summary = ttk.Label(actions, width=1, background=BACKGROUND, font=('Segoe UI Semibold', 9))
        self.summary.pack(side='left', fill='x', expand=True)
        tools = ttk.Frame(dock)
        tools.grid(row=3, sticky='ew')
        self.auth_button = ttk.Button(tools, textvariable=self.auth_label, style='Quiet.TButton', command=self.configure_auth)
        self.auth_button.pack(side='left')
        self.update_button = ttk.Button(tools, text='Aggiorna motore', style='Quiet.TButton', command=lambda: self.start('update'))
        self.update_button.pack(side='left')
        self.activity_button = ttk.Button(tools, text='Mostra attività', style='Quiet.TButton', command=self.toggle_activity)
        self.activity_button.pack(side='right')
        self.activity_card = tk.Toplevel(self)
        self.activity_card.withdraw()
        self.activity_card.title('Attività · Youtube Downloader')
        self.activity_card.transient(self)
        self.activity_card.protocol('WM_DELETE_WINDOW', self.toggle_activity)
        self.log = tk.Text(self.activity_card, height=14, width=72, wrap='word', bg='#f7f9fc', fg='#344964',
                           font=('Segoe UI', 10), relief='flat', padx=px(10), pady=px(8), state='disabled')
        scroll = ttk.Scrollbar(self.activity_card, command=self.log.yview)
        scroll.pack(side='right', fill='y')
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(fill='both', expand=True)
        self.bind('<Configure>', self.resize_queue, add='+')
        self.bind('<Control-Return>', self.quick_start)
        self.url_entry.bind('<Control-Return>', self.quick_start)
        self.url_entry.focus_set()

    def resize_queue(self, event):
        if event.widget is not self:
            return
        compact = event.height < self.px(480)
        if compact != getattr(self, 'compact', None):
            self.compact = compact
            if compact:
                self.header.grid_remove()
                self.more.pack(side='left', before=self.summary)
            else:
                self.header.grid()
                self.more.pack_forget()
            self.url_entry.configure(height=1 if compact else 2)
            self.detail.configure(height=1 if compact else 2)
            ttk.Style(self).configure('Treeview', rowheight=self.px(25 if compact else 39))
        channel_width = self.px(112 if event.width < self.px(750) else 175)
        if self.tree.column('channel', 'width') != channel_width:
            self.tree.column('channel', width=channel_width)

    def toggle_activity(self):
        self.show_activity(not self.activity_visible)

    def show_activity(self, visible=True):
        self.activity_visible = visible
        self.activity_button.configure(text='Nascondi attività' if visible else 'Mostra attività')
        if visible:
            self.activity_card.deiconify()
            self.activity_card.lift()
        else:
            self.activity_card.withdraw()


    def refresh_format(self, *args):
        quality = self.quality.get()
        audio_format = AUDIO_QUALITY.get(quality)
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
            value = self.clipboard_get().strip()
            self.url_entry.insert('end', ('\n' if self.url_entry.get('1.0', 'end').strip() else '') + value)
            self.url_entry.see('end')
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
                address = normalize_url(self.url_entry.get('1.0','end').strip() or (self.selected()[0].url if self.selected() else ''))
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

    def selected(self):
        ids = set(self.tree.selection())
        return [j for j in self.queue.jobs if str(id(j)) in ids]

    def show_detail(self, text):
        if self.detail.get('1.0', 'end-1c') == text:
            return
        self.detail.configure(state='normal')
        self.detail.delete('1.0', 'end')
        self.detail.insert('1.0', text)
        self.detail.configure(state='disabled')

    def details(self, event=None):
        selection = self.selected()
        if len(selection) == 1 and selection[0].state == 'error' and (not self.worker or self.current):
            self.retry_one.grid()
        else:
            self.retry_one.grid_remove()
        self.remove_button.configure(state='normal' if selection and self.current not in selection else 'disabled')
        if selection:
            job = selection[0]
            text = self.warnings.get(job) or job.error or (job.title or job.url) + '  ·  ' + job.channel
            self.show_detail(text + '\n' + str(Path(job.folder) / job.filename) + '  ·  ' + job.url)
        elif not self.worker:
            self.show_detail('Incolla un link di canale per scegliere i contenuti, oppure uno o più video, uno per riga.')

    def draw_job(self, job, n):
        fmt = ('MKV', 'MP4', 'Audio', 'MP3')[DOWNLOAD_CHOICES.index(job.quality)]
        state = {'waiting':'In coda', 'active':'In corso', 'ok':'OK',
                 'error':'Errore 403' if '403' in job.error else 'Errore'}[job.state]
        key = str(id(job))
        if not self.tree.exists(key):
            self.tree.insert('', 'end', iid=key)
        if job is self.current and self.progress['mode'] == 'determinate' and self.progress['value']:
            state = f"{self.progress['value']:.0f} %"
        self.tree.item(key, values=(n, job.title or job.url, job.channel or '—',
                                    fmt + (' + TXT' if job.transcript else ''), state), tags=(job.state,))

    def refresh(self, update_details=True):
        jobs = self.queue.jobs
        states = [j.state for j in jobs]
        for n, job in enumerate(jobs, 1):
            self.draw_job(job, n)
        self.summary.configure(text=f"{len(jobs)} totali   ·   {states.count('ok')} OK   ·   "
                               f"{states.count('error')} errori   ·   {states.count('active')} in corso   ·   "
                               f"{states.count('waiting')} in coda")
        self.clean_button.configure(state='normal' if 'ok' in states else 'disabled')
        self.retry_button.configure(state='normal' if 'error' in states and (not self.worker or self.current) else 'disabled')
        label = 'Pausa' if self.running else ('Revoca pausa' if self.current else 'Avvia coda')
        enabled = self.current or ('waiting' in states and not self.worker)
        self.pause_button.configure(text=label, state='normal' if enabled and not self.cancelling else 'disabled')
        if update_details:
            self.details()

    def persist(self):
        try:
            self.queue.save()
            return True
        except OSError as error:
            self.running = False
            self.log_message(str(error))
            self.status.set('Coda non salvata. Verifica lo spazio e i permessi, poi riprova.')
            self.show_detail(str(error))
            return False

    def input_changed(self, event):
        if self.url_entry.edit_modified():
            self.url_entry.edit_modified(False)
            address = channel_url(self.url_entry.get('1.0', 'end'))
            self.download_button.configure(text='Scegli dal canale…' if address else '+ Aggiungi alla coda')

    def add_channel(self, videos, options):
        before = len(self.queue.jobs)
        metadata = {v.url: v for v in videos}
        self.queue.add('\n'.join(metadata), *options)
        new = self.queue.jobs[before:]
        for job in new:
            video = metadata[job.url]
            job.title, job.channel = video.title, video.channel
        if not self.persist():
            del self.queue.jobs[before:]
            return False
        self.url_entry.delete('1.0', 'end')
        self.refresh()
        if new and not self.worker:
            key = str(id(new[0]))
            self.tree.see(key)
            self.tree.selection_set(key)
        message = f'{videos[0].channel} · Aggiunti alla coda {len(new)} contenuti.'
        self.log_message(message)
        if not self.worker:
            self.status.set(message + ' Premi Avvia coda per iniziare.')
        return True

    def enqueue(self):
        lines = self.url_entry.get('1.0', 'end').strip()
        if not lines or not self.folder.get().strip():
            self.status.set('Inserisci uno o più link e scegli la cartella di destinazione.')
            return False
        try:
            self.folder.set(str(Path(self.folder.get()).expanduser().resolve()))
            self.save_settings()
        except (ValueError, RuntimeError, OSError) as exc:
            self.status.set(str(exc))
            return False
        address = channel_url(lines)
        if address:
            ChannelDialog(self, address, self.folder.get(), self.quality.get(), self.include_transcript.get())
            return False
        if any(channel_url(line) for line in lines.splitlines()):
            self.show_detail('Inserisci il link di un solo canale per volta, separatamente dai link dei video.')
            return False
        before = len(self.queue.jobs)
        invalid, duplicates = self.queue.add(lines, self.folder.get(), self.quality.get(), self.include_transcript.get())
        if not self.persist():
            del self.queue.jobs[before:]
            return False
        self.url_entry.delete('1.0', 'end')
        self.url_entry.insert('1.0', '\n'.join(invalid))
        self.refresh()
        added = len(self.queue.jobs) - before
        if added:
            key = str(id(self.queue.jobs[-1]))
            if not self.worker:
                self.tree.see(key)
                self.tree.selection_set(key)
        result = f'Aggiunti {added}   ·   Duplicati ignorati {duplicates}   ·   Link da correggere {len(invalid)}'
        if not self.worker:
            self.status.set(result)
        self.log_message(result)
        if invalid or duplicates:
            self.show_detail(result)
        return bool(added)

    def quick_start(self, event):
        if self.enqueue() and not self.worker:
            self.running = True
            self.advance()
        return 'break'

    def remove(self, completed=False):
        targets = {j for j in self.queue.jobs if j.state == 'ok'} if completed else set(self.selected())
        targets.discard(self.current)
        previous = self.queue.jobs
        self.queue.jobs = [j for j in previous if j not in targets]
        if self.persist():
            for job in targets:
                self.warnings.pop(job, None)
            self.tree.delete(*(str(id(j)) for j in targets))
        else:
            self.queue.jobs = previous
        self.refresh()

    def retry(self, selection=None):
        for job in self.queue.jobs if selection is None else selection:
            if job.state == 'error':
                job.state = 'waiting'
        if not self.persist():
            return
        self.running = True
        self.advance()

    def toggle_queue(self):
        self.running = not self.running
        self.advance()

    def advance(self):
        if self.closing:
            return
        if self.running and not self.worker:
            job = self.queue.next_job()
            if job is None:
                self.running = False
            else:
                job.state = 'active'
                if self.persist():
                    self.current = job
                    job.error = ''
                    key = str(id(job))
                    if not any(j.state == 'error' for j in self.selected()):
                        self.tree.see(key)
                        self.tree.selection_set(key)
                    self.start('download')
                else:
                    job.state = 'waiting'
        self.refresh()

    def set_busy(self, busy):
        for widget in (self.preview_button, self.update_button, self.transcript_button, self.auth_button):
            widget.configure(state='disabled' if busy else 'normal')
        if busy:
            self.cancel_button.configure(state='normal')
            self.cancel_button.pack(side='right', padx=self.px(6), before=self.summary)
        else:
            self.cancel_button.pack_forget()

    def start(self, action):
        if self.worker is not None:
            return
        job = self.current
        if job:
            url, folder, quality, include_transcript = job.url, Path(job.folder), job.quality, job.transcript
        else:
            try:
                lines = self.url_entry.get('1.0', 'end').strip()
                if not lines and self.selected():
                    lines = self.selected()[0].url
                url = normalize_url(lines) if action != 'update' else ''
                if not self.folder.get().strip():
                    raise ValueError('Scegli la cartella in cui salvare i file.')
                folder = Path(self.folder.get()).expanduser().resolve()
                self.save_settings()
            except (ValueError, RuntimeError, OSError) as error:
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
                    self.events.put(('status', 'Anteprima pronta. Aggiungi il link alla coda per scaricarlo.'))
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
                self.events.put(('cancelled', None))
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
        self.refresh()

    def poll(self):
        try:
            while True:
                kind, data = self.events.get_nowait()
                if kind == 'status':
                    self.status.set(data)
                elif kind == 'video':
                    description = data['title'] + '  ·  ' + data['channel'] + '\nFile: ' + data['filename']
                    self.log_message(description)
                    if self.current:
                        job = self.current
                        job.title, job.channel, job.filename = data['title'], data['channel'], data['filename']
                        self.refresh()
                        self.persist()
                    else:
                        self.show_detail(description)
                elif kind == 'progress':
                    self.progress.stop()
                    self.progress.configure(mode='determinate')
                    total = data.get('total_bytes') or data.get('total_bytes_estimate') or 0
                    downloaded = data.get('downloaded_bytes') or 0
                    if total:
                        self.progress['value'] = min(100, downloaded / total * 100)
                        if self.current:
                            self.tree.set(str(id(self.current)), 'state', f"{self.progress['value']:.0f} %")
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
                    if self.current:
                        self.warnings[self.current] = self.warnings.get(self.current, '') + data
                elif kind == 'catalog_error':
                    self.status.set('File salvato. Tabella non aggiornata. Vedi Attività.')
                    self.log_message(data)
                    if self.current:
                        self.warnings[self.current] = data + '\n'
                elif kind == 'cancelled':
                    self.status.set('Operazione annullata.')
                    if self.current:
                        self.current.state = 'waiting'
                        self.running = False
                elif kind in ('auth_error', 'error', 'download_forbidden'):
                    self.progress.stop()
                    self.status.set('Accesso YouTube richiesto.' if kind == 'auth_error'
                                    else 'Operazione non completata. Consulta i dettagli.')
                    self.log_message(data)
                    if self.current:
                        self.current.state = 'error'
                        self.current.error = data
                    else:
                        self.show_detail(data)
                        self.show_activity()
                elif kind == 'idle':
                    self.progress.stop()
                    self.worker = self.engine = None
                    self.cancelling = False
                    self.set_busy(False)
                    if self.current:
                        job = self.current
                        self.current = None
                        if job.state == 'active':
                            job.state = 'ok'
                            job.error = ''
                        self.refresh()
                        saved = self.persist()
                        if not saved and self.closing:
                            self.closing = False
                            messagebox.showwarning('Coda non salvata', self.status.get())
                        if saved and not self.closing:
                            self.advance()
                    else:
                        self.refresh(update_details=False)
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
        if self.engine and not self.cancelling:
            self.running = False
            self.cancelling = True
            self.refresh()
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
        elif self.queue_error is not None or self.persist():
            self.destroy()


if __name__ == '__main__':
    # Two processes must never resume or overwrite the same queue.
    if os.name == 'nt':
        import hashlib
        suffix = hashlib.sha256(str(SETTINGS.resolve()).lower().encode()).hexdigest()
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        mutex = kernel.CreateMutexW(None, False, 'Local\\YoutubeDownloader-' + suffix)
        if not mutex or ctypes.get_last_error() == 183:
            ctypes.windll.user32.MessageBoxW(None, 'Controlla se Youtube Downloader è già aperto.',
                                             'Youtube Downloader', 64)
            sys.exit()
    App().mainloop()
