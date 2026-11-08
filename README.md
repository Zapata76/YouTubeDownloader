# Youtube Downloader

App desktop portatile per Windows x64, con interfaccia in italiano.

## Licenza e contributi

Il codice di Youtube Downloader è distribuito con [licenza MIT](LICENSE). Chiunque può usarlo, copiarlo, modificarlo, distribuirlo, venderlo o incorporarlo in altri progetti, anche proprietari, mantenendo l'avviso di copyright e il testo della licenza. Non è obbligatorio rendere pubbliche le modifiche né inviarle a questo progetto.

Per sviluppare una versione indipendente, crea un **fork** del repository e lavora sui tuoi branch. Le pull request verso questo progetto sono benvenute, ma facoltative. I contributi proposti a questo repository devono essere compatibili con la sua licenza MIT.

La licenza MIT si applica al codice di questo progetto. I programmi esterni scaricati dalla preparazione, tra cui yt-dlp, FFmpeg e Deno, conservano le rispettive licenze: non vengono ripubblicati sotto MIT. Il repository contiene i sorgenti dell'app; eseguibili esterni, cookie, preferenze personali, cataloghi e download sono esclusi tramite `.gitignore`.

## Avvio

Apri **Youtube Downloader.exe** nella cartella del progetto. La cartella `tools` deve restare accanto all'eseguibile. Non serve installare Python per usare l'eseguibile già compilato. L'icona rappresenta un video con una freccia di download.

1. Incolla l'URL di un video YouTube.
2. Scegli la cartella: viene ricordata e tutti i download vengono salvati direttamente lì, senza sottocartelle per canale. La destinazione iniziale è `Video` accanto all'app.
3. Nel menu **Formato**, scegli **Massima qualità (MKV)**, **MP4 compatibile**, **Solo audio (qualità originale)** oppure **Solo audio (MP3 320 kbps)**. La scelta viene ricordata quando avvii un'operazione.
4. Lascia selezionato **Salva anche il testo originale** per ottenere anche la trascrizione in TXT, oppure disattivalo per scaricare soltanto il video o l'audio.
5. Premi **Scarica video** oppure **Scarica audio**, secondo il formato scelto. A download completato puoi aprire la cartella o premere **Riproduci ultimo file** per usare il lettore predefinito.

**Solo trascrizione** scarica il testo senza scaricare video o audio; è utile anche per i file già presenti. Il catalogo CSV registra i download di video e audio, quindi questa operazione non aggiunge righe.

**Anteprima nome** legge titolo e canale senza scaricare il video. **Annulla** interrompe il processo e rimuove i file temporanei della sessione. La percentuale si riferisce alla traccia corrente: video e audio possono essere scaricati separatamente, poi uniti.

La finestra si adatta all'area utile del monitor, tenendo conto dell'ingrandimento Windows e della barra delle applicazioni. I comandi principali restano visibili in basso; riducendo la finestra, il contenuto scorre con la rotella o la barra laterale e le opzioni si dispongono in verticale. **Annulla** compare durante un'operazione. **Mostra attività** apre il registro dei dettagli, che si espande anche in caso di errore. **Apri cartella** e **Riproduci ultimo file** si trovano nel riquadro del download. `Ctrl+Invio` avvia il download.

## Solo audio

- **Solo audio (qualità originale)** scarica la migliore traccia audio disponibile e ne conserva il codec senza ricompressione. L'estensione dipende dalla sorgente, per esempio `.opus` o `.m4a`; il lettore deve supportare quel formato.
- **Solo audio (MP3 320 kbps)** scarica la migliore traccia audio e la converte in `.mp3` a 320 kbps. È una conversione con perdita: non aumenta la qualità della sorgente, ma favorisce la compatibilità con i lettori.

Entrambe le modalità scaricano esclusivamente una traccia audio, senza scaricare il video. Se YouTube non rende disponibile una traccia solo audio, viene segnalato un errore. Il file si chiama `Canale - Titolo.ext`, viene salvato nella cartella scelta e aggiorna lo stesso `catalogo.csv`. Scaricare sia video sia audio dello stesso URL mantiene una sola riga nel catalogo. La trascrizione originale è disponibile anche insieme all'audio, con le stesse regole descritte qui sotto.

## Trascrizione nella lingua originale

L'app salva un file `Canale - Titolo.txt` nella cartella di destinazione, con lo stesso nome del file video o audio quando viene scaricato insieme. Il TXT contiene il testo YouTube in UTF-8, senza timestamp e senza tradurlo o riassumerlo.

La scelta usa la lingua originale segnalata dalle tracce YouTube; preferisce la traccia fornita dall'autore nella stessa lingua, altrimenti quella automatica originale. Le tracce con un parametro di traduzione vengono escluse. Se la lingua originale è incerta, manca la traccia oppure YouTube ne impedisce il recupero, l'app segnala il problema nell'attività e conserva il file scaricato e il relativo catalogo. Non sceglie una traduzione come ripiego. Il riconoscimento automatico può comunque contenere errori di trascrizione.

Nei video con doppiaggi automatici possono comparire più trascrizioni etichettate come originali. L'app usa la lingua della traccia audio contrassegnata come originale per distinguerle; la sola lingua di riproduzione predefinita non viene considerata una prova della lingua originale.

L'opzione viene ricordata tra gli avvii. **Solo trascrizione** funziona anche quando l'opzione per il download insieme al video o all'audio è disattivata. In questa modalità, se il TXT esiste già viene aggiunto un numero al nome. Durante un download con video o audio, un TXT già esistente con lo stesso nome non viene sovrascritto e viene segnalato un avviso. Annullare la trascrizione dopo il completamento del download conserva il file scaricato.

## Comportamento

- Dopo ogni download completato, l'app aggiorna `catalogo.csv` nella stessa cartella di video e audio. La tabella contiene **Nome canale**, **Titolo del video** e **URL** completo del singolo video, senza parametri della playlist. Conserva i nomi e i titoli originali, inclusi accenti e punteggiatura; la pulizia si applica solo al nome del file video o audio.
- Il CSV usa UTF-8 con BOM e separatore `;`, per aprirlo in Excel con impostazioni italiane. Per impostazioni regionali diverse, importa il file scegliendo UTF-8 e punto e virgola. I testi che Excel potrebbe interpretare come formule sono preceduti da un apostrofo.
- Ogni URL compare una sola volta nella tabella: un nuovo download dello stesso video ne aggiorna i dati. Download annullati o falliti e semplici anteprime non aggiungono righe. La tabella viene conservata tra gli avvii; ogni cartella di destinazione ha il proprio catalogo.
- Se il CSV non può essere aggiornato (per esempio perché aperto in Excel), l'app mostra un avviso esplicito e conserva il file completato e la tabella precedente. Chiudi il CSV durante i download.

- Accetta link `watch?v=`, `youtu.be`, Shorts, live già concluse e link embed. Usa il solo ID video; ignora playlist, indice, timestamp e tracciamento. Le playlist intere non vengono scaricate.
- Nome: `Canale - Titolo.ext`, con lettere accentate conservate e senza emoji, icone e punteggiatura. Per esempio: `Scattacoltrend in Borsa - BIG TECH IN CADUTA A QUESTO PREZZO SI COMPRA.mkv`.
- I nomi molto lunghi vengono abbreviati per rispettare i limiti Windows. In caso di nomi uguali si aggiunge un numero, senza sovrascrivere il file precedente.
- **MKV** seleziona la migliore traccia video e la migliore traccia audio esposte da YouTube, senza un limite artificiale alla risoluzione e senza ricompressione. La qualità dipende dall'originale e dai formati disponibili. Il lettore deve supportare i codec del video (che possono essere VP9 o AV1).
- **MP4 compatibile** sceglie H264 e AAC senza ricompressione; può offrire una risoluzione inferiore alla modalità MKV. Se questi codec non sono disponibili viene mostrato un errore.
- I video salvati si riproducono senza gli annunci inseriti dal player YouTube. Eventuali sponsorizzazioni registrate dentro il video restano presenti.
- Video privati, riservati, non disponibili o che richiedono autenticazione possono non essere scaricabili. L'accesso tramite cookie è facoltativo e si attiva soltanto scegliendo una sessione in **Accesso YouTube**. Le dirette in corso non sono supportate.
- Le preferenze vengono salvate in `data/settings.json`, accanto all'app: usa una cartella scrivibile. Non vengono aggiunti avvio automatico o servizi.

## Video che richiedono accesso o conferma dell’età

Se YouTube risponde «Sign in to confirm your age», il video richiede un account autorizzato a riprodurlo. L'aggiornamento del motore da solo non sostituisce l'accesso.

1. Apri il video su YouTube nel browser, accedi e completa l'eventuale verifica richiesta da YouTube. Verifica di poter riprodurre il video con quell'account.
2. Nell'app premi **Accesso YouTube…**, in basso a sinistra.
3. Seleziona **Firefox**, **Chrome** o **Edge** e premi **Applica** per autorizzare l'uso dei cookie del browser scelto. Viene usato il profilo individuato dal motore; deve contenere la sessione corretta. In alternativa, scegli **File cookies.txt** e seleziona un file Netscape esportato dalla tua sessione YouTube.
4. Riprova il download. L'accesso si applica anche all'anteprima e alle trascrizioni.

La scelta rimane attiva soltanto fino alla chiusura dell'app. Puoi disattivarla selezionando **Senza accesso**. L'app non richiede la password e non salva la scelta nelle preferenze. Per un file cookie viene usata una copia temporanea, eliminata alla fine della singola operazione del motore; il file originale resta invariato. I cookie sono dati di accesso: non condividerli o inserirli nel catalogo dei video.

Se il browser impedisce la lettura dei cookie perché il database è occupato, chiudilo e riprova. La cifratura del browser può impedirne la lettura anche quando è chiuso: in quel caso usa un file Netscape esportato dalla sessione corretta. Cookie scaduti, un altro profilo o un account senza accesso al video possono continuare a produrre l'errore. Il pulsante **Apri video su YouTube** apre il browser predefinito: se hai scelto un altro browser per i cookie, apri il video anche in quello.

Riferimenti ufficiali: [cookie con yt-dlp](https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp), [esportazione dei cookie YouTube](https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies).

## Preparazione dai sorgenti

Per Windows x64, Python 3.10+ con Tk e accesso Internet:

```powershell
python -m pip install -r requirements-build.txt
python scripts/prepare.py
```

In alternativa fai doppio clic su `Prepara app.cmd`. La preparazione scarica yt-dlp nightly, FFmpeg/ffprobe e Deno dai rispettivi repository GitHub, verifica il digest SHA256 quando pubblicato dalla release API, e compila l'interfaccia con PyInstaller. Le versioni e gli hash scaricati sono registrati in `tools/*-release.json`. I componenti possono essere voluminosi. Le release esterne vengono risolte al momento della preparazione.

Per avviare dai sorgenti: `python app.py`. Per verificare il motore: `python -m unittest discover -s tests -v`.

Per verificare l'interfaccia su Windows: `python scripts/smoke_ui.py`. Controlla i limiti del desktop, il ridimensionamento, i titoli lunghi, lo scorrimento, i pulsanti durante le operazioni e il recupero dagli errori senza scaricare file. Un argomento opzionale, ad esempio `1.5`, simula il testo e i controlli al 150%.

Per verificare le modalità audio con yt-dlp e FFmpeg reali: `python scripts/smoke_audio.py`. Il controllo usa un breve audio sintetico e un server locale, senza accedere a YouTube o leggere cookie; verifica selezione solo audio, conservazione dei pacchetti originali, MP3 a 320 kbps, trascrizione e catalogo.

## Aggiornamenti e dipendenze

Se YouTube rifiuta il download con **HTTP 403**, l'app riprova una sola volta richiedendo nuovi collegamenti, con lo stesso formato e la stessa modalità di accesso. Ogni tentativo usa una cartella temporanea separata; i file incompleti vengono rimossi e non entrano nel catalogo. Se il rifiuto persiste, viene mostrato un messaggio specifico: può essere un problema temporaneo o di compatibilità con YouTube, anche con il motore aggiornato.

Il pulsante **Aggiorna motore** aggiorna yt-dlp nel canale ufficiale già installato (nightly nella configurazione iniziale). Un cambiamento di YouTube può richiedere un aggiornamento. Deno e FFmpeg restano alle versioni scaricate durante la preparazione.

- [yt-dlp e documentazione](https://github.com/yt-dlp/yt-dlp): estrazione e download; l'eseguibile ufficiale include componenti GPLv3+.
- [FFmpeg Builds di yt-dlp](https://github.com/yt-dlp/FFmpeg-Builds): unione di audio e video; build GPL.
- [Deno](https://github.com/denoland/deno): runtime JavaScript, licenza MIT.
- [Supporto JavaScript per YouTube](https://github.com/yt-dlp/yt-dlp/wiki/EJS).
- [PyInstaller](https://pyinstaller.org/): packaging dell'interfaccia, GPL con eccezione per i bundle generati.

I componenti esterni mantengono le rispettive licenze; consultare i repository originali prima di ridistribuire il pacchetto.

## Nome e icona dell'app

Il nome dell'app è **Youtube Downloader**, sia nell'interfaccia sia nel file eseguibile e nelle proprietà Windows. L'icona è inclusa nell'eseguibile e compare anche nella finestra e nell'intestazione.

I sorgenti grafici sono in `assets/youtube-downloader.svg`; i formati PNG e ICO (da 16 a 256 pixel) sono già pronti nella stessa cartella. Per rigenerarli dalla geometria definita nello script, installa Pillow ed esegui `python scripts/make_icon.py`. Per ricompilare l'app con nome, icona e metadati Windows, esegui `python scripts/prepare.py`.
