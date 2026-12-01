# Changelog

## Versione 4.0 - 4.5

  Novità: Inserito il file config.py per una configurazione più flessibile e centralizzata.
  Modifiche: Tutte le impostazioni statiche e sensibili sono state spostate nel file config.py.

## Versione 5.10 - 6.14.5

  Novità: Suddivisione del programma in più file per migliorare la leggibilità e la manutenzione del codice.

  Modifiche:

- [main.py](./main.py): Script principale per l'avvio del bot e del monitoraggio.
- [bot.py](bot.py): Contiene le funzioni per la gestione del bot Telegram.
- [monitor.py](./monitor.py): Contiene le funzioni per il monitoraggio della connessione Ethernet.
- [utils.py](./utils.py): Contiene funzioni di utilità generiche (invio messaggi, logging, ecc.).
- [status.py](./status.py): Contiene lo stato della modalità di manutenzione.

- Versione 6.0.1 : Bug Fix.
- Versione 6.1 : Vengono mantenuti solo i file main e config per alcune problematiche. Inoltre, è stato aggiunto un allarme più invasivo nel caso in cui tutti i dispositivi siano disconnessi.
- Versione 6.3 : Migliorata la gestione dei log e ottimizzazioni varie.
- Versione 6.5 : Implementato il pulsante "Stato Connessione" che invia un messaggio sullo stato delle connessioni dei dispositivi presenti nel file config.
- Versione 6.6 : Implementato l'invio del Log Giornaliero tramite un pulsante nel Bot.
- Versione 6.8 : Migliorata la visualizazzione del Bot
- Versione 6.9 : Bug Fix e impostata la cancellazione automatica dei messaggi dopo sette giorni.
- Versione 6.9.1 : Bug Fix.
- Versione 6.9.2 : Ottimizzazione del codice.
- Versione 6.10 : Implementazione dell'evento "Inizio Giornata"
- Versione 6.11 : Eliminazione di codice ridondante.
- Versione 6.12 : Implementata la possibilità di configurare il path di salvataggio nel file config invece che nel main.
- Versione 6.12.1 : Bug Fix
- Versione 6.13 : Migliorato il codice, in particolare se nel log è presente solo la stringa "Avvio dello Script" e "Inizio giornata", verrà inviato solo "Nessun evento da segnalare".
- Versione 6.14 : Implementata la funzionalità "Maintenence" che permette di mettere in manutenzione il dispositivo singolo. Viene gestita tramite bottoni.
- Versione 6.14.1 : Migliorata "Maintenence".
- Versione 6.14.2 : Migliorata tabulazione di "Stato connessione".
- Versione 6.14.3 : Bug Fix
- Versione 6.14.4 : Inserito il conteggio di "Avvio dello script".
- Versione 6.14.5 : Miglioramento dell'invio del log.

## Versione 7

<!-- markdownlint-disable MD033 -->

- Versione 7.0 : Implementazione di un Database MySQL.<br>
  Novità : Adesso è presente un Database, chiamato NetworkAllarm, che gestisce i dispositivi e lo stato di Maintenence.<br>
  Tutti i dispositivi presenti nella variabile indirizzi_ping del file [config.py](./config.py) vengono importati nel database all'avvio dello script.
- Versione 7.0.1 : Bug Fix.
- Versione 7.0.2 : Ottimizazzione del codice.
- Versione 7.1 : Aggiunta funzione di "Aggiunta Dispositivo".
- Versione 7.1.1 : Miglioramento generale del codice.
- Versione 7.1.2 : Miglioramento della migrazione dal file config.py al DB.
- Versione 7.2 : Aggiunta funzione di "Rimozione Dispositivo".
- Versione 7.3 : Aggiunta funzione di "Modifica Dispositivo".
- Versione 7.3.1 : Bug Fix nella funzione di "Modifica Dispositivo".
- Versione 7.4 : Migliorata la UI.
- Versione 7.4.1 : Bug Fix.
- Versione 7.4.2 : Ottimizzazione del codice.
- Versione 7.5 : Creazione di uno script di controllo per il file log.
- Versione 7.5.1 : Bug Fix dello script di verifica del file di log.
- Versione 7.6 : Creazione di uno script che archivia la directory contenente i log del mese precedente per ottimizzare lo spazio disponibile.
- Versione 7.7 : Creazione di uno script che verifica che il servizio sia attivo, in caso non lo fosse lo avvia automaticamente.
- Versione 7.7.1 : Bug Fix.

## Versione 8

- Versione 8.0 : Creazione di uno script che automatizzi l'installazione e l'aggiornamento di NetworkAllarm.
- Versione 8.1 : Ottimizzazione generale del codice.
- Versione 8.1.1 : Bug Fix.
- Versione 8.1.2 : Migliorata Documentazione.
- Versione 8.1.3 : Bug Fix allo script 'Archive Log'.
- Versione 8.2 : Creazione degli script di [Backup](./backup.py) e di [Restore](./restore.py).
- Versione 8.2.1 : Miglioramento dello script ["restore"](./restore.py).
- Versione 8.2.2 : Miglioramento dello script ["backup"](./backup.py), nello specifico aggiunto il trasferimento in un altro host. Tuttavia, nel caso in cui non si voglia questa funzione, è presente questo [file](./backup_no_transfer.py).
- Versione 8.2.3 : Risolta problematica relativa alla generazione esterna del file di log.
- Versione 8.3 : Miglioramento della gestione degli allarmi.
- Versione 8.3.1 : Risolto un problema relativo al pulsante "Start".
- Versione 8.3.2 : Risolte problematiche relativo all'invio delle notifiche.
- Versione 8.3.3 : Risolte problematiche relative all'aggiunta di un dispositivo in Maintenence Mode.
- Versione 8.4 : Creazione dello script di [aggiornamento](./upgrade.py) automatico.
- Versione 8.4.1 : Migliorata la UI del Bot.

## Versione 9

- Versione 9.0 : Introduzione della funzionalità 'System Advance' che permette di ottenere le informazioni inerenti ad uptime, processi, memoria e spazio disponibile dei dispositivi monitorati.
- Versione 9.0.1 : Risolte problematiche con Windows.
- Versione 9.0.2 : Miglioramento della funzione 'System Advance'.
- Versione 9.0.3 : Migliorato monitoraggio dei File System.
- Versione 9.0.4 : Introdotto il Monitoraggio della CPU (per Linux).
- Versione 9.0.5 : Migliorata gestione dei processi su Windows.
- Versione 9.0.6 : Miglioramento di System Advance per Windows.
- Versione 9.0.7 : Migliorata la gestione generale di System Advance per Windows.
- Versione 9.1 : Introdotta una funzionalità che permette di definire la password dell'utente per la connessione SSH all'interno del file [config.py](./config.py).
- Versione 9.2 : Introdotto un filtro per i FileSystem ed i Dischi da monitorare. In assenza, mostrerà tutti quelli disponibili.
- Versione 9.3 : Miglioramento generale del codice ed introduzione dinamica del path dei log.
- Versione 9.4 : Miglioramento della gestione fra il file [main.py](./main.py) e [config.py](./config.py).
- Versione 9.4.1 : Bug Fix.

## Versione 10

**Nuove Features:**
- **Installer Unificato (`setup.py`):** Gestisce dipendenze apt/pip, configurazione DB e creazione servizi systemd.
- **High Availability:** Introdotto sistema di Failover con monitoraggio heartbeat tra due nodi.
- **Update Manager:** Strumento per aggiornamenti "smart" dal repository GitHub e editing manuale sicuro.
- **Log Robustness:** Gestione avanzata dei log con buffer offline e protezione da blocchi I/O su mount di rete instabili.
- **Inline Menus:** Migliorata la UX per la gestione dispositivi.

**Bug Fix e Release:**
- Versione 10.0.1 : Ripristinata la Manutenzione per dispositivo.
- Versione 10.0.2 : Miglioramento nella gestione degli errori.
- Versione 10.0.3 : Miglioramento di [Update_Manager](./update_manager.py).
- Versione 10.0.4 : Miglioramento nella gestione del nodo secondario.
- Versione 10.0.5 : Miglioramento nella gestione dei dispositivi.
- Versione 10.0.6 : Miglioramento della gestione della Manutenzione Temporanea.
- Versione 10.1 : Nuova gestione delle Manutenzioni.
- Versione 10.1.1 : Risoluzione problematiche di stabilità e crash a runtime:
  - Risolto crash in [notify_switch](./notify_switch.py) durante lo stop del failover tramite fallback sicuro sugli hostname.
  - Risolto crash di unpack tuple in [main](./main.py) (`load_maintenance_data`) in presenza di dati non validi o corrotti.
  - Corretto l'ordine nel processo di backup in [backup](./backup.py): dump MySQL eseguito e verificato prima della creazione dell'archivio `.tar`.
  - Rimosso lo svuotamento preventivo a 0 byte del file in [Update_Manager](./update_manager.py) prima dell'apertura dell'editor `vi`.
  - Risolto errore sul controllo duplicati in modifica dispositivo in [main](./main.py).
  - Corretta la gestione del logger in [utils](./utils.py) per messaggi ed eventi descrittivi privi di IP.
  - Pulizia e ottimizzazione delle dipendenze in [requirements.txt](./requirements.txt).
- Versione 10.2.0 : Security & Controllo Accessi:
  - Implementato decoratore centralizzato `@richiede_autorizzazione` su tutti gli entry-point Telegram (comandi, tastiere inline, callback e messaggi di testo) con tolleranza formati ID (stringa/intero).
  - Protezione credenziali MySQL: rimozione del flag `-p` in chiaro da riga di comando per `mysqldump` e `mysql` in [backup](./backup.py), [backup_no_transfer](./backup_no_transfer.py) e [restore](./restore.py), adottando file `.cnf` temporaneo protetto (permessi 0600) via [utils](./utils.py).
  - Hardening SSH Paramiko in [main](./main.py): chiusura garantita della sessione SSH tramite blocco `finally: ssh.close()` per prevenire leak di socket e caricamento chiavi note di sistema (`known_hosts`).
  - Auto-eliminazione immediata dei messaggi Telegram contenenti password inserite durante la procedura di System Advance.
  - Introdotto [config.example.py](./config.example.py) come template tracciato di riferimento e aggiornato [.gitignore](./.gitignore) per la protezione di credenziali, file temporanei e stati locali.
- Versione 10.3.0 : Database MySQL Connection Pooling & Async Engine:
  - Introdotto connection pool MySQL (`MySQLConnectionPool`) e context manager `get_db_cursor` per garantire la chiusura sicura di connessioni e cursori anche in presenza di errori ed eliminare il connection leak.
  - Ottimizzato il monitoraggio evitando query MySQL ridondanti per ciascun ping su nodi già valutati.
  - Allineato il ciclo asincrono agli standard `python-telegram-bot` v20+ integrando il task `avvio_monitoraggio` tramite l'hook nativo `post_init`, eliminando deprecazioni di `asyncio.get_event_loop()`.
  - Ridotto il timer di retention messaggi da 7 giorni a massimo 48 ore in [utils](./utils.py) in conformità con i limiti rigidi delle API Telegram, eliminando l'accumulo di coroutine in memoria.
  - Riorganizzati i `callback_data` delle tastiere inline sotto i 64 byte con delimitatore non ambiguo `:` per prevenire collisioni con underscore nei nomi e aggiunto il gestore di annullamento per la modifica dispositivo.
  - Eliminati handler callback non raggiungibili (codice morto), soppresse le doppie notifiche identiche all'amministratore e corretto il testo di conteggio nel report giornaliero.
- Versione 10.4.0 : Alta Disponibilità, Failover & Systemd:
  - Standardizzato il nome del servizio systemd in `networkallarm.service` (lowercase) con supporto case-insensitive e retrocompatibilità per `NetworkAllarm.service` in [setup](./setup.py), [failover-monitor](./failover-monitor.py) e [config](./config.example.py).
  - Generazione automatica in [setup](./setup.py) delle regole `sudoers` (`/etc/sudoers.d/networkallarm`) per consentire a [failover-monitor](./failover-monitor.py) l'avvio, l'arresto e il controllo del servizio senza richiesta di password.
  - Introdotta soglia di tolleranza e debounce (retry threshold configurabile) in [failover-monitor](./failover-monitor.py) per prevenire flapping, falsi allarmi e split-brain causati da jitter o micro-interruzioni di rete.
  - Health check dinamico su `/health` in [main](./main.py): verifica dello stato effettivo della connessione MySQL e del battito cardiaco del loop di monitoraggio, restituendo HTTP 503 Service Unavailable in caso di stallo o degrado.
  - [Update_Manager](./update_manager.py) nativo Git: migrazione da download HTTP di singoli file a operazioni native `git fetch`, `git pull` e checkout del branch con merge automatico e preservazione della configurazione locale.
- Versione 10.5.0 : Igiene Repository & Documentazione:
  - Pulizia completa dei file AppleDouble (`._*`) generati da macOS, eliminando gli avvisi di indici non monotonici nel repository Git.
  - Consolidamento ed estensione di [.gitignore](./.gitignore) con esclusione strutturata di backup (`*.bak`, `*.backup`), dump SQL (`*.sql`), archivi (`*.tar`), file di stato e log.
  - Redazione completa delle linee guida per i contributori in [CONTRIBUTING.md](./CONTRIBUTING.md) (workflow branch, convenzioni di commit semantiche, standard di codice, procedure di testing e gestione configurazioni sicure).
  - Allineamento e sincronizzazione esaustiva di [CHANGELOG.md](./CHANGELOG.md) per tutte le versioni 9 e 10.
- Versione 10.6.0 : Pulizia e Consolidamento Repository:
  - Eliminazione del file improprio `log/__init__.py` da Git, sostituito dalla convenzione standard `log/.gitkeep` per prevenire conflitti durante i cambi di branch e collisioni di namespace con la libreria standard `logging`.
  - Rimozione di screenshot e asset grafici obsoleti non referenziati in `img/` per oltre 1.2 MB di spazio risparmiato.
  - Consolidamento di `backup_no_transfer.py` all'interno di [backup](./backup.py): supporto unificato per backup locale e remoto tramite flag CLI (`--local` / `--no-transfer`) o rilevamento configurazione `BACKUP_REMOTE_HOST`.
  - Modernizzazione e blindatura di [archive_log](./archive_log.py): scansione dinamica di tutte le cartelle mensili passate, percorsi assoluti da configurazione centralizzata, notifica Telegram consolidata e scrittura sincrona dei log con flush della coda.
  - Rifattorizzazione di [restore](./restore.py): incapsulamento dell'interfaccia interattiva nel blocco `if __name__ == '__main__'`, eliminando l'esecuzione immediata di codice al momento dell'import.
  - Aggiornamento della lista `TRACKED_FILES` in [Update_Manager](./update_manager.py) rimuovendo i riferimenti a script duplicati o configurazioni private locali.
- Versione 10.6.1 : Tolleranza Rete & Monitoraggio Ping Multi-Pacchetto:
  - Incrementato il ping ICMP da 1 a 3 pacchetti (`-c 3`) con timeout esplicito (`-W 1`) in [main](./main.py), eliminando i falsi positivi di disconnessione causati da risveglio schede di rete (EEE / Low Power Idle) e risparmio energetico Wi-Fi IoT (DTIM sleep su telecamere Tapo).
  - Parametrizzazione centralizzata in [config.example](./config.example.py) e [setup](./setup.py) tramite `PING_COUNT` e `PING_TIMEOUT`, con fallback predefinito a 3 pacchetti e 1 secondo.
  - Aggiunta protezione con timeout Python (`TimeoutExpired`) su `subprocess.check_output` per prevenire il blocco indefinito dei thread di monitoraggio.
- Versione 10.6.2 : Automazione Verifica Requisiti in Update Manager:
  - Implementata la verifica automatica e non interattiva delle dipendenze da `requirements.txt` in [Update_Manager](./update_manager.py) tramite `importlib.metadata`.
  - Se tutti i requisiti sono già soddisfatti, l'aggiornamento procede direttamente senza richiedere conferme all'utente e senza invocare inutilmente `pip install`.
  - In caso di dipendenze mancanti o non conformi, l'installazione viene eseguita in automatico segnalando i singoli pacchetti aggiornati.
- Versione 10.6.3 : Resilienza all'Avvio, Systemd Network-Online & Fallback Sicuri:
  - Introdotto ciclo di retry automatico (5 tentativi distanziati di 3 secondi) sulla connessione iniziale MySQL in [main](./main.py), prevenendo crash istantanei al boot del sistema.
  - Spostata l'inizializzazione del database e l'avvio del server HTTP di health check dentro la funzione `main()`, azzerando gli effetti collaterali all'importazione del modulo.
  - Adozione sistematica di fallback con `getattr(config, ...)` per tutte le variabili opzionali (`DB_HOST`, `MAX_WORKERS`, `HEALTH_SERVER_PORT`, `NODE_ALIASES`), garantendo piena retrocompatibilità con qualsiasi versione di `config.py`.
  - Configurazione avanzata dei servizi systemd in [setup](./setup.py) con `Wants=network-online.target` e `After=network-online.target`, garantendo che l'avvio avvenga solo dopo l'assegnazione dell'indirizzo IP.
  - Aggiornamento continuo dell'heartbeat del monitoraggio durante la scansione dei singoli dispositivi per evitare falsi positivi 503 dell'health check.
  - Aggiunta schermata di riepilogo con pausa interattiva al termine dell'aggiornamento Git in [Update_Manager](./update_manager.py).
- Versione 10.7.0 : Monitoraggio Isteresi Anti-Flapping & Loop Non Bloccante:
  - Riprogettato completamente il motore di monitoraggio in [main](./main.py) con architettura ad accumulatore di stato a cicli progressivi (stile Nagios/Zabbix), eliminando i blocchi sequenziali (`await asyncio.sleep(30)`) durante i retry.
  - Introdotta la soglia di isteresi configurabile `OFFLINE_THRESHOLD = 5`: un dispositivo viene dichiarato perso solo dopo 5 controlli consecutivi falliti, eliminando i falsi allarmi dovuti a jitter radio Wi-Fi o risparmio energetico.
  - Introdotta la soglia di stabilità `ONLINE_THRESHOLD = 3`: un dispositivo disconnesso viene notificato come ripristinato solo dopo 3 controlli positivi consecutivi, azzerando le notifiche rimbalzanti (effetto *flapping*).
  - Parametrizzazione da `config.py` con fallback sicuri per `CHECK_INTERVAL` (default 30s), `OFFLINE_THRESHOLD` (default 5), `ONLINE_THRESHOLD` (default 3) e `TEMPO_NOTIFICA_DISPOSITIVO` (default 1800s).
  - Allineamento dei modelli in [config.example](./config.example.py) e [setup](./setup.py).
  - Rafforzamento dell'allarme critico "Tutti i dispositivi sono OFFLINE" subordinato alla conferma consolidata di tutti gli host monitorati.
- Versione 10.7.1 : Consolidamento Pre-Fase 11 (Bugfix a 3 Livelli):
  - **Livello 1 (Flusso & Crash):** Dichiarate globali le variabili di manutenzione e report in `main()` in [main](./main.py); aggiunto flush sincrono della coda log in [notify_switch](./notify_switch.py); vincolata la notifica di failover all'effettivo codice di uscita del comando systemctl in [failover-monitor](./failover-monitor.py); normalizzati i percorsi di progetto in [backup](./backup.py) e [restore](./restore.py).
  - **Livello 2 (Risorse & DB):** Introdotto singleton per l'istanza `Bot` in [utils](./utils.py); resa facoltativa (opt-in `AUTO_DELETE_MESSAGES`) la cancellazione messaggi Telegram evitando accumulo di coroutine dormienti; aggiunta clausola `ORDER BY ID` in `renumber_ids()` per prevenire collisioni di chiave primaria; rimozione automatica del file SQL estratto al termine di [restore](./restore.py).
  - **Livello 3 (Configurazione & Hostname):** Rimossi import diretti rigidi in [main](./main.py); sincronizzato l'heartbeat di health check con `CHECK_INTERVAL`; esteso [update_manager](./update_manager.py) per rilevare e riavviare anche `failover-monitor.service` sui nodi secondari; introdotto supporto per hostname FQDN (RFC 1123) ed esteso il campo database `IP VARCHAR(255)`.
- Versione 11.0.0-beta1 : Fase 11 - Sicurezza Pulsanti, Modalità Invisibile e Perfezionamento Timer:
  - **Pulsanti Inline a Scadenza (5 minuti):** Implementato controllo temporale stateless basato sul timestamp `query.message.date` del messaggio Telegram. I pulsanti con anzianità superiore a 300 secondi (5 minuti) vengono automaticamente disattivati (`reply_markup=None`) e mostrano un avviso nativo all'utente ("⚠️ Questo pulsante è scaduto"), prevenendo esecuzioni accidentali o comandi fantasma su messaggi obsoleti.
  - **Modalità Invisibile per Dispositivo:** Aggiunta colonna `Invisibile BOOLEAN DEFAULT FALSE` nella tabella `monitor` e interfaccia dedicata in *Gestione Dispositivo*. I dispositivi contrassegnati come invisibili vengono esclusi dal ping periodico, non generano allerte di disconnessione e non impediscono il trigger dell'allarme critico generale *"Tutti i dispositivi sono OFFLINE"* durante i blackout (risolvendo il caso dei nodi secondari o apparati alimentati sotto UPS). Restano al contempo pienamente interrogabili e gestibili dal menu `🖥️ System Advance`.
  - **Perfezionamento Timer Manutenzione:** Introdotta la funzione `format_tempo_residuo` con conteggio accurato di minuti e secondi residui e indicazione esplicita dell'orario di fine prevista (`fine ore HH:MM:SS`). Timer integrato dinamicamente nel messaggio di benvenuto `/start`, nel menu di manutenzione globale, nel sottomenu di manutenzione temporanea, nella gestione manutenzione dispositivi e nella verifica dello stato connessioni.
  - **Allineamento Setup & Schema:** Aggiornato lo script di installazione [setup.py](./setup.py) con la creazione del campo `Invisibile` e la migrazione automatica sicura delle tabelle preesistenti.
- Versione 11.0.0-beta2 : UI Griglia Modalità Invisibile & Navigazione Fluida:
  - **Griglia a 3 Colonne per Modalità Invisibile:** Riorganizzato il menu di selezione dispositivi in una tastiera inline compatta su 3 colonne, visualizzando chiaramente l'icona di stato (`👻` per Invisibile, `👁️` per Monitorato) accanto al nome di ciascun host.
  - **Navigazione In-Place & Ritorno Rapido:** Aggiunto il pulsante `⬅️ Gestione Dispositivo` alla base della griglia e implementato l'aggiornamento dinamico in-place dei messaggi Telegram (`edit_message_text`), consentendo di alternare lo stato o tornare a gestione dispositivo senza inviare messaggi ridondanti in chat.
- Versione 11.0.0-beta3 : Ottimizzazione Mobile Ergonomica, Griglia a 2 Colonne & Zero-Clutter:
  - **Griglia a 2 Colonne Anti-Troncamento:** La griglia dei dispositivi in Modalità Invisibile passa da 3 a 2 colonne, raddoppiando lo spazio orizzontale su schermi smartphone ed eliminando i tagli con puntini di sospensione (`...`), rendendo leggibili per intero anche host con nomi lunghi o simili (es. telecamere multiple, server dedicati).
  - **Feedback Nativo Toast Telegram (Zero-Clutter):** Eliminato l'invio di messaggi di testo separati sotto la tastiera al cambio stato di un dispositivo; l'azione ora mostra una notifica toast nativa Telegram in alto sullo schermo (`👻 {nome} impostato su Invisibile`), aggiornando all'istante l'icona del pulsante sul posto senza far scorrere la chat.
  - **Layout Bilanciato 2x2 per Gestione Dispositivo:** Riorganizzato il menu principale `Gestione Dispositivo` in una matrice simmetrica 2x2 (`[➕ Aggiungi] [✏️ Modifica]` / `[🗑️ Cancella] [👻 Modalità Invisibile]`) con target di tocco più ampi ed ergonomici.
  - **Supporto Parse Mode in Utils:** Esteso `invia_messaggio` e `invia_messaggi_divisi` in [utils](./utils.py) con il parametro opzionale `parse_mode` per supportare formattazione avanzata HTML/Markdown.
- Versione 11.0.0-beta4 : Clean Dashboard Chat Privata (<comando>/<azione>) & Wizard Puliti:
  - **Clean Dashboard Chat Privata (`<comando>` / `<azione>`):** Nella chat privata con il bot viene mantenuto rigidamente lo stato pulito con una sola coppia attiva: l'ultimo messaggio inviato dall'utente (`<comando>`) e la risposta/menu del bot (`<azione>`). All'invio di un nuovo comando da tastiera (`button_handler`), tutti i comandi, risposte e menu precedenti vengono automaticamente cancellati tramite Telegram Bot API (`delete_message`).
  - **Wizard Puliti Multi-Step (Option 1):** Nei processi di input interattivi (Aggiungi Dispositivo, Modifica Dispositivo, autenticazione e credenziali SSH in System Advance), tutti i messaggi di prompt del bot e le risposte digitate dall'utente vengono categorizzati come temporanei ed eliminati al termine del flusso, lasciando in chat unicamente il messaggio finale di conferma/esito come singola `<azione>`.
  - **Isolamento & Protezione Assoluta del Canale di Notifica (`config.chat_id`):** I meccanismi di pulizia si applicano in modo rigoroso e selettivo solo alle chat private 1-to-1 (`chat.type == "private"` o `chat_id != config.chat_id`). Tutti gli allarmi critici di rete (*"🚨 ATTENZIONE: Tutti i dispositivi sono OFFLINE!"*), le notifiche di disconnessione/ripristino dei singoli host, gli eventi di failover e i log giornalieri inviati al canale dedicato non vengono mai cancellati né alterati.
  - **Navigazione & Modifica In-Place Consolidata:** Tutti i sottomenu inline (Manutenzione Globale, Manutenzione Temporanea, Gestione Dispositivo, Selezione Modifica e Conferma Rimozione) aggiornano il messaggio in-place (`edit_message_text`), prevenendo lo scorrimento e la moltiplicazione dei messaggi durante l'interazione.
  - **Tracking Multi-Messaggio in Utils:** Estesa la funzione `invia_messaggi_divisi` in [utils](./utils.py) per restituire la lista completa dei `message_id` generati, consentendo la rimozione atomica anche di log e report multi-bolla.
- Versione 11.0.0-beta5 : Risoluzione Scomparsa Tastiera Persistente & Anchor Message Pattern:
  - **Permanenza Assoluta della Tastiera (`is_persistent=True`):** Configurato esplicitamente il parametro `is_persistent=True` in `get_custom_keyboard()` (`ReplyKeyboardMarkup`), richiedendo al client Telegram (iOS, Swiftgram, Android) di non collassare né nascondere mai la tastiera inferiore dopo la pressione di un pulsante.
  - **Anchor Message Pattern:** L'intestazione di benvenuto/stato iniziale inviata da `/start` o dal primo comando viene memorizzata come `anchor_id`. La pulizia automatica `pulisci_interazione_precedente` elimina rigorosamente la coppia `<comando>` / `<azione>` precedente preservando l'ancora del messaggio che mantiene agganciata la `ReplyKeyboardMarkup` al client. In caso di comando inviato a freddo o dopo un riavvio, il bot genera e fissa automaticamente il mini-anchor header prima di servire il comando.
  - **Iniezione Automatica Tastiera su Azioni di Testo:** Esteso `invia_messaggio_ui` per applicare automaticamente `get_custom_keyboard()` a tutti i messaggi permanenti privi di inline markup nella chat privata (`📈 Stato Connessioni`, conferme wizard, notifiche dirette).
  - **Supporto Markup su Messaggi Divisi:** Aggiornato `invia_messaggi_divisi` per consentire l'allegato della tastiera personalizzata sull'ultima porzione di testo dei log giornalieri suddivisi (`invia_log_corrente`).
- Versione 11.0.0-beta6 : Tastiera Dinamica a Livelli & Sottomenu Persistenti:
  - **Tastiera Dinamica a Livelli (Hierarchical Reply Keyboard):** Risolto definitivamente il problema della scomparsa della tastiera nei sottomenu. Ogni sottomenu del bot dispone ora di una tastiera personalizzata dedicata in basso (`ReplyKeyboardMarkup` con `is_persistent=True`):
    - *Gestione Dispositivo:* `[➕ Aggiungi Dispositivo]` `[✏️ Modifica Dispositivo]` / `[🗑️ Cancella Dispositivo]` `[👻 Modalità Invisibile]` / `[⬅️ Menu Principale]`.
    - *Manutenzione Globale:* `[✅ Attiva (ON)]` `[❌ Disattiva (OFF)]` / `[🔧 Manutenzione Dispositivo]` / `[⬅️ Menu Principale]`.
    - *Manutenzione Temporanea:* `[⏱️ 30 Minuti]` `[⏱️ 1 Ora]` `[⏱️ 2 Ore]` / `[⬅️ Menu Principale]`.
    - *Navigazione Sub-Elenchi & Modalità Invisibile:* tastiera fissa con `[⬅️ Gestione Dispositivo]` (o `[⬅️ Torna a Manutenzione]`) e `[⬅️ Menu Principale]`, mantenendo la griglia inline per commutazioni veloci con notifiche toast senza alcuna perdita della tastiera inferiore.
    - *Wizard di Input:* tastiera dedicata con pulsante rapido `[❌ Annulla]` per interrompere e ripulire immediatamente qualsiasi procedura interattiva.
  - **Routing Centralizzato & Navigazione Fluida:** Esteso il router `button_handler` e aggiornato il filtro regex del `MessageHandler` per intercettare nativamente tutti i comandi di sottomenu, garantendo transizioni immediate, pulizia automatica `<comando>`/`<azione>` e ripristino istantaneo del menu principale.
- Versione 11.0.0-beta7 : Ottimizzazione Codebase, Deduplicazione & Rimozione Dead Code:
  - **Eliminazione Dead Code:** Rimosse le funzioni inutilizzate `aggiorna_dispositivo_manutenzione`, `aggiorna_nome_dispositivo`, la funzione legacy non invocata `modifica_messaggio` in [utils](./utils.py) e il vecchio menu inline obsoleto `get_keyboard()`.
  - **Pulizia Handler & Ramificazioni Irraggiungibili:** Eliminato il ramo non raggiungibile `elimina_dispositivo` in `gestisci_azione` e rimossi gli import non utilizzati in [main](./main.py) (`modifica_messaggio`, `cancella_messaggio_dopo_delay`).
  - **Deduplicazione Log & Elaborazione Centralizzata:** Introdotta la funzione `formatta_contenuto_log` che unifica l'elaborazione, il filtraggio regex e il conteggio degli avvii tra `invia_log_corrente` e `invia_contenuto_file`, eliminando oltre 60 righe di codice duplicato e adottando `get_current_log_path()` per il calcolo sicuro del path di log.
  - **Centralizzazione Risoluzione Nodo:** Spostata la logica di risoluzione hostname/alias `get_nodo_corrente()` all'interno di [utils](./utils.py), riutilizzata in modo coerente sia in [main](./main.py) che in [notify_switch](./notify_switch.py).
  - **Unificazione Logica Manutenzione:** Semplificata la terminazione della manutenzione globale unificando `termina_manutenzione_logic` e `termina_manutenzione` ed eliminando il wrapper ridondante; reindirizzato `/menu` direttamente a `start()` per presentare la nuova interfaccia a livelli della v11.
- Versione 11.0.0-beta8 : Dicitura Aggiornamento Dettagliata & Tracciamento nei Log:
  - **Dicitura Aggiornamento Estesa con Versione:** Aggiornata la notifica post-aggiornamento inviata da [main](./main.py) al canale Telegram da `Aggiornamento su Nodo <nodo>` al formato esteso `Aggiornamento su Nodo <nodo> - Versione <versione>`, fornendo visibilità immediata della release attivata.
  - **Tracciamento Integrale nel File di Log:** La stringa completa viene registrata contestualmente con `scrivi_log()`, permettendo nei log fisici giornalieri e nei report aggregati di identificare con esattezza orario e versione del rilascio su ciascun nodo.
  - **Logging Rilevazione Nuove Versioni:** Integrata la scrittura a log (`scrivi_log`) anche durante la scansione periodica del monitoraggio quando viene rilevata una nuova release remota disponibile.
- Versione 11.0.0-beta9 : Architettura Datacenter & Topologia Gerarchica a 2 Livelli (Padre-Figlio):
  - **Topologia Gerarchica Padre-Figlio (`parent_ip`):** Introdotta la gestione delle relazioni gerarchiche tra host (Datacenter / Hypervisor come Proxmox / ESXi) e sotto-dispositivi (VM / Container LXC / Docker) tramite la colonna `parent_ip` nel database MySQL. Piena retrocompatibilità per installazioni esistenti (`parent_ip = NULL`).
  - **Silenziamento Sotto-Dispositivi su Guasto Padre:** Se un host padre va offline, tutti i suoi sotto-dispositivi vengono automaticamente silenziati, azzerando i contatori di fallimento e prevenendo alluvioni di notifiche (*alert storm*). Il messaggio di offline del padre segnala esplicitamente il numero di sotto-dispositivi silenziati.
  - **Grace Period (Boot Delay) al Ripristino:** Quando un padre torna online, viene concesso un buffer di tolleranza configurabile (`PARENT_RECOVERY_GRACE_PERIOD`, default 180s) per consentire alle VM di completare il boot senza generare falsi allarmi di disconnessione.
  - **Manutenzione Ereditaria Dinamica:** I sotto-dispositivi ereditano automaticamente lo stato di manutenzione dell'host padre senza alterare il proprio flag nel DB, preservando la totale autonomia delle singole macchine.
  - **UI Dinamica Telegram & Gestione Scheda Host:** Introdotta la scheda di gestione host in `Modifica Dispositivo` con pulsanti contestuali per `🔗 Associa a Padre`, `🔓 Dissocia da Padre` e `🔄 Cambia Padre`, aggiornati in-place in tempo reale.
  - **Rendering ad Albero in Stato Connessioni:** La schermata `📈 Stato Connessioni` visualizza la struttura ad albero indentata con icone differenziate (🏢 Host Padre, 💻 VM, 📦 Container, 🖥️ Stand-alone).
- Versione 11.0.0-beta10 : Restyling Stato Connessioni (Albero a 2 Righe, Riepilogo & Sezione Invisibili):
  - **Intestazione Riepilogativa Dinamica:** Aggiunta in testa a `📈 Stato Connessioni` (`formatta_stato_connessioni` in [main](./main.py)) una barra di riepilogo con contatori istantanei (`🟢 Online`, `🔴 Offline`, `🔧 Manut.`, `👻 Invisibili`).
  - **Albero a 2 Righe con Indentazione Tipografica (`em-space`):** Riprogettato il rendering gerarchico su due righe per host (Riga 1: Nome + Badge stato `🟢`/`🔴`/`🔧`/`👻`; Riga 2: IP cliccabile in `<code>` + eventuali dettagli/timer manutenzione o ereditarietà), eliminando i problemi di compressione spazi e a-capo su schermi mobile.
  - **Separazione Ordinata & Sezione Invisibili in Fondo:** Ordinamento pulito in blocchi separati (prima gli Host Padre con relativi figli, poi gli Host Autonomi attivi e infine la sezione dedicata `👻 Modalità Invisibile` per gli host autonomi invisibili), con escaping HTML sicuro sui nomi dei dispositivi.
- Versione 11.0.0-beta11 : Pulsanti Dinamici Singoli ON/OFF per Manutenzione Globale & Dispositivo:
  - **Pulsante Unico Dinamico su Tastiera Manutenzione Globale:** Sostituiti i due pulsanti distinti `✅ Attiva (ON)` / `❌ Disattiva (OFF)` in `get_manutenzione_keyboard()` ([main](./main.py)) con un singolo pulsante contestuale orientato all'azione (`🟢 Attiva Manutenzione` quando spenta, `🔴 Disattiva Manutenzione` quando attiva), con gestione idempotente anti-desync in caso di scadenza timer o modifiche esterne e piena retrocompatibilità per tastiere precedenti.
  - **Scheda Inline Dinamica per Singolo Dispositivo (`build_device_maintenance_card`):** Unificati anche i pulsanti inline `Manutenzione ON` / `Manutenzione OFF` in un singolo pulsante dinamico (`🟢 Attiva Manutenzione` / `🔴 Disattiva Manutenzione`), con aggiornamento in-place della scheda, indicazione di eventuali timer o manutenzione ereditata dal Padre e notifiche toast native Telegram.
  - **Menu Principale Invariato:** Mantenuto fisso il pulsante `🔧 Manutenzione` nel menu principale per chiarezza di categorizzazione.
- Versione 11.0.0-beta12 : Pulizia Stringhe di Log per Backup, Ripristino e Archiviazione:
  - **Rimozione Suffisso Fittizio (`- Server (127.0.0.1)` / `- Cron (127.0.0.1)`):** Ripulite tutte le chiamate `scrivi_log` in [backup](./backup.py), [restore](./restore.py) e [archive_log](./archive_log.py) eliminando i vecchi parametri segnaposto `nome_dispositivo` e `indirizzo_ip`. Nei file di log e nei report giornalieri compaiono ora voci pulite come `HH:MM:SS - Backup completato`, `HH:MM:SS - Trasferimento completato`, `HH:MM:SS - Ripristino completato` e `HH:MM:SS - Archiviazione completata (...)`.
- Versione 11.0.0-beta13 : Avviso & Disattivazione Rapida Manutenzioni Singole Residue:
  - **Rilevazione Manutenzioni Singole alla Chiusura Globale (`build_active_single_maintenance_prompt`):** Alla disattivazione della manutenzione globale in [main](./main.py), se nel database sono ancora presenti dispositivi in manutenzione singola, il bot invia una scheda inline riepilogativa con l'elenco degli host coinvolti (incluso eventuale timer residuo e numero di sotto-dispositivi ereditati per gli Host Padre).
  - **Azioni Rapide In-Place (`clear_all_single_maint` / `keep_all_single_maint`):** Aggiunti i pulsanti inline contestuali **`🧹 Disattiva anche <Host>`** / **`🧹 Disattiva Tutte (N)`** (per ripristinare il monitoraggio su tutti i dispositivi residui con un solo tocco, aggiornando log, timer e canale di notifica) e **`👌 Lascia Attive`** (per mantenerli protetti e chiudere la scheda in-place con notifica toast).
- Versione 11.0.0-beta14 : Persistenza Sessione Chat Privata su Disco Condiviso (Restart & Failover):
  - **Persistenza `_chat_interactions` (`log/stato/chat_interactions.json`):** Salvati automaticamente su file condiviso gli ID dell'ultima interazione (`anchor_id`, `cmd_id`, `action_ids`, `temp_ids`) in [main](./main.py), con verifica preventiva dell'esistenza del file (`load_chat_interactions`), scrittura atomica sicura (`save_chat_interactions`) e tolleranza a file assenti o corrotti.
  - **Pulizia Continua dopo Restart, Update o Switch di Nodo:** Introdotta la sincronizzazione automatica `sync_chat_interactions_from_disk()` basata su `mtime`, garantendo che anche dopo un riavvio del servizio, un aggiornamento di versione o uno switch tra Nodo Primario e Nodo Secondario i messaggi precedenti vengano regolarmente cancellati dal bot al comando successivo.
  - **Aggiornamento `.gitignore`:** Esclusa esplicitamente la directory runtime `log/stato/` in [.gitignore](./.gitignore).
- Versione 11.0.0-beta15 : Griglia Uniforme a 2 Colonne per Tutti gli Elenchi Dispositivi:
  - **Helper Unificato `build_device_grid_keyboard`:** Uniformati tutti gli elenchi inline di selezione dispositivi in [main](./main.py) (`Manutenzione Dispositivo`, `System Advance`, `Modifica Dispositivo`, `Cancella Dispositivo`, `Modalità Invisibile` e `Associa a Padre`) su una griglia ergonomica a **2 colonne**, lasciando sempre il pulsante di ritorno al menu (`⬅️ ...`) in solitario sull'ultima riga a larghezza piena.
  - **Ritorno Rapido in `System Advance`:** Aggiunto il pulsante inline dedicato `⬅️ Menu Principale` (`callback_data='menu_principale'`) in fondo alla griglia di `System Advance`.
- Versione 11.0.0-beta16 : Consolidamento Pre-Release, Fix Blackout Padre-Figlio & Allineamento Setup:
  - **Fix Critico Allarme Blackout (`Tutti Offline`) con Topologia Padre-Figlio:** Corretto in [main](./main.py) il calcolo di `tutti_offline` affinché valuti solo i dispositivi effettivamente monitorati nel ciclo corrente (`monitorati_ips`), escludendo i sotto-dispositivi silenziati per caduta del padre o in manutenzione ereditata che altrimenti impedivano l'attivazione dell'allarme generale.
  - **Protezione Topologia Max 2 Livelli:** Impedita l'associazione di un dispositivo che è già Host Padre di altri sotto-dispositivi (sia lato UI in `modifica:` con indicazione `🏢 Ruolo: Host Padre (N sotto-dispositivi)`, sia lato handler in `associa_padre:` e `set_padre:`).
  - **Integrità `parent_ip` su Modifica IP Offline:** Propagato l'aggiornamento di `parent_ip` sui figli anche nel flusso `conferma_modifica:si`.
  - **Allineamento [setup](./setup.py), [config.example](./config.example.py) & Pulizia Import:** Aggiunti `parent_ip` nello schema iniziale di `setup.py` e `PARENT_RECOVERY_GRACE_PERIOD = 180` nei template di configurazione; rimossi gli import residui inutilizzati da [main](./main.py), [notify_switch](./notify_switch.py) e [archive_log](./archive_log.py).
- Versione 11.0.0-beta17 : Auto-Start Dashboard all'Avvio del Servizio (Restart, Post-Update & Failover):
  - **Refresh Automatico `/start` all'Avvio (`invia_start_automatico`):** All'avvio del servizio (`post_init` in [main](./main.py)), che comprende restart manuali, aggiornamenti di versione e switch di nodo in failover, il bot sincronizza `chat_interactions.json`, elimina la vecchia interazione e il vecchio anchor `/start` nelle chat private autorizzate e invia silenziosamente (`disable_notification=True`) il nuovo messaggio di `/start` aggiornato con nodo attivo, nuova versione, stato manutenzione e tastiera persistente.
  - **Estrazione `build_start_message`:** Unificata la generazione del testo di benvenuto/stato tra comando manuale `/start` e refresh automatico di avvio, garantendo protezione assoluta del canale di notifica (`config.chat_id`).
