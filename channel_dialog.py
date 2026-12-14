"""Channel selection window. Only confirmed items reach the main queue."""
import csv
import queue
import threading
import tkinter as tk
from tkinter import ttk

from channels import PERIODS, catalog_urls, filtered, read_channel
from core import Cancelled, Engine
from ui_layout import BACKGROUND, window_bounds, work_area


def clock(seconds):
    if seconds is None:
        return '—'
    minutes, s = divmod(seconds, 60)
    hours, m = divmod(minutes, 60)
    return f'{hours}:{m:02}:{s:02}' if hours else f'{m}:{s:02}'


class ChannelDialog(tk.Toplevel):
    def __init__(self, app, address, folder, quality, transcript):
        super().__init__(app)
        self.withdraw()
        self.title('Seleziona dal canale · Youtube Downloader')
        self.transient(app)
        self.app, self.address = app, address
        self.options = folder, quality, transcript
        self.engine = Engine(self.report, auth=app.auth_config)
        self.events = queue.Queue()
        self.videos = []
        self.checked = set()
        self.rows = []
        self.omitted = set()
        self.catalog = set()
        self.loading = True
        self.cancelled = False
        self.timer = None
        self.kind = tk.StringVar(self, 'Tutti')
        self.period = tk.StringVar(self, next(iter(PERIODS)))
        self.minimum = tk.StringVar(self)
        self.maximum = tk.StringVar(self)
        self.search = tk.StringVar(self)
        self.skip = tk.BooleanVar(self, True)
        self.order = tk.StringVar(self, 'Più recenti')
        self.msg = tk.StringVar(self, 'Lettura del canale…')
        self.name = tk.StringVar(self, 'Contenuti del canale')
        self.count = tk.StringVar(self)
        self.total = tk.StringVar(self)
        px = app.px
        width, height, x, y, _, _ = window_bounds(work_area(app), app.ui_scale)
        self.geometry(f'{width}x{height}+{x}+{y}')
        self.minsize(min(width, px(724)), min(height, px(430)))
        self.configure(background=BACKGROUND)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        header = tk.Frame(self, bg='#132747', padx=px(16), pady=px(10))
        header.grid(row=0, sticky='ew')
        tk.Label(header, textvariable=self.count, bg='#132747', fg='#c5d9fa',
                 font=('Segoe UI', 10)).pack(side='right')
        tk.Label(header, textvariable=self.name, width=1, anchor='w', bg='#132747', fg='white',
                 font=('Segoe UI Semibold', 15)).pack(side='left', fill='x', expand=True)
        self.form = ttk.Frame(self, padding=px(10), style='Card.TFrame')
        self.form.grid(row=1, sticky='ew', padx=px(12), pady=px(9))
        for col, label in enumerate(('Tipo', 'Pubblicazione', 'Durata in minuti', 'Cerca nel titolo')):
            ttk.Label(self.form, text=label, style='Field.TLabel').grid(row=0, column=col, sticky='w')
        self.form.columnconfigure(3, weight=1)
        for col, var, choices in [(0, self.kind, ('Tutti','Video','Shorts','Dirette concluse')),
                                  (1, self.period, tuple(PERIODS))]:
            ttk.Combobox(self.form, textvariable=var, values=choices, state='readonly',
                         width=16, font=('Segoe UI', 9)).grid(row=1, column=col, padx=(0, px(12)), sticky='w')
        times = ttk.Frame(self.form, style='White.TFrame')
        times.grid(row=1, column=2, padx=(0,px(12)))
        for text, value in [('Da', self.minimum), ('a', self.maximum)]:
            ttk.Label(times, text=text, style='Muted.TLabel').pack(side='left', padx=px(4))
            ttk.Entry(times, width=5, textvariable=value).pack(side='left')
        ttk.Entry(self.form, textvariable=self.search, width=1).grid(row=1, column=3, sticky='ew')
        self.exclude = ttk.Checkbutton(self.form, text='Escludi i video già nel catalogo', variable=self.skip)
        self.exclude.grid(row=2, column=0, columnspan=3, sticky='w', pady=(px(7), 0))
        ttk.Button(self.form, text='Azzera filtri', style='Inline.TButton',
                   command=self.reset).grid(row=2, column=3, sticky='e')
        panel = ttk.Frame(self, style='Card.TFrame', padding=px(5))
        panel.grid(row=2, sticky='nsew', padx=px(12))
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        bar = ttk.Frame(panel, style='White.TFrame')
        bar.grid(row=0, columnspan=2, sticky='ew', pady=(0, px(4)))
        ttk.Label(bar, textvariable=self.total, font=('Segoe UI Semibold', 11)).pack(side='left', padx=px(6))
        ttk.Combobox(bar, textvariable=self.order, state='readonly', width=14,
                     values=('Più recenti', 'Più vecchi', 'Più lunghi', 'Più brevi')).pack(side='right')
        ttk.Button(bar, text='Nessuno', command=lambda: self.select(False), style='Inline.TButton').pack(side='right')
        ttk.Button(bar, text='Seleziona tutti', command=lambda: self.select(True), style='Inline.TButton').pack(side='right')
        self.tree = ttk.Treeview(panel, columns=('mark','title','kind','date','length'), show='headings',
                                 selectmode='browse', height=1)
        for key, title, size in [('mark','',36), ('title','Titolo',155), ('kind','Tipo',120),
                                 ('date','Data stimata',110), ('length','Durata',82)]:
            self.tree.heading(key, text=title, anchor='w')
            self.tree.column(key, width=px(size), stretch=key=='title', minwidth=px(25))
        self.tree.grid(row=1, column=0, sticky='nsew')
        self.tree.tag_configure('on', foreground='#123f8a')
        self.tree.tag_configure('off', foreground='#687b94')
        scroll = ttk.Scrollbar(panel, command=self.tree.yview)
        scroll.grid(row=1, column=1, sticky='ns')
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind('<Button-1>', self.toggle)
        self.tree.bind('<space>', self.toggle)
        self.tree.bind('<<TreeviewSelect>>', self.show_title)
        self.note = ttk.Label(panel, textvariable=self.msg, style='Muted.TLabel', width=1, wraplength=width-px(55))
        self.note.grid(row=2, columnspan=2, sticky='ew', padx=px(5), pady=px(4))
        footer = ttk.Frame(self, padding=(px(12), px(9)))
        footer.grid(row=3, sticky='ew')
        self.confirm = ttk.Button(footer, style='Primary.TButton', text='Aggiungi alla coda',
                                  command=self.submit, state='disabled')
        self.confirm.pack(side='right')
        self.back = ttk.Button(footer, text='Annulla', command=self.close)
        self.back.pack(side='right', padx=px(7))
        ttk.Label(footer, text=quality + ('  + TXT' if transcript else '') + '\n' + folder,
                  width=1, style='Muted.TLabel', background=BACKGROUND).pack(side='left', fill='x', expand=True)
        self.tree.bind('<Double-Button-1>', lambda event: 'break')
        self.progress = ttk.Progressbar(self, mode='indeterminate')
        self.progress.grid(row=1, sticky='ew', padx=px(35))
        self.form.grid_remove()
        self.progress.start(15)
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.bind('<Escape>', lambda e: self.close())
        self.bind('<Configure>', self.resize, add='+')
        for variable in (self.kind, self.period, self.minimum, self.maximum, self.search, self.skip, self.order):
            variable.trace_add('write', self.schedule)
        self.deiconify()
        self.grab_set()
        threading.Thread(target=self.load, daemon=True).start()
        self.after(80, self.poll)

    def resize(self, event):
        if event.widget is self:
            self.note.configure(wraplength=max(200, event.width-self.app.px(55)))

    def report(self, kind, value):
        self.events.put((kind, value))

    def load(self):
        try:
            videos, notice = read_channel(self.engine, self.address, lambda msg: self.report('status', msg))
            self.report('result', (videos, notice))
        except Cancelled:
            pass
        except Exception as error:
            self.report('error', str(error))
        finally:
            self.report('idle', None)

    def poll(self):
        while True:
            try:
                kind, data = self.events.get_nowait()
            except queue.Empty:
                self.after(80, self.poll)
                return
            if kind == 'idle':
                self.loading = False
                self.progress.stop()
                self.progress.grid_remove()
                if self.cancelled:
                    self.destroy()
                elif self.videos:
                    self.ready()
                else:
                    self.back.configure(text='Chiudi')
                return
            if self.cancelled:
                continue
            if kind == 'result':
                self.videos, self.notice = data
            elif kind == 'status':
                self.msg.set(data)
            else:
                self.app.log_message(data)
                if kind == 'error':
                    self.msg.set('Lettura non riuscita. ' + data[:240] + '  ·  Dettagli in Mostra attività.')

    def ready(self):
        self.form.grid()
        self.name.set(self.videos[0].channel)
        self.count.set(f'{len(self.videos)} contenuti')
        try:
            self.catalog = catalog_urls(self.options[0])
        except (OSError, ValueError, csv.Error) as error:
            self.app.log_message(str(error))
            self.skip.set(False)
            self.exclude.configure(state='disabled', text='Catalogo non leggibile · Controlla i duplicati')
        else:
            found = sum(v.url in self.catalog for v in self.videos)
            self.exclude.configure(text=f'Escludi i contenuti già in catalogo ({found})')
        self.reset()

    def reset(self):
        self.omitted.clear()
        self.kind.set('Tutti')
        self.period.set(next(iter(PERIODS)))
        self.search.set('')
        self.minimum.set('')
        self.maximum.set('')
        self.order.set('Più recenti')
        self.skip.set(not self.exclude.instate(['disabled']))

    def schedule(self, *_):
        if self.timer:
            self.after_cancel(self.timer)
        self.confirm.configure(state='disabled')
        self.timer = self.after(120, self.apply)

    def apply(self):
        self.timer = None
        self.tree.delete(*self.tree.get_children())
        self.checked.clear()
        queued = {j.url for j in self.app.queue.jobs if j.quality == self.options[1]}
        excluded = queued | self.catalog if self.skip.get() else queued
        try:
            rows, unknown = filtered(self.videos, self.kind.get(), self.period.get(), self.minimum.get(),
                                     self.maximum.get(), self.search.get(), excluded)
        except ValueError as exc:
            self.rows = []
            self.msg.set(str(exc))
            self.summary()
            return
        order = self.order.get()
        if order == 'Più vecchi':
            rows.sort(key=lambda v: (v.published is None, v.published))
        elif order in ('Più lunghi', 'Più brevi'):
            sign = -1 if order == 'Più lunghi' else 1
            rows.sort(key=lambda v: (v.duration is None, sign * (v.duration or 0)))
        self.rows = rows
        notes = [self.notice] if self.notice else []
        if unknown:
            notes.append(f'{unknown} esclusi per dati mancanti.')
        already = sum(v.url in queued for v in self.videos)
        if already:
            notes.append(f'{already} già in coda nello stesso formato.')
        notes.append('Date indicative. Clicca sulle righe per cambiare la selezione.')
        self.msg.set(' '.join(notes))
        for i, v in enumerate(rows):
            day = v.published.strftime('%d/%m/%Y') if v.published else '—'
            enabled = v.url not in self.omitted
            if enabled:
                self.checked.add(i)
            self.tree.insert('', 'end', iid=str(i), values=('☑' if enabled else '☐', v.title, v.kind, day,
                                                            clock(v.duration)), tags=('on' if enabled else 'off',))
        self.summary()

    def show_title(self, event):
        if self.tree.selection() and self.tree.focus():
            self.msg.set(self.rows[int(self.tree.focus())].title[:120])

    def toggle(self, event):
        key = self.tree.identify_row(event.y) if event.type == tk.EventType.ButtonPress else self.tree.focus()
        if key and self.tree.exists(key):
            self.mark(int(key), int(key) not in self.checked)
            self.summary()

    def mark(self, index, enabled):
        if enabled:
            self.checked.add(index)
            self.omitted.discard(self.rows[index].url)
        else:
            self.checked.discard(index)
            self.omitted.add(self.rows[index].url)
        self.tree.set(str(index), 'mark', '☑' if enabled else '☐')
        self.tree.item(str(index), tags=('on' if enabled else 'off',))

    def select(self, enabled):
        if not self.loading and self.videos and not self.timer:
            for i in range(len(self.rows)):
                self.mark(i, enabled)
            self.summary()

    def summary(self):
        seconds = sum(self.rows[i].duration or 0 for i in self.checked)
        duration = clock(seconds)
        if any(self.rows[i].duration is None for i in self.checked):
            duration += ' + ?'
        self.total.set(f'{len(self.checked)} di {len(self.rows)} selezionati  ·  {duration}')
        self.confirm.configure(text=f'Aggiungi alla coda ({len(self.checked)})',
                               state='normal' if self.checked and not self.timer else 'disabled')

    def submit(self):
        selected = [v for i, v in enumerate(self.rows) if i in self.checked]
        if selected and not self.timer and self.app.add_channel(selected, self.options):
            self.close()
        else:
            self.msg.set('Coda non aggiornata. Controlla le autorizzazioni della cartella.')

    def close(self):
        if self.loading:
            if not self.cancelled:
                self.cancelled = True
                self.back.configure(state='disabled')
                self.msg.set('Annullamento…')
                threading.Thread(target=self.engine.cancel, daemon=True).start()
        else:
            if self.timer:
                self.after_cancel(self.timer)
            self.destroy()
