import subprocess
import asyncio
import time
import os
import sys
from functools import wraps
from contextlib import contextmanager
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
import pytz
import config
import mysql.connector
from mysql.connector import pooling
from utils import scrivi_log, invia_messaggio, invia_messaggi_divisi, get_current_log_path, check_new_release, invia_messaggio_sync, get_nodo_corrente
import ipaddress
import paramiko
import re
import html
import json
import logging
from concurrent.futures import ThreadPoolExecutor

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

version = "11.0.0-beta17"

# Timestamp per health check dinamico del loop di monitoraggio
last_monitor_heartbeat = time.time()
_health_startup_time = time.time()

cartella_log_base = getattr(config, 'cartella_log_base', 'log')
credenziali = getattr(config, 'credenziali', {})
DB_HOST = getattr(config, 'DB_HOST', 'localhost')
DB_NAME = getattr(config, 'DB_NAME', 'NetworkAllarm')
DB_USER = getattr(config, 'DB_USER', 'root')
DB_PASSWORD = getattr(config, 'DB_PASSWORD', '')

# Executor per task bloccanti
executor = ThreadPoolExecutor(max_workers=getattr(config, 'MAX_WORKERS', 10))

def create_database_if_not_exists(max_retries=5, retry_delay=3):
    # Connessione iniziale al server MySQL con retry per tolleranza all'avvio concorrente/boot
    for attempt in range(1, max_retries + 1):
        try:
            cnx = mysql.connector.connect(
                user=DB_USER,
                password=DB_PASSWORD,
                host=DB_HOST
            )
            try:
                cursor = cnx.cursor()
                try:
                    cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}`")
                    print(f"Database {DB_NAME} creato o esistente.")
                    return
                finally:
                    cursor.close()
            finally:
                cnx.close()
        except mysql.connector.Error as err:
            print(f"Tentativo {attempt}/{max_retries} - Connessione MySQL a {DB_HOST}: {err}")
            if attempt < max_retries:
                time.sleep(retry_delay)
            else:
                print(f"Errore critico: impossibile connettersi al server MySQL dopo {max_retries} tentativi.")
                sys.exit(1)

# Connection Pool MySQL
_db_pool = None

def get_db_pool():
    global _db_pool
    if _db_pool is None:
        _db_pool = pooling.MySQLConnectionPool(
            pool_name="networkallarm_pool",
            pool_size=getattr(config, 'MAX_WORKERS', 10),
            pool_reset_session=True,
            user=DB_USER,
            password=DB_PASSWORD,
            host=DB_HOST,
            database=DB_NAME
        )
    return _db_pool

@contextmanager
def get_db_connection():
    pool = get_db_pool()
    cnx = pool.get_connection()
    try:
        yield cnx
    finally:
        cnx.close()

@contextmanager
def get_db_cursor(commit=False):
    with get_db_connection() as cnx:
        cursor = cnx.cursor()
        try:
            yield cursor
            if commit:
                cnx.commit()
        finally:
            cursor.close()

def check_system_health():
    """
    Verifica dinamica dello stato di salute del sistema:
    1. Raggiungibilità del database MySQL (SELECT 1 tramite connection pool)
    2. Vitalità del loop di monitoraggio (heartbeat recente)
    Ritorna: (is_healthy: bool, details: dict)
    """
    db_ok = False
    db_error = None
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
            db_ok = True
    except Exception as e:
        db_error = str(e)

    monitor_ok = False
    now = time.time()
    time_since_heartbeat = now - last_monitor_heartbeat
    time_since_startup = now - _health_startup_time
    # Finestra di tolleranza: 3 volte l'intervallo di controllo (minimo 180s)
    check_interval = getattr(config, 'CHECK_INTERVAL', getattr(config, 'intervallo_controllo', 30))
    max_stall = max(check_interval * 3, 180)

    # Durante i primi 120 secondi dall'avvio diamo un grace period al loop di inizializzazione
    if time_since_startup < 120 or time_since_heartbeat <= max_stall:
        monitor_ok = True

    is_healthy = db_ok and monitor_ok
    details = {
        "status": "OK" if is_healthy else "UNHEALTHY",
        "version": version,
        "node": get_nodo_corrente(),
        "database": "connected" if db_ok else f"error: {db_error}",
        "monitoring": "active" if monitor_ok else f"stalled ({int(time_since_heartbeat)}s ago)",
        "timestamp": datetime.now().isoformat()
    }
    return is_healthy, details

class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/health':
            try:
                is_healthy, details = check_system_health()
                status_code = 200 if is_healthy else 503
                body = json.dumps(details).encode('utf-8')
                self.send_response(status_code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self.send_response(500)
                self.send_header('Content-Type', 'application/json')
                self.end_headers()
                self.wfile.write(b'{"status": "ERROR"}')
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        # Silenzia il log degli health check periodici per non inquinare la console/journal
        pass

def start_health_server():
    port = getattr(config, 'HEALTH_SERVER_PORT', 8081)
    try:
        server = HTTPServer(('0.0.0.0', port), HealthHandler)
        server.serve_forever()
    except Exception as e:
        print(f"Errore avvio server health check su porta {port}: {e}")

def get_device_name_by_ip(ip):
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT Nome FROM monitor WHERE IP = %s", (ip,))
            row = cursor.fetchone()
            return row[0] if row else ip
    except Exception:
        return ip

def get_device_parent_ip(ip):
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT parent_ip FROM monitor WHERE IP = %s", (ip,))
            row = cursor.fetchone()
            return row[0] if row and row[0] else None
    except Exception:
        return None

def get_device_children(parent_ip):
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT Nome, IP FROM monitor WHERE parent_ip = %s", (parent_ip,))
            return cursor.fetchall()
    except Exception:
        return []

def import_addresses(cursor):
    # Importa gli indirizzi dalla lista indirizzi_ping nella tabella monitor.
    # Se un record esiste già, aggiorna il nome e l'indirizzo IP.
    indirizzi_ping = getattr(config, 'indirizzi_ping', [])
    for indirizzo in indirizzi_ping:
        try:
            query = """
            INSERT INTO monitor (Nome, IP) 
            VALUES (%s, %s) 
            ON DUPLICATE KEY UPDATE Nome = VALUES(Nome), IP = VALUES(IP)
            """
            cursor.execute(query, (indirizzo['nome'], indirizzo['indirizzo']))
        except mysql.connector.Error as err:
            print(f"Errore nell'inserimento dell'indirizzo {indirizzo['nome']} ({indirizzo['indirizzo']}): {err}")

def renumber_ids(cursor):
    # Rinumerare gli ID della tabella monitor per renderli sequenziali in modo sicuro
    try:
        cursor.execute("SELECT COUNT(*) FROM monitor")
        count = cursor.fetchone()[0]
        if count == 0:
            cursor.execute("ALTER TABLE monitor AUTO_INCREMENT = 1;")
            return
        cursor.execute("SET @count = 0;")
        cursor.execute("UPDATE monitor SET ID = (@count:= @count + 1) ORDER BY ID;")
        cursor.execute("ALTER TABLE monitor AUTO_INCREMENT = 1;")
        print("ID rinumerati con successo.")
    except mysql.connector.Error as err:
        print(f"Avviso durante la rinumerazione degli ID: {err}")

def create_database_and_table():
    # Crea la tabella monitor all'interno del database NetworkAllarm.
    try:
        create_database_if_not_exists()

        with get_db_cursor(commit=True) as cursor:
            create_table_query = '''
            CREATE TABLE IF NOT EXISTS monitor (
                ID INT AUTO_INCREMENT PRIMARY KEY,
                Nome VARCHAR(255) NOT NULL,
                IP VARCHAR(255) NOT NULL UNIQUE,
                Maintenence BOOLEAN DEFAULT FALSE,
                Invisibile BOOLEAN DEFAULT FALSE,
                parent_ip VARCHAR(255) NULL DEFAULT NULL
            ) AUTO_INCREMENT=1;
            '''
            cursor.execute(create_table_query)
            try:
                cursor.execute("ALTER TABLE monitor MODIFY COLUMN IP VARCHAR(255) NOT NULL UNIQUE;")
            except Exception:
                pass
            try:
                cursor.execute("ALTER TABLE monitor ADD COLUMN Invisibile BOOLEAN DEFAULT FALSE;")
            except Exception:
                pass
            try:
                cursor.execute("ALTER TABLE monitor ADD COLUMN parent_ip VARCHAR(255) NULL DEFAULT NULL;")
            except Exception:
                pass
            import_addresses(cursor)
            renumber_ids(cursor)
            print("Database e tabella monitor pronti all'uso.")

    except mysql.connector.Error as err:
        print(f"Errore durante l'operazione sul database: {err}")

# Variabile globale per lo stato dell'allarme
allarme_attivo = False

# Definizione cartella per i file di stato (condivisa tramite cartella log)
cartella_stato_condivisa = os.path.join(cartella_log_base, "stato")

LAST_LOG_DATE_FILE = os.path.join(cartella_stato_condivisa, "last_daily_log_date.txt")

def save_last_log_date(date_obj):
    try:
        os.makedirs(os.path.dirname(LAST_LOG_DATE_FILE), exist_ok=True)
        with open(LAST_LOG_DATE_FILE, "w") as f:
            f.write(date_obj.strftime('%Y-%m-%d'))
    except Exception as e:
        print(f"Errore salvataggio data ultimo log: {e}")

def load_last_log_date():
    try:
        os.makedirs(os.path.dirname(LAST_LOG_DATE_FILE), exist_ok=True)
        if not os.path.exists(LAST_LOG_DATE_FILE):
            return None
        with open(LAST_LOG_DATE_FILE, "r") as f:
            content = f.read().strip()
            return datetime.strptime(content, '%Y-%m-%d').date() if content else None
    except Exception as e:
        print(f"Errore caricamento data ultimo log: {e}")
        return None

# Variabile per tracciare l'ultimo cambio giorno (inizializzata da file o alla data corrente)
saved_date = load_last_log_date()
if saved_date:
    ultimo_cambio_giorno = saved_date
    print(f"Data ultimo log caricata da file: {ultimo_cambio_giorno}")
else:
    ultimo_cambio_giorno = datetime.now(pytz.timezone('Europe/Rome')).date()
    save_last_log_date(ultimo_cambio_giorno)
    print(f"Data ultimo log inizializzata a oggi: {ultimo_cambio_giorno}")
# Variabile per la manutenzione temporanea
manutenzione_programmata_scadenza = None
dispositivi_manutenzione_scadenza = {} # { "IP": datetime }
manutenzione_reason = None
MAINTENANCE_DATA_FILE = os.path.join(cartella_stato_condivisa, "maintenance_data.json")

def save_maintenance_data(global_expiry=None, individual_expiries=None, clear_global=False, global_manual=None, reason=None):
    try:
        os.makedirs(os.path.dirname(MAINTENANCE_DATA_FILE), exist_ok=True)

        # Carica dati esistenti per non perderli
        current_data = {}
        if os.path.exists(MAINTENANCE_DATA_FILE):
            with open(MAINTENANCE_DATA_FILE, "r") as f:
                current_data = json.load(f)

        if clear_global:
            current_data["global_expiry"] = None
            current_data["global_manual"] = False
            current_data["reason"] = None
        else:
            if global_expiry is not None:
                current_data["global_expiry"] = global_expiry.isoformat()
            if global_manual is not None:
                current_data["global_manual"] = global_manual
            if reason is not None:
                current_data["reason"] = reason

        if individual_expiries is not None:
            # Converti datetime in stringhe per JSON
            current_data["individual_expiries"] = {k: v.isoformat() if v else None for k, v in individual_expiries.items()}

        with open(MAINTENANCE_DATA_FILE, "w") as f:
            json.dump(current_data, f)
    except Exception as e:
        print(f"Errore salvataggio dati manutenzione: {e}")

def load_maintenance_data():
    try:
        if not os.path.exists(MAINTENANCE_DATA_FILE):
            return None, {}, False, None
        with open(MAINTENANCE_DATA_FILE, "r") as f:
            data = json.load(f)
            expiry_str = data.get("global_expiry")
            global_expiry = datetime.fromisoformat(expiry_str) if expiry_str else None
            global_manual = data.get("global_manual", False)
            reason = data.get("reason")

            individual_expiries_raw = data.get("individual_expiries", {})
            individual_expiries = {k: datetime.fromisoformat(v) if v else None for k, v in individual_expiries_raw.items()}

            return global_expiry, individual_expiries, global_manual, reason
    except Exception as e:
        print(f"Errore caricamento dati manutenzione: {e}")
        return None, {}, False, None

# Variabili globali aggiunte
modalita_manutenzione = False

def format_tempo_residuo(scadenza_dt):
    """
    Formatta in modo leggibile e preciso il tempo residuo fino alla scadenza della manutenzione.
    Ritorna stringhe come: 'rimangono 24m 15s (fine ore 18:45:00)' oppure 'rimangono 35s'.
    """
    if not scadenza_dt:
        return ""
    now = datetime.now()
    if now >= scadenza_dt:
        return "in fase di ripristino"
    diff = scadenza_dt - now
    secondi_totali = int(diff.total_seconds())
    minuti = secondi_totali // 60
    secondi = secondi_totali % 60
    orario_scadenza = scadenza_dt.strftime("%H:%M:%S")

    if minuti > 0:
        tempo_str = f"{minuti}m {secondi:02d}s"
    else:
        tempo_str = f"{secondi}s"

    return f"rimangono {tempo_str} (fine ore {orario_scadenza})"

# Gestione sessione interattiva chat privata: garantisce la visualizzazione di soli <comando> / <azione>
# Mappa: chat_id -> { "anchor_id": int, "cmd_id": int, "action_ids": list[int], "temp_ids": list[int] }
CHAT_INTERACTIONS_FILE = os.path.join(cartella_stato_condivisa, "chat_interactions.json")
_chat_interactions_mtime = 0.0

def _parse_chat_interactions_dict(raw_data):
    parsed = {}
    if not isinstance(raw_data, dict):
        return parsed
    for k, v in raw_data.items():
        if not isinstance(v, dict):
            continue
        key_str = str(k)
        chat_key = int(key_str) if key_str.lstrip("-").isdigit() else key_str
        parsed[chat_key] = {
            "anchor_id": v.get("anchor_id"),
            "cmd_id": v.get("cmd_id"),
            "action_ids": list(v.get("action_ids") or []),
            "temp_ids": list(v.get("temp_ids") or []),
        }
    return parsed

def load_chat_interactions():
    global _chat_interactions_mtime
    if not os.path.exists(CHAT_INTERACTIONS_FILE):
        _chat_interactions_mtime = 0.0
        return {}
    try:
        with open(CHAT_INTERACTIONS_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return {}
            raw = json.loads(content)
        _chat_interactions_mtime = os.path.getmtime(CHAT_INTERACTIONS_FILE)
        return _parse_chat_interactions_dict(raw)
    except Exception as e:
        print(f"Avviso caricamento stato interazioni chat ({CHAT_INTERACTIONS_FILE}): {e}")
        return {}

def save_chat_interactions():
    global _chat_interactions_mtime
    try:
        os.makedirs(os.path.dirname(CHAT_INTERACTIONS_FILE), exist_ok=True)
        payload = {str(k): v for k, v in _chat_interactions.items()}
        tmp_path = f"{CHAT_INTERACTIONS_FILE}.tmp"
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f)
            os.replace(tmp_path, CHAT_INTERACTIONS_FILE)
        except Exception:
            with open(CHAT_INTERACTIONS_FILE, "w", encoding="utf-8") as f:
                json.dump(payload, f)
        _chat_interactions_mtime = os.path.getmtime(CHAT_INTERACTIONS_FILE)
    except Exception as e:
        print(f"Errore salvataggio stato interazioni chat: {e}")

def sync_chat_interactions_from_disk():
    global _chat_interactions_mtime
    if not os.path.exists(CHAT_INTERACTIONS_FILE):
        return
    try:
        mtime = os.path.getmtime(CHAT_INTERACTIONS_FILE)
        if mtime > _chat_interactions_mtime:
            loaded = load_chat_interactions()
            _chat_interactions.clear()
            _chat_interactions.update(loaded)
    except Exception as e:
        print(f"Avviso sincronizzazione stato interazioni chat: {e}")

_chat_interactions = load_chat_interactions()

def registra_messaggio_azione(chat_id, msg_id):
    if not msg_id or str(chat_id) == str(getattr(config, 'chat_id', '')):
        return
    if chat_id not in _chat_interactions:
        _chat_interactions[chat_id] = {"anchor_id": None, "cmd_id": None, "action_ids": [], "temp_ids": []}
    if msg_id not in _chat_interactions[chat_id]["action_ids"]:
        _chat_interactions[chat_id]["action_ids"].append(msg_id)
        save_chat_interactions()

def registra_messaggio_temporaneo(chat_id, msg_id):
    if not msg_id or str(chat_id) == str(getattr(config, 'chat_id', '')):
        return
    if chat_id not in _chat_interactions:
        _chat_interactions[chat_id] = {"anchor_id": None, "cmd_id": None, "action_ids": [], "temp_ids": []}
    if msg_id not in _chat_interactions[chat_id]["temp_ids"]:
        _chat_interactions[chat_id]["temp_ids"].append(msg_id)
        save_chat_interactions()

async def pulisci_messaggi_temporanei(chat_id, context=None):
    if str(chat_id) == str(getattr(config, 'chat_id', '')):
        return
    sync_chat_interactions_from_disk()
    session = _chat_interactions.get(chat_id)
    if not session or not session.get("temp_ids"):
        return
    bot = context.bot if context else get_bot()
    if not bot:
        return
    for mid in session["temp_ids"]:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass
    session["temp_ids"] = []
    save_chat_interactions()

async def pulisci_messaggi_azione(chat_id, context=None):
    if str(chat_id) == str(getattr(config, 'chat_id', '')):
        return
    sync_chat_interactions_from_disk()
    session = _chat_interactions.get(chat_id)
    if not session or not session.get("action_ids"):
        return
    bot = context.bot if context else get_bot()
    if not bot:
        return
    for mid in session["action_ids"]:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass
    session["action_ids"] = []
    save_chat_interactions()

async def pulisci_anchor(chat_id, context=None):
    if str(chat_id) == str(getattr(config, 'chat_id', '')):
        return
    sync_chat_interactions_from_disk()
    session = _chat_interactions.get(chat_id)
    if not session or not session.get("anchor_id"):
        return
    bot = context.bot if context else get_bot()
    if not bot:
        return
    try:
        await bot.delete_message(chat_id=chat_id, message_id=session["anchor_id"])
    except Exception:
        pass
    session["anchor_id"] = None
    save_chat_interactions()

async def pulisci_interazione_precedente(chat_id, context=None):
    """
    Elimina dalla chat privata il comando utente precedente e tutte le risposte/temporanei associati,
    mantenendo la chat permanentemente pulita con solo l'interazione corrente (<comando> / <azione>).
    Preserva l'anchor_id che garantisce la presenza della tastiera persistente sullo schermo.
    Non agisce mai sui canali di notifica (config.chat_id).
    """
    if str(chat_id) == str(getattr(config, 'chat_id', '')):
        return

    sync_chat_interactions_from_disk()
    session = _chat_interactions.get(chat_id)
    if not session:
        return

    bot = context.bot if context else get_bot()
    if not bot:
        return

    ids_to_delete = []
    if session.get("cmd_id"):
        ids_to_delete.append(session["cmd_id"])
    ids_to_delete.extend(session.get("action_ids", []))
    ids_to_delete.extend(session.get("temp_ids", []))

    for mid in ids_to_delete:
        try:
            await bot.delete_message(chat_id=chat_id, message_id=mid)
        except Exception:
            pass

    session["cmd_id"] = None
    session["action_ids"] = []
    session["temp_ids"] = []
    save_chat_interactions()

async def invia_messaggio_ui(messaggio, chat_id, reply_markup=None, parse_mode=None, is_action=True, is_temp=False):
    """
    Invia un messaggio per l'interfaccia utente (chat privata) e lo registra automaticamente
    nella sessione dell'interazione corrente come azione principale o temporanea.
    Se reply_markup è None su un'azione permanente in chat privata, applica get_custom_keyboard()
    per mantenere sempre attiva la tastiera persistente alla base della chat.
    """
    is_private = str(chat_id) != str(getattr(config, 'chat_id', ''))
    if is_private and reply_markup is None and is_action and not is_temp:
        reply_markup = get_custom_keyboard()

    msg_id = await invia_messaggio(messaggio, chat_id, reply_markup=reply_markup, parse_mode=parse_mode)
    if msg_id and is_private:
        if is_temp:
            registra_messaggio_temporaneo(chat_id, msg_id)
        elif is_action:
            registra_messaggio_azione(chat_id, msg_id)
    return msg_id

# Funzione sincrona per eseguire il ping (bloccante)
def _esegui_ping_sync(indirizzo):
    # Parametri configurabili con default robusti per tolleranza IoT / Wi-Fi / EEE
    ping_count = str(getattr(config, 'PING_COUNT', 3))
    ping_timeout = str(getattr(config, 'PING_TIMEOUT', 1))

    comando_ping = ['ping', '-c', ping_count, '-W', ping_timeout, indirizzo]
    safety_timeout = int(ping_count) * int(ping_timeout) + 2

    try:
        output = subprocess.check_output(comando_ping, stderr=subprocess.STDOUT, timeout=safety_timeout)
        print(f"Ping riuscito per {indirizzo}:\n{output.decode()}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"Ping fallito per {indirizzo}:\n{e.output.decode()}")
        return False
    except subprocess.TimeoutExpired:
        print(f"Ping scaduto (timeout {safety_timeout}s) per {indirizzo}")
        return False
    except Exception as e:
        print(f"Errore durante il ping per {indirizzo}: {e}")
        return False

def _read_file_sync(filepath):
    with open(filepath, 'r') as file:
        return file.readlines()

# Funzione asincrona che wrappa il ping sincrono
async def controlla_connessione(indirizzo, skip_maintenance_check=False):
    # Verifica se il dispositivo è in stato di manutenzione (se non già verificato a monte)
    loop = asyncio.get_running_loop()

    if not skip_maintenance_check:
        def check_maintenance():
            try:
                with get_db_cursor() as cursor:
                    query = ("SELECT Maintenence, parent_ip FROM monitor WHERE IP = %s")
                    cursor.execute(query, (indirizzo,))
                    row = cursor.fetchone()
                    if not row:
                        return False
                    maint, parent_ip = row[0], row[1]
                    if maint:
                        return True
                    if parent_ip:
                        cursor.execute("SELECT Maintenence FROM monitor WHERE IP = %s", (parent_ip,))
                        p_row = cursor.fetchone()
                        if p_row and p_row[0]:
                            return True
                    return False
            except Exception as e:
                print(f"Errore verifica manutenzione: {e}")
                return False

        is_maintenance = await loop.run_in_executor(executor, check_maintenance)

        if is_maintenance:
            print(f"Il dispositivo {indirizzo} è in stato di manutenzione, non effettuo il controllo di connessione.")
            return True  # Ritorna True per indicare che il dispositivo è in stato di manutenzione

    # Effettua il controllo di connessione in un thread separato
    return await loop.run_in_executor(executor, _esegui_ping_sync, indirizzo)

# Variabile globale per tracciare il report in sospeso
report_pending_date = None
PENDING_REPORT_FILE = os.path.join(cartella_stato_condivisa, "report_pending.txt")

def save_pending_report(date_str):
    try:
        os.makedirs(os.path.dirname(PENDING_REPORT_FILE), exist_ok=True)
        # Sovrascrive il file: con la data se presente, o con stringa vuota se None
        with open(PENDING_REPORT_FILE, "w") as f:
            f.write(date_str if date_str else "")
    except Exception as e:
        print(f"Errore salvataggio pending report: {e}")

def load_pending_report():
    try:
        os.makedirs(os.path.dirname(PENDING_REPORT_FILE), exist_ok=True)
        if not os.path.exists(PENDING_REPORT_FILE):
            # Crea il file vuoto se non esiste
            with open(PENDING_REPORT_FILE, "w") as f:
                f.write("")
            return None

        with open(PENDING_REPORT_FILE, "r") as f:
            content = f.read().strip()
            return content if content else None
    except Exception as e:
        print(f"Errore caricamento pending report: {e}")
    return None

# Funzione per inviare il contenuto del file testuale del giorno precedente a mezzanotte
async def invia_file_testuale():
    global ultimo_cambio_giorno, report_pending_date
    ora_corrente = datetime.now(pytz.timezone('Europe/Rome'))
    data_corrente = ora_corrente.date()

    # Se la data corrente è diversa dall'ultima registrata, è iniziato un nuovo giorno
    if data_corrente > ultimo_cambio_giorno:
        scrivi_log("Inizio Giornata")
        print("Invio del contenuto del file testuale del giorno precedente.")

        # Calcola la data del giorno precedente
        data_precedente = (ora_corrente - timedelta(days=1)).strftime('%Y-%m-%d')

        # Tenta di inviare il report
        inviato = await invia_contenuto_file(data_precedente)

        if not inviato:
            # Se fallisce, memorizza la data per riprovare
            report_pending_date = data_precedente
            save_pending_report(report_pending_date)
            print(f"Report per {data_precedente} messo in sospeso.")
        else:
            report_pending_date = None
            save_pending_report(None)

        ultimo_cambio_giorno = data_corrente
        save_last_log_date(ultimo_cambio_giorno)

def formatta_contenuto_log(contenuto_file, intestazione=None):
    """
    Elabora e filtra le righe del file di log per la trasmissione Telegram.
    Restituisce: (testo_formattato, numero_avvii, numero_servizi)
    Se non ci sono eventi oltre ai contatori di avvio/servizio, testo_formattato è None.
    """
    numero_avvii = sum(1 for line in contenuto_file if "Avvio dello script" in line)
    numero_servizi = sum(1 for line in contenuto_file if "Servizio avviato" in line)

    righe_filtrate = [
        line.strip() for line in contenuto_file
        if not any(excl in line.lower() for excl in ["inizio giornata", "avvio dello script", "servizio avviato", "generazione esterna"])
    ]

    if not righe_filtrate:
        return None, numero_avvii, numero_servizi

    righe_da_inviare = []
    if intestazione:
        righe_da_inviare.append(intestazione)
    if numero_servizi > 0:
        righe_da_inviare.append(f"Servizio avviato : {numero_servizi}")
    if numero_avvii > 1:
        righe_da_inviare.append(f"Avvio dello script : {numero_avvii}")
    righe_da_inviare.extend(righe_filtrate)

    return '\n'.join(righe_da_inviare), numero_avvii, numero_servizi

async def invia_contenuto_file(data_target=None, silent=False):
    """
    Invia il contenuto del file di log per una data specifica.
    Restituisce True se inviato con successo, False altrimenti.
    
    Args:
        data_target (str): Data in formato 'YYYY-MM-DD'. Se None, usa ieri.
        silent (bool): Se True, non invia messaggi di errore su Telegram.
    """
    if data_target:
        data_log = data_target
        # Parsing della data per ottenere anno e mese
        dt_target = datetime.strptime(data_target, '%Y-%m-%d')
        anno_log = dt_target.strftime('%Y')
        mese_log = dt_target.strftime('%m')
    else:
        print("Invio del contenuto del file testuale del giorno precedente.")
        dt_precedente = datetime.now(pytz.timezone('Europe/Rome')) - timedelta(days=1)
        data_log = dt_precedente.strftime('%Y-%m-%d')
        anno_log = dt_precedente.strftime('%Y')
        mese_log = dt_precedente.strftime('%m')
    
    cartella_log = os.path.join(cartella_log_base, anno_log, mese_log)
    nome_file = f"{cartella_log}/{data_log}.txt"

    try:
        loop = asyncio.get_running_loop()
        # Use wait_for to prevent infinite hang if disk is in D-state
        contenuto_file = await asyncio.wait_for(
            loop.run_in_executor(executor, _read_file_sync, nome_file),
            timeout=10.0
        )

        intestazione = f"📄 Report del {data_log}"
        testo_formattato, numero_avvii, numero_servizi = formatta_contenuto_log(contenuto_file, intestazione=intestazione)

        if not testo_formattato:
            print("Nessun evento da segnalare.")
            await invia_messaggio(f"{intestazione}\n✅ Nessun evento da segnalare.", config.chat_id)
            if numero_avvii > 1:
                await invia_messaggio(f"Avvio dello script: {numero_avvii}", config.chat_id)
            if numero_servizi > 0:
                await invia_messaggio(f"Servizio avviato: {numero_servizi}", config.chat_id)
        else:
            print("Contenuto del file testuale del giorno precedente:", testo_formattato)
            await invia_messaggi_divisi(testo_formattato, config.chat_id)

        return True
    
    except Exception as e:
        print(f"Errore durante la lettura del file di log {data_log}: {str(e)}")
        if not silent:
            await invia_messaggio(f"⚠️ File Log momentaneamente non disponibile.", config.chat_id)
        return False

async def invia_log_corrente(chat_id):
    try:
        nome_file = get_current_log_path()
        loop = asyncio.get_running_loop()
        # Use wait_for to prevent infinite hang if disk is in D-state
        contenuto_file = await asyncio.wait_for(
            loop.run_in_executor(executor, _read_file_sync, nome_file),
            timeout=10.0
        )
        
        testo_formattato, numero_avvii, numero_servizi = formatta_contenuto_log(contenuto_file)

        if not testo_formattato:
            print("Nessun evento da segnalare.")
            await invia_messaggio_ui("✅ Nessun evento da segnalare.", chat_id)
            if numero_avvii > 1:
                await invia_messaggio_ui(f"Avvio dello script: {numero_avvii}", chat_id)
            if numero_servizi > 0:
                await invia_messaggio_ui(f"Servizio avviato: {numero_servizi}", chat_id)
        else:
            print("Contenuto del file testuale del giorno corrente:", testo_formattato)
            is_private = str(chat_id) != str(getattr(config, 'chat_id', ''))
            custom_kb = get_custom_keyboard() if is_private else None
            ids = await invia_messaggi_divisi(testo_formattato, chat_id, reply_markup=custom_kb)
            if is_private:
                for mid in (ids or []):
                    registra_messaggio_azione(chat_id, mid)
    
    except Exception as e:
        print("Errore durante la lettura del file di log:", str(e))
        await invia_messaggio_ui("⚠️ File Log momentaneamente non disponibile.", chat_id)
        return

async def avvia_manutenzione(update: Update, context: ContextTypes.DEFAULT_TYPE, reason=None):
    global modalita_manutenzione, manutenzione_reason

    if not modalita_manutenzione:
        modalita_manutenzione = True
        manutenzione_reason = reason
        save_maintenance_data(global_manual=True, reason=reason)

        msg = "Inizio manutenzione globale"
        if reason:
            msg += f" ({reason})"

        scrivi_log(msg)
        await invia_messaggio(msg, config.chat_id)

async def termina_manutenzione(update: Update = None, context: ContextTypes.DEFAULT_TYPE = None):
    global modalita_manutenzione, allarme_attivo, manutenzione_reason
    
    if modalita_manutenzione:
        allarme_attivo = False
        modalita_manutenzione = False
        manutenzione_reason = None
        scrivi_log("Fine manutenzione globale")
        await invia_messaggio("✅ Fine manutenzione globale", config.chat_id)

termina_manutenzione_logic = termina_manutenzione

async def manutenzione_silent_off(nome_dispositivo, indirizzo_ip):
    # Versione silenziosa di manutenzione per scadenza temporanea
    messaggio = f"Manutenzione Temporanea Scaduta su {nome_dispositivo} - {indirizzo_ip}"
    await invia_messaggio(messaggio, config.chat_id)
    scrivi_log(messaggio)

    with get_db_cursor(commit=True) as cursor:
        query = ("UPDATE monitor SET Maintenence = FALSE WHERE IP = %s")
        cursor.execute(query, (indirizzo_ip,))

def utente_autorizzato(user_id):
    if not hasattr(config, 'autorizzati') or not config.autorizzati:
        return False
    try:
        autorizzati_set = {int(x) for x in config.autorizzati if str(x).strip().isdigit()}
        return int(user_id) in autorizzati_set
    except (ValueError, TypeError):
        return False

def richiede_autorizzazione(func):
    """
    Decoratore per verificare l'autorizzazione dell'utente Telegram.
    Blocca le richieste non autorizzate sia da comandi che da pulsanti/messaggi.
    """
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        if update is None:
            return await func(update, context, *args, **kwargs)
        user = update.effective_user
        if not user or not utente_autorizzato(user.id):
            user_info = f"ID: {user.id} (@{user.username})" if user else "Utente Sconosciuto"
            print(f"Tentativo di accesso non autorizzato da {user_info}")
            if update.callback_query:
                try:
                    await update.callback_query.answer("⛔ Non sei autorizzato ad utilizzare questo bot.", show_alert=True)
                except Exception:
                    pass
            elif update.effective_message:
                try:
                    await update.effective_message.reply_text("⛔ Non sei autorizzato ad utilizzare questo bot.")
                except Exception:
                    pass
            return
        return await func(update, context, *args, **kwargs)
    return wrapper

async def build_start_message():
    nodo = get_nodo_corrente()

    # Controllo aggiornamenti
    try:
        loop = asyncio.get_running_loop()
        latest_version, is_new = await loop.run_in_executor(executor, check_new_release, version)
    except Exception as e:
        print(f"Errore controllo aggiornamenti: {e}")
        latest_version, is_new = None, False

    version_msg = f"Versione: <b>{version}</b>"
    if latest_version:
        if is_new:
            version_msg += f"\n⚠️ Nuova versione disponibile: {latest_version}"
        else:
            version_msg += " (Aggiornato)"

    stato_manut_msg = ""
    if modalita_manutenzione:
        if manutenzione_programmata_scadenza:
            stato_manut_msg = f"\n\n🔧 <b>Manutenzione Globale Attiva:</b>\n⏳ {format_tempo_residuo(manutenzione_programmata_scadenza)}"
        else:
            stato_manut_msg = "\n\n🔧 <b>Manutenzione Globale Attiva (Manuale)</b>"

    return f"✅ Nodo attivo: <b>{nodo}</b>\n{version_msg}{stato_manut_msg}\n\nCiao! Usa i pulsanti qui sotto per gestire il sistema."

def get_private_chat_targets():
    channel_id = str(getattr(config, 'chat_id', ''))
    targets = []
    seen = set()

    for cid in list(_chat_interactions.keys()):
        cid_str = str(cid)
        if cid_str != channel_id and cid_str not in seen:
            seen.add(cid_str)
            targets.append(cid)

    for auth_id in getattr(config, 'autorizzati', []) or []:
        try:
            cid = int(auth_id)
        except (TypeError, ValueError):
            continue
        cid_str = str(cid)
        if cid_str != channel_id and cid_str not in seen:
            seen.add(cid_str)
            targets.append(cid)

    return targets

async def invia_start_automatico(app=None):
    """
    All'avvio del servizio (restart, post-update o switch di nodo), ripulisce i vecchi messaggi
    nelle chat private autorizzate e invia silenziosamente il messaggio /start aggiornato
    con nodo attivo, versione corrente e tastiera persistente.
    """
    try:
        sync_chat_interactions_from_disk()
        targets = get_private_chat_targets()
        if not targets:
            return

        bot = app.bot if (app and hasattr(app, 'bot')) else get_bot()
        if not bot:
            return

        messaggio = await build_start_message()
        keyboard = get_custom_keyboard()

        for cid in targets:
            try:
                await pulisci_interazione_precedente(cid, app)
                await pulisci_anchor(cid, app)
                sent_msg = await bot.send_message(
                    chat_id=cid,
                    text=messaggio,
                    reply_markup=keyboard,
                    parse_mode="HTML",
                    disable_notification=True
                )
                if sent_msg:
                    _chat_interactions[cid] = {
                        "anchor_id": sent_msg.message_id,
                        "cmd_id": None,
                        "action_ids": [],
                        "temp_ids": []
                    }
                    save_chat_interactions()
            except Exception as e:
                print(f"Avviso auto-start chat privata {cid}: {e}")
    except Exception as e:
        print(f"Errore in invia_start_automatico: {e}")

@richiede_autorizzazione
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    cmd_id = update.message.message_id if update.message else None

    if is_private:
        await pulisci_interazione_precedente(chat_id, context)
        await pulisci_anchor(chat_id, context)
        _chat_interactions[chat_id] = {
            "anchor_id": None,
            "cmd_id": cmd_id,
            "action_ids": [],
            "temp_ids": []
        }
        save_chat_interactions()

    # Reset wizard state
    context.user_data['azione'] = None
    context.user_data.pop('system_advance', None)

    messaggio = await build_start_message()
    sent_msg = await update.message.reply_text(
        messaggio,
        reply_markup=get_custom_keyboard(),
        parse_mode="HTML"
    )
    if is_private and sent_msg:
        _chat_interactions[chat_id]["anchor_id"] = sent_msg.message_id
        save_chat_interactions()
        
@richiede_autorizzazione
async def mostra_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await start(update, context)

def get_custom_keyboard():
    button_list = [
        KeyboardButton("🔧 Manutenzione"),
        KeyboardButton("⏲️ Manutenzione Temporanea"),
        KeyboardButton("📝 Log Giornaliero"),
        KeyboardButton("⚙️ Gestione Dispositivo"),
        KeyboardButton("📈 Stato Connessioni"),
        KeyboardButton("🖥️ System Advance"),
        KeyboardButton("☑️ Start")
    ]
    
    return ReplyKeyboardMarkup([
        [button_list[0], button_list[1]],
        [button_list[2], button_list[3]],
        [button_list[4]],
        [button_list[5], button_list[6]]
    ], resize_keyboard=True, is_persistent=True)

def get_gestione_dispositivo_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("➕ Aggiungi Dispositivo"), KeyboardButton("✏️ Modifica Dispositivo")],
        [KeyboardButton("🗑️ Cancella Dispositivo"), KeyboardButton("👻 Modalità Invisibile")],
        [KeyboardButton("⬅️ Menu Principale")]
    ], resize_keyboard=True, is_persistent=True)

def get_manutenzione_keyboard(is_active=None):
    attiva = modalita_manutenzione if is_active is None else bool(is_active)
    toggle_btn = KeyboardButton("🔴 Disattiva Manutenzione") if attiva else KeyboardButton("🟢 Attiva Manutenzione")
    return ReplyKeyboardMarkup([
        [toggle_btn],
        [KeyboardButton("🔧 Manutenzione Dispositivo")],
        [KeyboardButton("⬅️ Menu Principale")]
    ], resize_keyboard=True, is_persistent=True)

def get_manutenzione_temporanea_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("⏱️ 30 Minuti"), KeyboardButton("⏱️ 1 Ora"), KeyboardButton("⏱️ 2 Ore")],
        [KeyboardButton("⬅️ Menu Principale")]
    ], resize_keyboard=True, is_persistent=True)

def get_invisibile_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("⬅️ Gestione Dispositivo"), KeyboardButton("⬅️ Menu Principale")]
    ], resize_keyboard=True, is_persistent=True)

def get_sub_navigation_keyboard(back_to="gestione"):
    if back_to == "manutenzione":
        return ReplyKeyboardMarkup([
            [KeyboardButton("⬅️ Torna a Manutenzione"), KeyboardButton("⬅️ Menu Principale")]
        ], resize_keyboard=True, is_persistent=True)
    return ReplyKeyboardMarkup([
        [KeyboardButton("⬅️ Gestione Dispositivo"), KeyboardButton("⬅️ Menu Principale")]
    ], resize_keyboard=True, is_persistent=True)

def get_annulla_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("❌ Annulla")]
    ], resize_keyboard=True, is_persistent=True)

def get_system_advance_keyboard():
    return ReplyKeyboardMarkup([
        [KeyboardButton("⬅️ Menu Principale")]
    ], resize_keyboard=True, is_persistent=True)

def build_device_grid_keyboard(pulsanti, back_text=None, back_callback=None, cols=2):
    """
    Costruisce una griglia inline uniforme a 2 colonne per elenchi di dispositivi cliccabili,
    lasciando l'eventuale comando di ritorno al menu in solitario sull'ultima riga in basso.
    """
    righe = [pulsanti[i:i+cols] for i in range(0, len(pulsanti), cols)]
    if back_text and back_callback:
        righe.append([InlineKeyboardButton(back_text, callback_data=back_callback)])
    return InlineKeyboardMarkup(righe)

def build_device_maintenance_card(indirizzo_ip):
    """
    Costruisce testo HTML e InlineKeyboardMarkup dinamica con pulsante singolo ON/OFF
    per la gestione manutenzione di un singolo dispositivo.
    """
    nome_dispositivo = indirizzo_ip
    in_maint = False
    parent_ip = None
    parent_maint = False
    parent_nome = None

    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT Nome, Maintenence, parent_ip FROM monitor WHERE IP = %s", (indirizzo_ip,))
            row = cursor.fetchone()
            if row:
                nome_dispositivo = row[0]
                in_maint = bool(row[1])
                parent_ip = row[2] if len(row) > 2 and row[2] else None
                if parent_ip:
                    cursor.execute("SELECT Nome, Maintenence FROM monitor WHERE IP = %s", (parent_ip,))
                    p_row = cursor.fetchone()
                    if p_row:
                        parent_nome = p_row[0]
                        parent_maint = bool(p_row[1])
    except Exception as e:
        print(f"Errore lettura stato manutenzione per {indirizzo_ip}: {e}")

    scadenza = dispositivi_manutenzione_scadenza.get(indirizzo_ip)
    if in_maint:
        if scadenza:
            stato_info = f"Attiva temporanea ({format_tempo_residuo(scadenza)})"
        else:
            stato_info = "Attiva (Manuale)"
        toggle_btn = InlineKeyboardButton("🔴 Disattiva Manutenzione", callback_data=f"manut_act:off:{indirizzo_ip}")
        temp_btn = InlineKeyboardButton("⏲️ Cambia Timer Temporaneo", callback_data=f"manut_temp_disp:{indirizzo_ip}")
    else:
        if parent_maint and parent_nome:
            stato_info = f"Ereditata da {parent_nome} (Singola: Disattivata)"
        else:
            stato_info = "Disattivata"
        toggle_btn = InlineKeyboardButton("🟢 Attiva Manutenzione", callback_data=f"manut_act:on:{indirizzo_ip}")
        temp_btn = InlineKeyboardButton("⏲️ Manutenzione Temporanea", callback_data=f"manut_temp_disp:{indirizzo_ip}")

    keyboard = [
        [toggle_btn],
        [temp_btn],
        [InlineKeyboardButton("⬅️ Lista Dispositivi", callback_data='manutenzione_dispositivo')]
    ]
    msg_text = (
        f"🔧 <b>Manutenzione: {html.escape(str(nome_dispositivo))}</b>\n"
        f"IP: <code>{html.escape(str(indirizzo_ip))}</code>\n"
        f"Stato: <b>{html.escape(stato_info)}</b>"
    )
    return msg_text, InlineKeyboardMarkup(keyboard)

def build_active_single_maintenance_prompt():
    """
    Verifica se esistono dispositivi ancora in manutenzione singola nel DB.
    Se presenti, restituisce (testo_html, InlineKeyboardMarkup) con i pulsanti
    per disattivarli tutti con un clic o lasciarli attivi; altrimenti (None, None).
    """
    attivi = []
    children_counts = {}
    try:
        with get_db_cursor() as cursor:
            cursor.execute("SELECT Nome, IP, parent_ip FROM monitor WHERE Maintenence = TRUE")
            attivi = cursor.fetchall()
            if not attivi:
                return None, None
            cursor.execute("SELECT parent_ip, COUNT(*) FROM monitor WHERE parent_ip IS NOT NULL AND parent_ip != '' GROUP BY parent_ip")
            for p_ip, cnt in cursor.fetchall():
                children_counts[p_ip] = cnt
    except Exception as e:
        print(f"Errore verifica manutenzioni singole residue: {e}")
        return None, None

    righe = [
        "⚠️ <b>Attenzione: manutenzioni singole ancora attive</b>\n"
        "I seguenti dispositivi restano in manutenzione:"
    ]
    for nome, ip, _p_ip in attivi:
        child_count = children_counts.get(ip, 0)
        icon = "🏢" if child_count > 0 else "🖥️"
        scadenza = dispositivi_manutenzione_scadenza.get(ip)
        stato_txt = format_tempo_residuo(scadenza) if scadenza else "Manuale"
        extra_figli = f" <i>(+{child_count} sotto-dispositiv{'o' if child_count == 1 else 'i'})</i>" if child_count > 0 else ""
        righe.append(
            f"• {icon} <b>{html.escape(str(nome))}</b> (<code>{html.escape(str(ip))}</code>) — {html.escape(stato_txt)}{extra_figli}"
        )

    if len(attivi) == 1:
        btn_clear_label = f"🧹 Disattiva anche {attivi[0][0]}"
    else:
        btn_clear_label = f"🧹 Disattiva Tutte ({len(attivi)})"

    keyboard = [
        [InlineKeyboardButton(btn_clear_label, callback_data="clear_all_single_maint")],
        [InlineKeyboardButton("👌 Lascia Attive", callback_data="keep_all_single_maint")]
    ]
    return "\n".join(righe), InlineKeyboardMarkup(keyboard)

@richiede_autorizzazione
async def button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global manutenzione_programmata_scadenza
    if update.callback_query:
        query = update.callback_query
        chat_id = query.message.chat_id
    else:
        chat_id = update.effective_chat.id
    
    query = update.callback_query

    # Controllo scadenza pulsanti inline (validità max 5 minuti = 300 secondi)
    if query and query.message and query.message.date:
        msg_date = query.message.date
        now_dt = datetime.now(msg_date.tzinfo) if msg_date.tzinfo else datetime.utcnow()
        if (now_dt - msg_date).total_seconds() > 300:
            await query.answer("⚠️ Questo pulsante è scaduto (validità max 5 minuti).", show_alert=True)
            try:
                await query.edit_message_reply_markup(reply_markup=None)
            except Exception:
                pass
            return

    _toast_prefixes = (
        'toggle_inv:', 'toggle_inv_',
        'manutenzione_on_global', 'manutenzione_off_global',
        'clear_all_single_maint', 'keep_all_single_maint',
        'dissocia_padre:', 'associa_padre:', 'set_padre:',
        'manut_act:', 'manut_temp_val:', 'manut_temp_val_'
    )
    if not (query.data and query.data.startswith(_toast_prefixes)):
        await query.answer()
    
    if query.data == 'inizio_manutenzione' and not modalita_manutenzione:
        await avvia_manutenzione(update, context)
    elif query.data == 'fine_manutenzione' and modalita_manutenzione:
        await termina_manutenzione(update, context)
    elif query.data == 'stato_connessioni':
        await verifica_stato_connessioni(update, context)
    elif query.data == 'log_giornaliero':
        await invia_log_giornaliero(update, context)
    elif query.data == 'aggiungi_dispositivo_callback':
        await aggiungi_dispositivo_callback(update, context)  
    elif query.data == 'modifica_dispositivo':
        await modifica_dispositivo(update, context)
    elif query.data == 'rimuovi_dispositivo':
        await rimuovi_dispositivo(update, context)
    elif query.data == 'gestione_dispositivo':
        await menu_gestione_dispositivo(update, context)
    elif query.data == 'menu_principale':
        if query and query.message:
            try:
                await query.message.delete()
            except Exception:
                pass
        await pulisci_interazione_precedente(chat_id, context)
        await invia_messaggio_ui(
            "🏠 <b>Menu Principale</b>\nUsa i pulsanti della tastiera qui sotto per gestire il sistema.",
            chat_id,
            reply_markup=get_custom_keyboard(),
            parse_mode="HTML"
        )
    elif query.data == 'menu_invisibile':
        await mostra_menu_invisibile(update, context)
    elif query.data.startswith('toggle_inv:') or query.data.startswith('toggle_inv_'):
        indirizzo_ip = query.data.split(':', 1)[1] if ':' in query.data else query.data.rsplit('_', 1)[1]
        await toggle_modalita_invisibile(update, context, indirizzo_ip)
    elif query.data == 'manutenzione_on_global':
        if not modalita_manutenzione:
            await avvia_manutenzione(update, context)
            await query.answer("🔧 Manutenzione Globale Attivata!", show_alert=False)
            await menu_manutenzione(update, context)
        else:
            await query.answer("⚠️ La manutenzione è già attiva.", show_alert=False)
    elif query.data == 'manutenzione_off_global':
        if modalita_manutenzione:
            manutenzione_programmata_scadenza = None # Resetta timer se presente
            save_maintenance_data(clear_global=True)
            await termina_manutenzione(update, context)
            await query.answer("✅ Manutenzione Globale Disattivata!", show_alert=False)
            await menu_manutenzione(update, context)
            prompt_text, prompt_kb = build_active_single_maintenance_prompt()
            if prompt_text:
                await invia_messaggio_ui(prompt_text, chat_id, reply_markup=prompt_kb, parse_mode="HTML")
        else:
            await query.answer("⚠️ La manutenzione non è attiva.", show_alert=False)
    elif query.data == 'clear_all_single_maint':
        disattivati = []
        try:
            with get_db_cursor(commit=True) as cursor:
                cursor.execute("SELECT Nome, IP FROM monitor WHERE Maintenence = TRUE")
                disattivati = cursor.fetchall()
                if disattivati:
                    cursor.execute("UPDATE monitor SET Maintenence = FALSE WHERE Maintenence = TRUE")
        except Exception as e:
            print(f"Errore disattivazione manutenzioni singole: {e}")

        if not disattivati:
            await query.answer("ℹ️ Nessuna manutenzione singola attiva.", show_alert=False)
            msg_done = "ℹ️ Nessuna manutenzione singola attiva da disattivare."
        else:
            for nome, ip in disattivati:
                dispositivi_manutenzione_scadenza.pop(ip, None)
                scrivi_log(f"Manutenzione Disattiva su {nome} - {ip}")
            save_maintenance_data(individual_expiries=dispositivi_manutenzione_scadenza)

            if str(chat_id) != str(config.chat_id):
                if len(disattivati) == 1:
                    n, i = disattivati[0]
                    await invia_messaggio(f"Manutenzione Disattiva su {n} - {i}", config.chat_id)
                else:
                    elenco_canale = ", ".join(f"{n} ({i})" for n, i in disattivati)
                    await invia_messaggio(f"✅ Manutenzione singola disattivata su: {elenco_canale}", config.chat_id)

            await query.answer("✅ Tutte le manutenzioni singole disattivate!", show_alert=False)
            nomi_html = ", ".join(f"<b>{html.escape(str(n))}</b>" for n, _ in disattivati)
            msg_done = f"✅ <b>Manutenzioni singole disattivate</b>\nRipristinato il monitoraggio su: {nomi_html}."

        if query and query.message:
            try:
                await query.edit_message_text(msg_done, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_done, chat_id, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_done, chat_id, parse_mode="HTML")
    elif query.data == 'keep_all_single_maint':
        rimasti = []
        try:
            with get_db_cursor() as cursor:
                cursor.execute("SELECT Nome FROM monitor WHERE Maintenence = TRUE")
                rimasti = [row[0] for row in cursor.fetchall()]
        except Exception as e:
            print(f"Errore lettura manutenzioni singole: {e}")

        await query.answer("👌 Manutenzioni singole mantenute", show_alert=False)
        if rimasti:
            nomi_html = ", ".join(f"<b>{html.escape(str(n))}</b>" for n in rimasti)
            msg_kept = f"ℹ️ <b>Manutenzioni singole mantenute attive:</b> {nomi_html}."
        else:
            msg_kept = "ℹ️ Nessuna manutenzione singola attiva."

        if query and query.message:
            try:
                await query.edit_message_text(msg_kept, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_kept, chat_id, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_kept, chat_id, parse_mode="HTML")
    elif query.data.startswith('manutenzione_temp_') and not query.data.startswith('manutenzione_temp_disp_'):
        minuti = int(query.data.split('_')[2])
        manutenzione_programmata_scadenza = datetime.now() + timedelta(minutes=minuti)
        save_maintenance_data(global_expiry=manutenzione_programmata_scadenza, global_manual=False)
        fine_orario = manutenzione_programmata_scadenza.strftime('%H:%M:%S')
        msg_text = f"⏳ Manutenzione temporanea attivata per {minuti} minuti (fine prevista: ore {fine_orario})."
        if not modalita_manutenzione:
            await avvia_manutenzione(update, context)
        if query and query.message:
            try:
                await query.edit_message_text(msg_text)
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id)
        else:
            await invia_messaggio_ui(msg_text, chat_id)
    elif query.data.startswith("sys_adv_info:") or query.data.startswith("system_advance_info_"):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        await invia_info_avanzate(update, context, nome_dispositivo, indirizzo_ip)
    elif query.data.startswith("rimuovi:") or (query.data.startswith("rimuovi_") and not query.data.startswith("rimuovi_dispositivo")):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)

        # Crea un elenco di pulsanti per confermare o annullare la rimozione
        pulsanti = [
            [InlineKeyboardButton("Sì, rimuovi", callback_data=f"conferma_rimozione:{indirizzo_ip}"),
             InlineKeyboardButton("No, annulla", callback_data=f"annulla_rimozione:{indirizzo_ip}")],
        ]
        keyboard = InlineKeyboardMarkup(pulsanti)
        msg_text = f"Sei sicuro di voler rimuovere il dispositivo {nome_dispositivo} ({indirizzo_ip})?"
        if query and query.message:
            try:
                await query.edit_message_text(msg_text, reply_markup=keyboard)
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=keyboard)
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=keyboard)
    elif query.data.startswith("conferma_rimozione:") or query.data.startswith("conferma_rimozione_"):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        await cancella_dispositivo_async(nome_dispositivo, indirizzo_ip)
        msg_text = f"✅ Dispositivo {nome_dispositivo} ({indirizzo_ip}) rimosso con successo!"
        if query and query.message:
            try:
                await query.edit_message_text(msg_text)
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_gestione_dispositivo_keyboard())
    elif query.data.startswith("annulla_rimozione:") or query.data.startswith("annulla_rimozione_"):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        msg_text = f"Rimozione del dispositivo {nome_dispositivo} ({indirizzo_ip}) annullata."
        if query and query.message:
            try:
                await query.edit_message_text(msg_text)
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_gestione_dispositivo_keyboard())
    elif query.data.startswith("modifica:") or (query.data.startswith("modifica_") and not query.data.startswith("modifica_dispositivo")):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        parent_ip = get_device_parent_ip(indirizzo_ip)
        parent_nome = get_device_name_by_ip(parent_ip) if parent_ip else None
        figli_esistenti = get_device_children(indirizzo_ip)

        if parent_ip:
            info_ruolo = f"🔗 <b>Host Padre:</b> {html.escape(str(parent_nome))} (<code>{html.escape(str(parent_ip))}</code>)"
        elif figli_esistenti:
            info_ruolo = f"🏢 <b>Ruolo:</b> Host Padre ({len(figli_esistenti)} sotto-dispositiv{'o' if len(figli_esistenti) == 1 else 'i'})"
        else:
            info_ruolo = "🔗 <b>Ruolo:</b> Host Autonomo"

        msg_text = f"⚙️ <b>Gestione Host: {html.escape(str(nome_dispositivo))}</b>\nIP: <code>{html.escape(str(indirizzo_ip))}</code>\n{info_ruolo}\n\nSeleziona l'azione desiderata:"

        keyboard = [
            [InlineKeyboardButton("✏️ Modifica Nome", callback_data=f"mod_nome:{indirizzo_ip}"),
             InlineKeyboardButton("🌐 Modifica IP", callback_data=f"mod_ip:{indirizzo_ip}")]
        ]

        if parent_ip:
            keyboard.append([
                InlineKeyboardButton("🔓 Dissocia da Padre", callback_data=f"dissocia_padre:{indirizzo_ip}"),
                InlineKeyboardButton("🔄 Cambia Padre", callback_data=f"associa_padre:{indirizzo_ip}")
            ])
        elif not figli_esistenti:
            keyboard.append([
                InlineKeyboardButton("🔗 Associa a Padre", callback_data=f"associa_padre:{indirizzo_ip}")
            ])

        keyboard.append([InlineKeyboardButton("⬅️ Torna alla Lista", callback_data='modifica_dispositivo')])
        reply_markup = InlineKeyboardMarkup(keyboard)

        if query and query.message:
            try:
                await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")

    elif query.data.startswith("mod_nome:"):
        indirizzo_ip = query.data.split(":", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        await invia_messaggio_ui(
            f"Inserisci il nuovo nome per <b>{nome_dispositivo}</b> ({indirizzo_ip}) (oppure premi ❌ Annulla):",
            chat_id,
            reply_markup=get_annulla_keyboard(),
            parse_mode="HTML",
            is_temp=True
        )
        context.user_data['azione'] = 'modifica_nome_solo'
        context.user_data['nome_dispositivo'] = nome_dispositivo
        context.user_data['indirizzo_ip'] = indirizzo_ip

    elif query.data.startswith("mod_ip:"):
        indirizzo_ip = query.data.split(":", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        await invia_messaggio_ui(
            f"Inserisci il nuovo indirizzo IP o hostname per <b>{nome_dispositivo}</b> (attuale: <code>{indirizzo_ip}</code>):",
            chat_id,
            reply_markup=get_annulla_keyboard(),
            parse_mode="HTML",
            is_temp=True
        )
        context.user_data['azione'] = 'modifica_ip_diretta'
        context.user_data['nome_dispositivo'] = nome_dispositivo
        context.user_data['indirizzo_ip'] = indirizzo_ip

    elif query.data.startswith("dissocia_padre:"):
        indirizzo_ip = query.data.split(":", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        with get_db_cursor(commit=True) as cursor:
            cursor.execute("UPDATE monitor SET parent_ip = NULL WHERE IP = %s", (indirizzo_ip,))
        scrivi_log(f"Dissociato da Padre: {nome_dispositivo} ({indirizzo_ip})")
        await query.answer("🔓 Dispositivo dissociato con successo! Ora è autonomo.", show_alert=False)

        info_ruolo = "🔗 <b>Ruolo:</b> Host Autonomo"
        msg_text = f"⚙️ <b>Gestione Host: {nome_dispositivo}</b>\nIP: <code>{indirizzo_ip}</code>\n{info_ruolo}\n\nSeleziona l'azione desiderata:"
        keyboard = [
            [InlineKeyboardButton("✏️ Modifica Nome", callback_data=f"mod_nome:{indirizzo_ip}"),
             InlineKeyboardButton("🌐 Modifica IP", callback_data=f"mod_ip:{indirizzo_ip}")],
            [InlineKeyboardButton("🔗 Associa a Padre", callback_data=f"associa_padre:{indirizzo_ip}")],
            [InlineKeyboardButton("⬅️ Torna alla Lista", callback_data='modifica_dispositivo')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        try:
            await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
        except Exception:
            pass

    elif query.data.startswith("associa_padre:"):
        indirizzo_ip = query.data.split(":", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        figli_esistenti = get_device_children(indirizzo_ip)
        if figli_esistenti:
            await query.answer(
                f"⚠️ {nome_dispositivo} è già Host Padre di {len(figli_esistenti)} sotto-dispositivi. Dissocia prima i suoi figli.",
                show_alert=True
            )
            return

        with get_db_cursor() as cursor:
            cursor.execute("SELECT Nome, IP FROM monitor WHERE IP != %s AND (parent_ip IS NULL OR parent_ip = '')", (indirizzo_ip,))
            candidati = cursor.fetchall()

        if not candidati:
            await query.answer("⚠️ Nessun altro host autonomo disponibile da usare come Padre.", show_alert=True)
            return

        await query.answer()
        pulsanti = []
        for c_nome, c_ip in candidati:
            pulsanti.append(InlineKeyboardButton(f"🏢 {c_nome}", callback_data=f"set_padre:{indirizzo_ip}:{c_ip}"))
        keyboard = build_device_grid_keyboard(pulsanti, back_text="⬅️ Annulla", back_callback=f"modifica:{indirizzo_ip}")
        msg_text = f"🔗 <b>Associa a Padre</b>\n\nSeleziona l'Host Padre per <b>{html.escape(str(nome_dispositivo))}</b> (<code>{html.escape(str(indirizzo_ip))}</code>):"
        try:
            await query.edit_message_text(msg_text, reply_markup=keyboard, parse_mode="HTML")
        except Exception:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=keyboard, parse_mode="HTML")

    elif query.data.startswith("set_padre:"):
        parts = query.data.split(":")
        child_ip = parts[1]
        parent_ip = parts[2]
        child_name = get_device_name_by_ip(child_ip)
        parent_name = get_device_name_by_ip(parent_ip)

        if get_device_children(child_ip):
            await query.answer("⚠️ Impossibile associare un dispositivo che è già Host Padre (gerarchia max 2 livelli).", show_alert=True)
            return

        with get_db_cursor(commit=True) as cursor:
            cursor.execute("UPDATE monitor SET parent_ip = %s WHERE IP = %s", (parent_ip, child_ip))

        scrivi_log(f"Associato Dispositivo a Padre : {child_name} ({child_ip}) -> {parent_name} ({parent_ip})")
        await query.answer(f"✅ Associato a {parent_name}!", show_alert=False)

        info_ruolo = f"🔗 <b>Host Padre:</b> {parent_name} (<code>{parent_ip}</code>)"
        msg_text = f"⚙️ <b>Gestione Host: {child_name}</b>\nIP: <code>{child_ip}</code>\n{info_ruolo}\n\nSeleziona l'azione desiderata:"
        keyboard = [
            [InlineKeyboardButton("✏️ Modifica Nome", callback_data=f"mod_nome:{child_ip}"),
             InlineKeyboardButton("🌐 Modifica IP", callback_data=f"mod_ip:{child_ip}")],
            [InlineKeyboardButton(f"🔓 Dissocia da Padre", callback_data=f"dissocia_padre:{child_ip}"),
             InlineKeyboardButton("🔄 Cambia Padre", callback_data=f"associa_padre:{child_ip}")],
            [InlineKeyboardButton("⬅️ Torna alla Lista", callback_data='modifica_dispositivo')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        try:
            await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
        except Exception:
            pass
    elif query.data == 'manutenzione_dispositivo':
        await gestisci_manutenzione(update, context)
    elif query.data == 'manutenzione':
        await menu_manutenzione(update, context)
    # Gestione delle azioni di manutenzione
    elif query.data.startswith("manut_disp:") or (query.data.startswith("manutenzione_") and len(query.data.split("_")) == 3):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        msg_text, reply_markup = build_device_maintenance_card(indirizzo_ip)
        if query and query.message:
            try:
                await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
    elif query.data.startswith("manut_temp_disp:") or (query.data.startswith("manutenzione_") and "temp_disp" in query.data):
        indirizzo_ip = query.data.split(":", 1)[1] if ":" in query.data else query.data.rsplit("_", 1)[1]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        keyboard = [
            [InlineKeyboardButton("30 Minuti", callback_data=f"manut_temp_val:30:{indirizzo_ip}"),
             InlineKeyboardButton("1 Ora", callback_data=f"manut_temp_val:60:{indirizzo_ip}"),
             InlineKeyboardButton("2 Ore", callback_data=f"manut_temp_val:120:{indirizzo_ip}")],
            [InlineKeyboardButton("⬅️ Torna al Dispositivo", callback_data=f"manut_disp:{indirizzo_ip}")]
        ]
        msg_text = f"⏲️ Durata manutenzione per <b>{html.escape(str(nome_dispositivo))}</b>:"
        reply_markup = InlineKeyboardMarkup(keyboard)
        if query and query.message:
            try:
                await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
    elif query.data.startswith("manut_act:") or (query.data.startswith("manutenzione_") and len(query.data.split("_")) == 4):
        if ":" in query.data:
            _, action, indirizzo_ip = query.data.split(":", 2)
        else:
            parts = query.data.split("_")
            action, indirizzo_ip = parts[1], parts[3]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        if action == "off":
            dispositivi_manutenzione_scadenza.pop(indirizzo_ip, None)
            save_maintenance_data(individual_expiries=dispositivi_manutenzione_scadenza)
        await manutenzione(update, context, action, nome_dispositivo, indirizzo_ip)
        toast_msg = f"🔧 Manutenzione attivata su {nome_dispositivo}" if action == "on" else f"✅ Manutenzione disattivata su {nome_dispositivo}"
        try:
            await query.answer(toast_msg, show_alert=False)
        except Exception:
            pass
        msg_text, reply_markup = build_device_maintenance_card(indirizzo_ip)
        if query and query.message:
            try:
                await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
    elif query.data.startswith("manut_temp_val:") or query.data.startswith("manut_temp_val_"):
        if ":" in query.data:
            _, minuti_str, indirizzo_ip = query.data.split(":", 2)
            minuti = int(minuti_str)
        else:
            parts = query.data.split("_")
            minuti = int(parts[3])
            indirizzo_ip = parts[5]
        nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
        scadenza = datetime.now() + timedelta(minutes=minuti)
        dispositivi_manutenzione_scadenza[indirizzo_ip] = scadenza
        save_maintenance_data(individual_expiries=dispositivi_manutenzione_scadenza)
        await manutenzione(update, context, "on", nome_dispositivo, indirizzo_ip)
        fine_orario = scadenza.strftime('%H:%M:%S')
        try:
            await query.answer(f"⏳ Manutenzione {minuti}m attivata (fine {fine_orario})", show_alert=False)
        except Exception:
            pass
        msg_text, reply_markup = build_device_maintenance_card(indirizzo_ip)
        if query and query.message:
            try:
                await query.edit_message_text(msg_text, reply_markup=reply_markup, parse_mode="HTML")
            except Exception:
                await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
        else:
            await invia_messaggio_ui(msg_text, chat_id, reply_markup=reply_markup, parse_mode="HTML")
    # Gestione della conferma di aggiunta
    elif query.data.startswith("conferma_aggiunta:") or query.data.startswith("conferma_aggiunta_"):
        conferma = "si" if "si" in query.data else "no"
        nome_dispositivo = context.user_data.get('nome_dispositivo')
        indirizzo_ip = context.user_data.get('indirizzo_ip')
        if not nome_dispositivo and "_" in query.data:
            parts = query.data.split("_")
            if len(parts) >= 5:
                nome_dispositivo, indirizzo_ip = parts[3], parts[4]

        await pulisci_messaggi_temporanei(chat_id, context)
        await pulisci_messaggi_azione(chat_id, context)

        if conferma == "si" and nome_dispositivo and indirizzo_ip:
            with get_db_cursor(commit=True) as cursor:
                query_sql = ("INSERT INTO monitor (Nome, IP, Maintenence) VALUES (%s, %s, %s)")
                cursor.execute(query_sql, (nome_dispositivo, indirizzo_ip, True))
            scrivi_log(f"Dispositivo aggiunto in manutenzione: {nome_dispositivo} - {indirizzo_ip}")
            await invia_messaggio_ui(f"✅ Dispositivo {nome_dispositivo} ({indirizzo_ip}) aggiunto con successo in stato di manutenzione!", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        else:
            await invia_messaggio_ui("Aggiunta del dispositivo annullata.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        context.user_data['azione'] = None
    elif query.data.startswith("conferma_modifica:") or query.data.startswith("conferma_modifica_"):
        conferma = "si" if "si" in query.data else "no"
        nuovo_nome = context.user_data.get('nuovo_nome')
        nuovo_indirizzo_ip = context.user_data.get('nuovo_indirizzo_ip')
        vecchio_nome = context.user_data.get('nome_dispositivo')
        vecchio_indirizzo_ip = context.user_data.get('indirizzo_ip')
        if not nuovo_nome and "_" in query.data:
            parts = query.data.split("_")
            if len(parts) >= 7:
                nuovo_nome, nuovo_indirizzo_ip, vecchio_nome, vecchio_indirizzo_ip = parts[3], parts[4], parts[5], parts[6]

        await pulisci_messaggi_temporanei(chat_id, context)
        await pulisci_messaggi_azione(chat_id, context)

        if conferma == "si":
            if nuovo_nome and nuovo_indirizzo_ip and vecchio_nome and vecchio_indirizzo_ip:
                with get_db_cursor(commit=True) as cursor:
                    if nuovo_indirizzo_ip != vecchio_indirizzo_ip:
                        cursor.execute("UPDATE monitor SET parent_ip = %s WHERE parent_ip = %s", (nuovo_indirizzo_ip, vecchio_indirizzo_ip))
                    query_sql = ("UPDATE monitor SET Nome = %s, IP = %s, Maintenence = TRUE WHERE Nome = %s AND IP = %s")
                    cursor.execute(query_sql, (nuovo_nome, nuovo_indirizzo_ip, vecchio_nome, vecchio_indirizzo_ip))
                scrivi_log(f"Modificato Dispositivo : {vecchio_nome} - {vecchio_indirizzo_ip} -> {nuovo_nome} - {nuovo_indirizzo_ip}")
                await invia_messaggio_ui(f"✅ Dispositivo {nuovo_nome} ({nuovo_indirizzo_ip}) aggiornato con successo!", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
                context.user_data['nome_dispositivo'] = nuovo_nome
            else:
                await invia_messaggio_ui("Dati per la modifica non disponibili o sessione scaduta.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        else:
            await invia_messaggio_ui("Modifica del dispositivo annullata.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        context.user_data['azione'] = None

@richiede_autorizzazione
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    cmd_id = update.message.message_id if update.message else None

    if is_private:
        sync_chat_interactions_from_disk()

    if is_private and cmd_id and _chat_interactions.get(chat_id, {}).get("cmd_id") != cmd_id:
        await pulisci_interazione_precedente(chat_id, context)
        if chat_id not in _chat_interactions:
            _chat_interactions[chat_id] = {
                "anchor_id": None,
                "cmd_id": None,
                "action_ids": [],
                "temp_ids": []
            }
        _chat_interactions[chat_id]["cmd_id"] = cmd_id
        save_chat_interactions()

    # Se l'anchor_id è assente (es. primo comando dopo riavvio o reset), invia l'intestazione che fissa la tastiera persistente
    if is_private and _chat_interactions.get(chat_id, {}).get("anchor_id") is None and update.message and update.message.text != "☑️ Start":
        nodo = get_nodo_corrente()
        anchor_msg = await update.message.reply_text(
            f"🤖 <b>HomeBot</b> | Nodo attivo: <b>{nodo}</b> (v{version})",
            reply_markup=get_custom_keyboard(),
            parse_mode="HTML"
        )
        if anchor_msg:
            _chat_interactions[chat_id]["anchor_id"] = anchor_msg.message_id
            save_chat_interactions()

    # Reset di eventuali flussi interattivi pendenti all'invio di un nuovo comando da tastiera
    context.user_data['azione'] = None
    context.user_data.pop('system_advance', None)

    text = update.message.text.strip() if update.message and update.message.text else ""

    # --- 1. COMANDI MENU PRINCIPALE ---
    if text == "🔧 Manutenzione":
        await menu_manutenzione(update, context)
    elif text == "📈 Stato Connessioni":
        await verifica_stato_connessioni(update, context)
    elif text == "📝 Log Giornaliero":
        await invia_log_giornaliero(update, context)
    elif text == "⏲️ Manutenzione Temporanea":
        await menu_manutenzione_temporanea(update, context)
    elif text == "🖥️ System Advance":  
        await system_advance_menu(update, context)
    elif text == "⚙️ Gestione Dispositivo":
        await menu_gestione_dispositivo(update, context)
    elif text in ("☑️ Start", "⬅️ Menu Principale"):
        await start(update, context)

    # --- 2. SOTTOMENU GESTIONE DISPOSITIVO ---
    elif text in ("➕ Aggiungi Dispositivo", "➕ Aggiungi"):
        await aggiungi_dispositivo_callback(update, context)
    elif text in ("✏️ Modifica Dispositivo", "✏️ Modifica"):
        await modifica_dispositivo(update, context)
    elif text in ("🗑️ Cancella Dispositivo", "🗑️ Rimuovi Dispositivo", "🗑️ Cancella"):
        await rimuovi_dispositivo(update, context)
    elif text == "👻 Modalità Invisibile":
        await mostra_menu_invisibile(update, context)
    elif text == "⬅️ Gestione Dispositivo":
        await menu_gestione_dispositivo(update, context)

    # --- 3. SOTTOMENU MANUTENZIONE ---
    elif text in ("🟢 Attiva Manutenzione", "✅ Attiva (ON)", "✅ Attiva Manutenzione"):
        if not modalita_manutenzione:
            await avvia_manutenzione(update, context)
            msg_text = "🔧 <b>Manutenzione Globale Attivata!</b>"
        else:
            msg_text = "ℹ️ La manutenzione globale è già attiva."
        await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_manutenzione_keyboard(), parse_mode="HTML")
    elif text in ("🔴 Disattiva Manutenzione", "❌ Disattiva (OFF)", "❌ Disattiva Manutenzione"):
        was_active = modalita_manutenzione
        if modalita_manutenzione:
            manutenzione_programmata_scadenza = None
            save_maintenance_data(clear_global=True)
            await termina_manutenzione(update, context)
            msg_text = "✅ <b>Manutenzione Globale Disattivata!</b>"
        else:
            msg_text = "ℹ️ La manutenzione globale è già disattivata."
        await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_manutenzione_keyboard(), parse_mode="HTML")
        if was_active:
            prompt_text, prompt_kb = build_active_single_maintenance_prompt()
            if prompt_text:
                await invia_messaggio_ui(prompt_text, chat_id, reply_markup=prompt_kb, parse_mode="HTML")
    elif text == "🔧 Manutenzione Dispositivo":
        await gestisci_manutenzione(update, context)
    elif text == "⬅️ Torna a Manutenzione":
        await menu_manutenzione(update, context)

    # --- 4. SOTTOMENU MANUTENZIONE TEMPORANEA ---
    elif text.startswith("⏱️ "):
        val_str = text.replace("⏱️ ", "").strip()
        if "30" in val_str:
            minuti = 30
        elif "1" in val_str:
            minuti = 60
        elif "2" in val_str:
            minuti = 120
        else:
            minuti = 30
        manutenzione_programmata_scadenza = datetime.now() + timedelta(minutes=minuti)
        save_maintenance_data(global_expiry=manutenzione_programmata_scadenza, global_manual=False)
        if not modalita_manutenzione:
            await avvia_manutenzione(update, context)
        fine_orario = manutenzione_programmata_scadenza.strftime('%H:%M:%S')
        msg_text = f"⏳ <b>Manutenzione temporanea attivata per {minuti} minuti</b>\n(fine prevista: ore {fine_orario})."
        await invia_messaggio_ui(msg_text, chat_id, reply_markup=get_custom_keyboard(), parse_mode="HTML")

    # --- 5. ANNULLA AZIONE / WIZARD ---
    elif text == "❌ Annulla":
        context.user_data['azione'] = None
        context.user_data.pop('system_advance', None)
        await pulisci_messaggi_temporanei(chat_id, context)
        await invia_messaggio_ui("Operazione annullata.", chat_id, reply_markup=get_custom_keyboard())

@richiede_autorizzazione
async def menu_manutenzione(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    stato_info = "Disattivata"
    if modalita_manutenzione:
        if manutenzione_programmata_scadenza:
            stato_info = f"Attiva temporanea ({format_tempo_residuo(manutenzione_programmata_scadenza)})"
        else:
            stato_info = "Attiva (Manuale)"

    azione_desc = (
        "• <b>🔴 Disattiva Manutenzione</b>: ripristina il normale monitoraggio\n"
        if modalita_manutenzione else
        "• <b>🟢 Attiva Manutenzione</b>: sospende le notifiche e gli allarmi\n"
    )
    messaggio = (
        f"🔧 <b>Gestione Manutenzione Globale</b>\n"
        f"Stato attuale: <b>{stato_info}</b>\n\n"
        f"Seleziona un'operazione dai pulsanti della tastiera in basso:\n"
        f"{azione_desc}"
        f"• <b>🔧 Manutenzione Dispositivo</b>: gestisci i singoli host\n"
        f"• <b>⬅️ Menu Principale</b>: ritorna al menu principale"
    )
    reply_markup = get_manutenzione_keyboard()
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.message.delete()
        except Exception:
            pass
    await invia_messaggio_ui(messaggio, chat_id, reply_markup=reply_markup, parse_mode="HTML")

@richiede_autorizzazione
async def menu_manutenzione_temporanea(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    testo = "Seleziona la durata desiderata dai pulsanti della tastiera in basso:"
    if modalita_manutenzione and manutenzione_programmata_scadenza:
        testo = f"Manutenzione temporanea già attiva:\n⏳ {format_tempo_residuo(manutenzione_programmata_scadenza)}\n\nPuoi reimpostare la durata dai pulsanti in basso:"

    messaggio = (
        f"⏲️ <b>Manutenzione Temporanea Globale</b>\n\n"
        f"{testo}\n"
        f"• <b>⏱️ 30 Minuti</b>\n"
        f"• <b>⏱️ 1 Ora</b>\n"
        f"• <b>⏱️ 2 Ore</b>\n"
        f"• <b>⬅️ Menu Principale</b>"
    )
    reply_markup = get_manutenzione_temporanea_keyboard()
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.message.delete()
        except Exception:
            pass
    await invia_messaggio_ui(messaggio, chat_id, reply_markup=reply_markup, parse_mode="HTML")

@richiede_autorizzazione
async def menu_gestione_dispositivo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    messaggio = (
        "⚙️ <b>Gestione Dispositivo</b>\n\n"
        "Seleziona un'operazione dai pulsanti della tastiera in basso:\n"
        "• <b>➕ Aggiungi Dispositivo</b>: inserisce un nuovo host nel monitoraggio\n"
        "• <b>✏️ Modifica Dispositivo</b>: modifica il nome o IP di un host\n"
        "• <b>🗑️ Cancella Dispositivo</b>: rimuove un host dal database\n"
        "• <b>👻 Modalità Invisibile</b>: esclude host dal ping o allarme generale\n"
        "• <b>⬅️ Menu Principale</b>: ritorna al menu principale"
    )
    reply_markup = get_gestione_dispositivo_keyboard()
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.message.delete()
        except Exception:
            pass
    await invia_messaggio_ui(messaggio, chat_id, reply_markup=reply_markup, parse_mode="HTML")

@richiede_autorizzazione
async def mostra_menu_invisibile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with get_db_cursor() as cursor:
        cursor.execute("SELECT Nome, IP, Invisibile FROM monitor ORDER BY ID")
        dispositivi = cursor.fetchall()

    if not dispositivi:
        await invia_messaggio_ui("Nessun dispositivo configurato nel sistema.", chat_id, reply_markup=get_invisibile_keyboard())
        return

    pulsanti = []
    for item in dispositivi:
        nome = item[0]
        ip = item[1]
        is_inv = item[2] if len(item) > 2 else False
        icona = "👻" if is_inv else "👁️"
        pulsanti.append(InlineKeyboardButton(f"{icona} {nome}", callback_data=f"toggle_inv:{ip}"))

    # Griglia a 2 colonne con pulsante di ritorno in solitario in basso
    keyboard = build_device_grid_keyboard(pulsanti, back_text="⬅️ Gestione Dispositivo", back_callback='gestione_dispositivo')

    messaggio = (
        "👻 <b>Modalità Invisibile per Dispositivo</b>\n\n"
        "<b>Legenda icone:</b>\n"
        "• 👻 = Dispositivo Invisibile (escluso da ping e blackout check, disponibile in System Advance)\n"
        "• 👁️ = Dispositivo Monitorato (controllo ping attivo)\n\n"
        "Tocca un dispositivo per attivare o disattivare la modalità invisibile:"
    )
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.edit_message_text(messaggio, reply_markup=keyboard, parse_mode="HTML")
            return
        except Exception:
            pass

    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    if is_private and update.message:
        try:
            anchor = await update.message.reply_text(
                "👻 <b>Modalità Invisibile</b> | Usa la griglia per commutare e la tastiera in basso per uscire:",
                reply_markup=get_invisibile_keyboard(),
                parse_mode="HTML"
            )
            if anchor:
                registra_messaggio_azione(chat_id, anchor.message_id)
        except Exception:
            pass

    await invia_messaggio_ui(messaggio, chat_id, reply_markup=keyboard, parse_mode="HTML")

@richiede_autorizzazione
async def toggle_modalita_invisibile(update: Update, context: ContextTypes.DEFAULT_TYPE, indirizzo_ip: str):
    nome_dispositivo = get_device_name_by_ip(indirizzo_ip)
    
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("SELECT Invisibile FROM monitor WHERE IP = %s", (indirizzo_ip,))
        row = cursor.fetchone()
        stato_attuale = bool(row[0]) if row else False
        nuovo_stato = not stato_attuale
        cursor.execute("UPDATE monitor SET Invisibile = %s WHERE IP = %s", (nuovo_stato, indirizzo_ip))

    if nuovo_stato:
        scrivi_log(f"Modalità Invisibile ATTIVATA: {nome_dispositivo} - {indirizzo_ip}")
    else:
        scrivi_log(f"Modalità Invisibile DISATTIVATA: {nome_dispositivo} - {indirizzo_ip}")

    # Notifica toast nativa Telegram (zero messaggi di disturbo in chat)
    if update.callback_query:
        testo_toast = f"👻 {nome_dispositivo} impostato su Invisibile" if nuovo_stato else f"👁️ {nome_dispositivo} ripristinato su Monitorato"
        await update.callback_query.answer(testo_toast, show_alert=False)
    
    # Aggiorna la griglia sul messaggio esistente
    await mostra_menu_invisibile(update, context)

@richiede_autorizzazione
async def manutenzione(update: Update, context: ContextTypes.DEFAULT_TYPE, action, nome_dispositivo, indirizzo_ip):
    with get_db_cursor(commit=True) as cursor:
        if action == "off":
            # Notifica sempre inviata al canale di notifica
            messaggio = f"Manutenzione Disattiva su {nome_dispositivo} - {indirizzo_ip}"
            if str(update.effective_chat.id) != str(config.chat_id):
                await invia_messaggio(messaggio, config.chat_id)
            scrivi_log(messaggio)

            # Aggiorna il valore di Maintenence nel database
            query = ("UPDATE monitor SET Maintenence = FALSE WHERE IP = %s")
            cursor.execute(query, (indirizzo_ip,))

        elif action == "on":
            # Notifica sempre inviata al canale di notifica
            messaggio = f"Manutenzione Attiva su {nome_dispositivo} - {indirizzo_ip}"
            if str(update.effective_chat.id) != str(config.chat_id):
                await invia_messaggio(messaggio, config.chat_id)
            scrivi_log(messaggio)

            # Aggiorna il valore di Maintenence nel database
            query = ("UPDATE monitor SET Maintenence = TRUE WHERE IP = %s")
            cursor.execute(query, (indirizzo_ip,))
       
@richiede_autorizzazione
async def gestisci_manutenzione(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global dispositivi_manutenzione_scadenza
    chat_id = update.effective_chat.id
    with get_db_cursor() as cursor:
        query = ("SELECT Nome, IP, Maintenence FROM monitor")
        cursor.execute(query)
        dispositivi = cursor.fetchall()

    pulsanti = []
    for nome, ip, in_maint in dispositivi:
        label = nome
        if in_maint:
            scadenza = dispositivi_manutenzione_scadenza.get(ip)
            if scadenza:
                rimanente = scadenza - datetime.now()
                secondi = int(rimanente.total_seconds())
                if secondi > 0:
                    minuti = secondi // 60
                    sec = secondi % 60
                    label += f" ({minuti}m {sec:02d}s)" if minuti > 0 else f" ({sec}s)"
                else:
                    label += " (Scaduto)"
            else:
                label += " (Man.)"

        pulsanti.append(InlineKeyboardButton(label, callback_data=f"manut_disp:{ip}"))

    keyboard = build_device_grid_keyboard(pulsanti, back_text="⬅️ Torna a Manutenzione", back_callback='manutenzione')

    messaggio = "Dove vuoi gestire la manutenzione?"
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.edit_message_text(messaggio, reply_markup=keyboard)
            return
        except Exception:
            pass

    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    if is_private and update.message:
        try:
            anchor = await update.message.reply_text(
                "🔧 <b>Manutenzione Dispositivo</b> | Seleziona un host o usa la tastiera per uscire:",
                reply_markup=get_sub_navigation_keyboard("manutenzione"),
                parse_mode="HTML"
            )
            if anchor:
                registra_messaggio_azione(chat_id, anchor.message_id)
        except Exception:
            pass

    await invia_messaggio_ui(messaggio, chat_id, reply_markup=keyboard)

@richiede_autorizzazione
async def system_advance_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with get_db_cursor() as cursor:
        query = ("SELECT Nome, IP, Invisibile FROM monitor")
        cursor.execute(query)
        dispositivi = cursor.fetchall()

    pulsanti = []
    for item in dispositivi:
        nome = item[0]
        ip = item[1]
        is_inv = item[2] if len(item) > 2 else False
        label = f"👻 {nome}" if is_inv else nome
        pulsanti.append(InlineKeyboardButton(label, callback_data=f"sys_adv_info:{ip}"))
    keyboard = build_device_grid_keyboard(pulsanti, back_text="⬅️ Menu Principale", back_callback='menu_principale')

    messaggio = "Seleziona il dispositivo per informazioni avanzate:"
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.edit_message_text(messaggio, reply_markup=keyboard)
            return
        except Exception:
            pass

    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    if is_private and update.message:
        try:
            anchor = await update.message.reply_text(
                "🖥️ <b>System Advance</b> | Seleziona un host o usa la tastiera per uscire:",
                reply_markup=get_system_advance_keyboard(),
                parse_mode="HTML"
            )
            if anchor:
                registra_messaggio_azione(chat_id, anchor.message_id)
        except Exception:
            pass

    await invia_messaggio_ui(messaggio, chat_id, reply_markup=keyboard)

def formatta_stato_connessioni(dev_map, is_global_maint=False, maint_reason=None, maint_expiry=None):
    """
    Formatta lo stato connessioni in layout gerarchico a 2 righe per Telegram HTML:
    - Intestazione riepilogativa con contatori (Online, Offline, Manutenzione, Invisibili)
    - Blocchi Host Padre con rami ad albero indentati (em-space) per VM e Container
    - Host autonomi attivi
    - Sezione dedicata in fondo per gli host autonomi in Modalità Invisibile
    """
    if not dev_map:
        return "📊 <b>Stato Connessioni</b>\n\nNessun dispositivo presente nel database."

    counts = {'online': 0, 'offline': 0, 'manut': 0, 'invis': 0}
    for dev in dev_map.values():
        cat = dev.get('state_cat', 'offline')
        if cat in counts:
            counts[cat] += 1

    header_lines = ["📊 <b>Stato Connessioni</b>"]
    summary_parts = [f"🟢 {counts['online']} Online", f"🔴 {counts['offline']} Offline"]
    if counts['manut'] > 0:
        summary_parts.append(f"🔧 {counts['manut']} Manut.")
    if counts['invis'] > 0:
        summary_parts.append(f"👻 {counts['invis']} Invisibili")
    header_lines.append(" · ".join(summary_parts))

    blocks = ["\n".join(header_lines)]

    if is_global_maint:
        m_lines = ["🔧 <b>Modalità Manutenzione Globale Attiva</b>"]
        if maint_reason:
            m_lines.append(f"Motivo: {html.escape(str(maint_reason))}")
        if maint_expiry:
            m_lines.append(f"⏳ {format_tempo_residuo(maint_expiry)}")
        blocks.append("\n".join(m_lines))

    def _detail_line(ip_str, detail):
        base = f"<code>{html.escape(str(ip_str))}</code>"
        return f"{base} · {html.escape(str(detail))}" if detail else base

    children_by_parent = {}
    for dev in dev_map.values():
        if dev['parent_ip'] and dev['parent_ip'] in dev_map:
            children_by_parent.setdefault(dev['parent_ip'], []).append(dev)

    roots = [dev for dev in dev_map.values() if not dev['parent_ip'] or dev['parent_ip'] not in dev_map]
    padri_con_figli = [d for d in roots if d['ip'] in children_by_parent]
    autonomi_attivi = [d for d in roots if d['ip'] not in children_by_parent and not d['invis']]
    autonomi_invisibili = [d for d in roots if d['ip'] not in children_by_parent and d['invis']]

    # 1. Blocchi Host Padre -> Figli (albero a 2 righe con spaziatura tipografica em-space)
    for padre in padri_con_figli:
        figli = children_by_parent[padre['ip']]
        p_lines = [
            f"🏢 <b>{html.escape(padre['nome'])}</b> — {padre['status_badge']}",
            f"│\u2003{_detail_line(padre['ip'], padre.get('status_detail', ''))}"
        ]
        for idx, f in enumerate(figli):
            is_last = (idx == len(figli) - 1)
            branch = "└─" if is_last else "├─"
            cont = "\u2003\u2003" if is_last else "│\u2003\u2003"
            c_icon = "📦 " if any(k in f['nome'].lower() for k in ["ct", "container", "lxc", "docker"]) else "💻 "
            p_lines.append(f"{branch} {c_icon}<b>{html.escape(f['nome'])}</b> — {f['status_badge']}")
            p_lines.append(f"{cont}{_detail_line(f['ip'], f.get('status_detail', ''))}")
        blocks.append("\n".join(p_lines))

    # 2. Host Autonomi Attivi
    if autonomi_attivi:
        auto_lines = []
        for d in autonomi_attivi:
            auto_lines.append(f"🖥️ <b>{html.escape(d['nome'])}</b> — {d['status_badge']}")
            auto_lines.append(f"\u2003{_detail_line(d['ip'], d.get('status_detail', ''))}")
        blocks.append("\n".join(auto_lines))

    # 3. Host Autonomi Invisibili (in fondo)
    if autonomi_invisibili:
        inv_lines = ["👻 <b>Modalità Invisibile</b>"]
        for d in autonomi_invisibili:
            inv_lines.append(f"🖥️ <b>{html.escape(d['nome'])}</b> — {d['status_badge']}")
            inv_lines.append(f"\u2003{_detail_line(d['ip'], d.get('status_detail', ''))}")
        blocks.append("\n".join(inv_lines))

    return "\n\n".join(blocks)

@richiede_autorizzazione
async def verifica_stato_connessioni(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global modalita_manutenzione, manutenzione_programmata_scadenza, dispositivi_manutenzione_scadenza, manutenzione_reason
    with get_db_cursor() as cursor:
        query = ("SELECT Nome, IP, Maintenence, Invisibile, parent_ip FROM monitor")
        cursor.execute(query)
        dispositivi = cursor.fetchall()

    # Mappa dei dispositivi per IP
    dev_map = {}
    for item in dispositivi:
        nome = item[0]
        ip = item[1]
        maint = item[2]
        invis = item[3] if len(item) > 3 else False
        parent_ip = item[4] if len(item) > 4 and item[4] else None
        dev_map[ip] = {
            'nome': nome,
            'ip': ip,
            'maint': maint,
            'invis': invis,
            'parent_ip': parent_ip,
            'state_cat': 'offline',
            'status_badge': '',
            'status_detail': ''
        }

    # Calcolo stato per ciascun dispositivo
    for ip, dev in dev_map.items():
        if dev['invis']:
            dev['state_cat'] = 'invis'
            dev['status_badge'] = "👻 Invisibile"
            dev['status_detail'] = "Solo System Advance"
            continue

        parent_ip = dev['parent_ip']
        parent_dev = dev_map.get(parent_ip) if parent_ip else None
        parent_maint = parent_dev and parent_dev['maint']

        if modalita_manutenzione or dev['maint'] or parent_maint:
            dev['state_cat'] = 'manut'
            dev['status_badge'] = "🔧 Manutenzione"
            scadenza_indiv = dispositivi_manutenzione_scadenza.get(ip)
            tempo_str = format_tempo_residuo(scadenza_indiv) if scadenza_indiv else ""
            detail_parts = []
            if modalita_manutenzione and dev['maint']:
                detail_parts.append("Globale + Singola")
            elif modalita_manutenzione:
                detail_parts.append("Globale")
            elif parent_maint:
                p_nome = parent_dev['nome'] if parent_dev else 'Padre'
                if dev['maint']:
                    detail_parts.append(f"ereditata da {p_nome} + Singola")
                else:
                    detail_parts.append(f"ereditata da {p_nome}")
            if tempo_str:
                detail_parts.append(tempo_str)
            dev['status_detail'] = " · ".join(detail_parts)
        else:
            print(f"Verifica connessione per {dev['nome']} ({ip})")
            is_online = await controlla_connessione(ip, skip_maintenance_check=True)
            if is_online:
                dev['state_cat'] = 'online'
                dev['status_badge'] = "🟢 Online"
            else:
                dev['state_cat'] = 'offline'
                dev['status_badge'] = "🔴 Offline"

    messaggio = formatta_stato_connessioni(
        dev_map,
        is_global_maint=modalita_manutenzione,
        maint_reason=manutenzione_reason,
        maint_expiry=manutenzione_programmata_scadenza
    )
    await invia_messaggio_ui(messaggio, update.effective_chat.id, parse_mode="HTML")

@richiede_autorizzazione
async def invia_log_giornaliero(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await invia_log_corrente(chat_id)

@richiede_autorizzazione
async def aggiungi_dispositivo_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    context.user_data['azione'] = 'aggiungi_dispositivo_nome'
    await invia_messaggio_ui(
        "➕ <b>Aggiungi Dispositivo</b>\n\nInserisci il nome del dispositivo (oppure premi ❌ Annulla):",
        chat_id,
        reply_markup=get_annulla_keyboard(),
        parse_mode="HTML",
        is_temp=True
    )

@richiede_autorizzazione
async def invia_info_avanzate(update: Update, context: ContextTypes.DEFAULT_TYPE, nome_dispositivo, indirizzo_ip):
    chat_id = update.effective_chat.id
    # Chiedi sempre l'username prima di tentare la connessione
    context.user_data['system_advance'] = {
        'fase': 'username',
        'nome_dispositivo': nome_dispositivo,
        'indirizzo_ip': indirizzo_ip
    }
    await invia_messaggio_ui(
        f"🖥️ <b>System Advance ({nome_dispositivo})</b>\n\nInserisci l'username per la connessione SSH (oppure premi ❌ Annulla):",
        chat_id,
        reply_markup=get_annulla_keyboard(),
        parse_mode="HTML",
        is_temp=True
    )

def is_valid_ip_or_host(target):
    """
    Verifica se il target inserito è un indirizzo IP valido (IPv4/IPv6)
    oppure un hostname/FQDN conforme allo standard RFC 1123.
    """
    if not target or not isinstance(target, str):
        return False
    target = target.strip()
    try:
        ipaddress.ip_address(target)
        return True
    except ValueError:
        pass

    # Regex validazione hostname / dominio locale / FQDN
    hostname_regex = re.compile(
        r'^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)*[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$'
    )
    return bool(len(target) <= 253 and hostname_regex.match(target))

@richiede_autorizzazione
async def gestisci_azione(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    if is_private and update.message:
        registra_messaggio_temporaneo(chat_id, update.message.message_id)

    # Intercetta comandi di annullamento o ritorno dalla tastiera durante wizard
    if update.message and update.message.text in ("❌ Annulla", "⬅️ Menu Principale", "⬅️ Gestione Dispositivo", "⬅️ Torna a Manutenzione"):
        context.user_data['azione'] = None
        context.user_data.pop('system_advance', None)
        await pulisci_messaggi_temporanei(chat_id, context)
        await pulisci_messaggi_azione(chat_id, context)
        if update.message.text == "⬅️ Menu Principale":
            await start(update, context)
        elif update.message.text == "⬅️ Torna a Manutenzione":
            await menu_manutenzione(update, context)
        else:
            await menu_gestione_dispositivo(update, context)
        return

    azione = context.user_data.get('azione')
    if azione == 'aggiungi_dispositivo_nome':
        nome_dispositivo = update.message.text
        context.user_data['nome_dispositivo'] = nome_dispositivo
        context.user_data['azione'] = 'aggiungi_dispositivo_indirizzo'
        await invia_messaggio_ui("Inserisci l'indirizzo IP o l'hostname del dispositivo (es. 192.168.1.100 o nas.local):", chat_id, reply_markup=get_annulla_keyboard(), is_temp=True)
    elif azione == 'aggiungi_dispositivo_indirizzo':
        indirizzo_ip = update.message.text.strip()
        nome_dispositivo = context.user_data.get('nome_dispositivo')

        # Verifica se l'indirizzo IP o hostname è valido
        if not is_valid_ip_or_host(indirizzo_ip):
            await invia_messaggio_ui("⚠️ Indirizzo IP o Hostname non valido. Riprova:", chat_id, reply_markup=get_annulla_keyboard(), is_temp=True)
            return

        # Verifica se l'indirizzo IP è già presente nel database
        with get_db_cursor() as cursor:
            query = ("SELECT * FROM monitor WHERE IP = %s")
            cursor.execute(query, (indirizzo_ip,))
            result = cursor.fetchone()

        if result:
            await pulisci_messaggi_temporanei(chat_id, context)
            await pulisci_messaggi_azione(chat_id, context)
            await invia_messaggio_ui(f"⚠️ Il dispositivo con l'indirizzo IP {indirizzo_ip} è già presente nel database.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
            context.user_data['azione'] = None
            return

        # Esegui un ping all'indirizzo IP
        if await controlla_connessione(indirizzo_ip):
            stato_manutenzione = False
            with get_db_cursor(commit=True) as cursor:
                query = ("INSERT INTO monitor (Nome, IP, Maintenence) VALUES (%s, %s, %s)")
                cursor.execute(query, (nome_dispositivo, indirizzo_ip, stato_manutenzione))

            scrivi_log(f"Aggiunto Dispositivo : {nome_dispositivo} - {indirizzo_ip}")
            await pulisci_messaggi_temporanei(chat_id, context)
            await pulisci_messaggi_azione(chat_id, context)
            await invia_messaggio_ui(f"✅ Dispositivo {nome_dispositivo} ({indirizzo_ip}) aggiunto con successo!", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
            context.user_data['azione'] = None
            return
        else:
            keyboard = [
                [InlineKeyboardButton("Sì", callback_data="conferma_aggiunta:si"),
                 InlineKeyboardButton("No", callback_data="conferma_aggiunta:no")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await invia_messaggio_ui(f"⚠️ Connessione fallita con {nome_dispositivo} ({indirizzo_ip}). Vuoi aggiungerlo comunque al database in stato di manutenzione?", chat_id, reply_markup=reply_markup, is_temp=True)
            return

    elif azione == 'modifica_nome':
        nuovo_nome = update.message.text
        context.user_data['nuovo_nome'] = nuovo_nome
        context.user_data['azione'] = 'modifica_indirizzo_nome'
        await invia_messaggio_ui("Inserisci il nuovo indirizzo IP o hostname del dispositivo:", chat_id, reply_markup=get_annulla_keyboard(), is_temp=True)

    elif azione == 'modifica_indirizzo_nome':
        nuovo_indirizzo_ip = update.message.text.strip()
        vecchio_nome = context.user_data.get('nome_dispositivo')
        vecchio_indirizzo_ip = context.user_data.get('indirizzo_ip')
        nuovo_nome = context.user_data.get('nuovo_nome')

        # Verifica se l'indirizzo IP o hostname è valido
        if not is_valid_ip_or_host(nuovo_indirizzo_ip):
            await invia_messaggio_ui("⚠️ Indirizzo IP o Hostname non valido. Riprova:", chat_id, reply_markup=get_annulla_keyboard(), is_temp=True)
            return

        # Verifica se l'indirizzo IP è lo stesso di quello già presente
        if nuovo_indirizzo_ip == vecchio_indirizzo_ip:
            # Aggiorna il dispositivo nel database
            with get_db_cursor(commit=True) as cursor:
                query = ("UPDATE monitor SET Nome = %s WHERE Nome = %s AND IP = %s")
                cursor.execute(query, (nuovo_nome, vecchio_nome, vecchio_indirizzo_ip))

            scrivi_log(f"Modificato Dispositivo : {vecchio_nome} - {vecchio_indirizzo_ip} -> {nuovo_nome} - {vecchio_indirizzo_ip}")
            await pulisci_messaggi_temporanei(chat_id, context)
            await pulisci_messaggi_azione(chat_id, context)
            await invia_messaggio_ui(f"✅ Dispositivo {nuovo_nome} ({vecchio_indirizzo_ip}) aggiornato con successo!", chat_id, reply_markup=get_gestione_dispositivo_keyboard())

            context.user_data['nome_dispositivo'] = nuovo_nome
            context.user_data['azione'] = None
            return
        else:
            # Verifica se l'indirizzo IP è già presente nel database
            with get_db_cursor() as cursor:
                query = ("SELECT * FROM monitor WHERE IP = %s")
                cursor.execute(query, (nuovo_indirizzo_ip,))
                result = cursor.fetchone()

            if result:
                dispositivo_esistente = result[1]
                await pulisci_messaggi_temporanei(chat_id, context)
                await pulisci_messaggi_azione(chat_id, context)
                await invia_messaggio_ui(f"⚠️ Il dispositivo '{dispositivo_esistente}' con l'indirizzo IP {nuovo_indirizzo_ip} è già presente nel database.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
                context.user_data['nome_dispositivo'] = vecchio_nome
                context.user_data['azione'] = None
                return

            # Esegui un ping all'indirizzo IP
            if await controlla_connessione(nuovo_indirizzo_ip):
                stato_manutenzione = False
                with get_db_cursor(commit=True) as cursor:
                    cursor.execute("UPDATE monitor SET parent_ip = %s WHERE parent_ip = %s", (nuovo_indirizzo_ip, vecchio_indirizzo_ip))
                    query = ("UPDATE monitor SET Nome = %s, IP = %s, Maintenence = %s WHERE Nome = %s AND IP = %s")
                    cursor.execute(query, (nuovo_nome, nuovo_indirizzo_ip, stato_manutenzione, vecchio_nome, vecchio_indirizzo_ip))

                scrivi_log(f"Modificato Dispositivo : {vecchio_nome} - {vecchio_indirizzo_ip} -> {nuovo_nome} - {nuovo_indirizzo_ip}")
                await pulisci_messaggi_temporanei(chat_id, context)
                await pulisci_messaggi_azione(chat_id, context)
                await invia_messaggio_ui(f"✅ Dispositivo {nuovo_nome} ({nuovo_indirizzo_ip}) aggiornato con successo!", chat_id, reply_markup=get_gestione_dispositivo_keyboard())

                context.user_data['nome_dispositivo'] = nuovo_nome
                context.user_data['azione'] = None
                return
            else:
                context.user_data['nuovo_nome'] = nuovo_nome
                context.user_data['nuovo_indirizzo_ip'] = nuovo_indirizzo_ip
                keyboard = [
                    [InlineKeyboardButton("Sì", callback_data="conferma_modifica:si"),
                     InlineKeyboardButton("No", callback_data="conferma_modifica:no")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await invia_messaggio_ui(f"⚠️ Connessione fallita con {nuovo_nome} ({nuovo_indirizzo_ip}). Vuoi aggiornare il database in stato di manutenzione?", chat_id, reply_markup=reply_markup, is_temp=True)
                return

    elif azione == 'modifica_nome_solo':
        nuovo_nome = update.message.text.strip()
        vecchio_nome = context.user_data.get('nome_dispositivo')
        indirizzo_ip = context.user_data.get('indirizzo_ip')

        with get_db_cursor(commit=True) as cursor:
            cursor.execute("UPDATE monitor SET Nome = %s WHERE IP = %s", (nuovo_nome, indirizzo_ip))

        scrivi_log(f"Modificato Nome Dispositivo : {vecchio_nome} -> {nuovo_nome} ({indirizzo_ip})")
        await pulisci_messaggi_temporanei(chat_id, context)
        await pulisci_messaggi_azione(chat_id, context)
        await invia_messaggio_ui(f"✅ Dispositivo aggiornato con successo: <b>{nuovo_nome}</b> ({indirizzo_ip})!", chat_id, reply_markup=get_gestione_dispositivo_keyboard(), parse_mode="HTML")

        context.user_data['nome_dispositivo'] = nuovo_nome
        context.user_data['azione'] = None
        return

    elif azione == 'modifica_ip_diretta':
        nuovo_indirizzo_ip = update.message.text.strip()
        nome_dispositivo = context.user_data.get('nome_dispositivo')
        vecchio_indirizzo_ip = context.user_data.get('indirizzo_ip')

        if not is_valid_ip_or_host(nuovo_indirizzo_ip):
            await invia_messaggio_ui("⚠️ Indirizzo IP o Hostname non valido. Riprova (oppure premi ❌ Annulla):", chat_id, reply_markup=get_annulla_keyboard(), is_temp=True)
            return

        if nuovo_indirizzo_ip == vecchio_indirizzo_ip:
            await pulisci_messaggi_temporanei(chat_id, context)
            await pulisci_messaggi_azione(chat_id, context)
            await invia_messaggio_ui(f"ℹ️ L'indirizzo IP inserito è invariato ({nuovo_indirizzo_ip}).", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
            context.user_data['azione'] = None
            return

        with get_db_cursor() as cursor:
            cursor.execute("SELECT Nome FROM monitor WHERE IP = %s", (nuovo_indirizzo_ip,))
            if cursor.fetchone():
                await invia_messaggio_ui(f"⚠️ Un dispositivo con indirizzo IP {nuovo_indirizzo_ip} è già presente nel database. Riprova con un altro:", chat_id, reply_markup=get_annulla_keyboard(), is_temp=True)
                return

        with get_db_cursor(commit=True) as cursor:
            cursor.execute("UPDATE monitor SET parent_ip = %s WHERE parent_ip = %s", (nuovo_indirizzo_ip, vecchio_indirizzo_ip))
            cursor.execute("UPDATE monitor SET IP = %s WHERE IP = %s", (nuovo_indirizzo_ip, vecchio_indirizzo_ip))

        scrivi_log(f"Modificato IP Dispositivo : {nome_dispositivo} ({vecchio_indirizzo_ip} -> {nuovo_indirizzo_ip})")
        await pulisci_messaggi_temporanei(chat_id, context)
        await pulisci_messaggi_azione(chat_id, context)
        await invia_messaggio_ui(f"✅ Indirizzo IP per <b>{nome_dispositivo}</b> aggiornato in <code>{nuovo_indirizzo_ip}</code>!", chat_id, reply_markup=get_gestione_dispositivo_keyboard(), parse_mode="HTML")

        context.user_data['indirizzo_ip'] = nuovo_indirizzo_ip
        context.user_data['azione'] = None
        return

    if 'system_advance' in context.user_data:
        fase = context.user_data['system_advance']['fase']
        if fase == 'username':
            context.user_data['system_advance']['username'] = update.message.text
            context.user_data['system_advance']['fase'] = 'tentativo_chiave'
            nome_dispositivo = context.user_data['system_advance']['nome_dispositivo']
            indirizzo_ip = context.user_data['system_advance']['indirizzo_ip']
            username = context.user_data['system_advance']['username']

            # Prima di chiedere la password, verifica se esiste una password salvata
            password_salvata = None
            if indirizzo_ip in credenziali:
                if credenziali[indirizzo_ip]["username"] == username:
                    password_salvata = credenziali[indirizzo_ip]["password"]

            if password_salvata:
                # Tenta la connessione con la password salvata
                result = await esegui_system_advance(update, nome_dispositivo, indirizzo_ip, username, password_salvata, chiedi_password=False)
                if result == "auth_failed_windows":
                    context.user_data['system_advance']['fase'] = 'windows'
                    await invia_messaggio_ui("Autenticazione SSH fallita. Vuoi provare l'autenticazione Windows?\nRispondi con 'si' per continuare o 'no' per annullare.", chat_id, is_temp=True)
                elif result == "auth_failed":
                    # Connessione fallita, chiedi la password all'utente
                    context.user_data['system_advance']['fase'] = 'password'
                    await invia_messaggio_ui("Connessione tramite chiave SSH e password salvata fallita.\nInserisci la password per la connessione SSH:", chat_id, is_temp=True)
                else:
                    # Connessione riuscita, elimina il contesto
                    del context.user_data['system_advance']
            else:
                # Nessuna password salvata, prova con la chiave SSH
                result = await esegui_system_advance(update, nome_dispositivo, indirizzo_ip, username, None, chiedi_password=True)
                if result == "auth_failed":
                    context.user_data['system_advance']['fase'] = 'password'
                    await invia_messaggio_ui("Connessione tramite chiave SSH fallita.\nInserisci la password per la connessione SSH:", chat_id, is_temp=True)
                else:
                    del context.user_data['system_advance']
            return
        elif fase == 'password':
            username = context.user_data['system_advance']['username']
            password = update.message.text
            try:
                await update.message.delete()
            except Exception:
                pass
            nome_dispositivo = context.user_data['system_advance']['nome_dispositivo']
            indirizzo_ip = context.user_data['system_advance']['indirizzo_ip']
            # Prova SSH con password
            result = await esegui_system_advance(update, nome_dispositivo, indirizzo_ip, username, password, chiedi_password=False)
            if result == "auth_failed_windows":
                context.user_data['system_advance']['fase'] = 'windows'
                await invia_messaggio_ui("Autenticazione SSH fallita. Vuoi provare l'autenticazione Windows?\nRispondi con 'si' per continuare o 'no' per annullare.", chat_id, is_temp=True)
            else:
                del context.user_data['system_advance']
            return
        elif fase == 'windows':
            risposta = update.message.text.strip().lower()
            if risposta == 'si':
                await invia_messaggio_ui("Inserisci il nome utente Windows (es. NOMEPC\\utente):", chat_id, is_temp=True)
                context.user_data['system_advance']['fase'] = 'windows_username'
            else:
                await pulisci_messaggi_temporanei(chat_id, context)
                await pulisci_messaggi_azione(chat_id, context)
                await invia_messaggio_ui("Operazione annullata.", chat_id)
                del context.user_data['system_advance']
            return
        elif fase == 'windows_username':
            context.user_data['system_advance']['windows_username'] = update.message.text
            await invia_messaggio_ui("Inserisci la password Windows:", chat_id, is_temp=True)
            context.user_data['system_advance']['fase'] = 'windows_password'
            return
        elif fase == 'windows_password':
            nome_dispositivo = context.user_data['system_advance']['nome_dispositivo']
            indirizzo_ip = context.user_data['system_advance']['indirizzo_ip']
            username = context.user_data['system_advance']['windows_username']
            password = update.message.text
            try:
                await update.message.delete()
            except Exception:
                pass
            # Prova SSH con credenziali Windows
            await esegui_system_advance(update, nome_dispositivo, indirizzo_ip, username, password, chiedi_password=False)
            del context.user_data['system_advance']
            return

def _esegui_system_advance_sync(chat_id, nome_dispositivo, indirizzo_ip, username, password, chiedi_password):
    # Questa funzione contiene la logica bloccante SSH di esegui_system_advance
    # Ritorna messaggi da inviare o status code
    messaggi_da_inviare = []
    status = "ok"
    ssh = None

    try:
        ssh = paramiko.SSHClient()
        ssh.load_system_host_keys()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        if password is None:
            ssh.connect(indirizzo_ip, username=username, timeout=5)
        else:
            ssh.connect(indirizzo_ip, username=username, password=password, timeout=5)

        stdin, stdout, stderr = ssh.exec_command('uname', timeout=5)
        os_type = stdout.read().decode(errors="ignore").strip().lower()
        is_windows = not os_type or "windows" in os_type or "windows_nt" in os_type

        # Carica fs_monitor da config.py (già importato globalmente o passato come argomento se serve)
        # fs_monitor è in config.py che è importato
        # Usa getattr per sicurezza
        fs_monitor = getattr(config, 'fs_monitor', {})

        if is_windows:
            # UPTIME
            stdin, stdout, stderr = ssh.exec_command(
                'powershell -Command "(Get-CimInstance Win32_OperatingSystem).LastBootUpTime"', timeout=10)
            output = stdout.read().decode(errors="ignore").strip()
            match = re.search(r'(\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2})', output)
            data_avvio = match.group(1) if match else output or "dato non disponibile"
            messaggi_da_inviare.append(
                f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n"
                f"Online da: `{data_avvio}`")

            # RAM
            stdin, stdout, stderr = ssh.exec_command(
                'powershell -Command "$mem = Get-CimInstance Win32_OperatingSystem; $mem.TotalVisibleMemorySize, $mem.FreePhysicalMemory"', timeout=10)
            output = stdout.read().decode(errors="ignore").strip()
            if output:
                try:
                    total, free = map(lambda x: int(x) / 1024 / 1024, output.split())
                    used = total - free
                    msg = f"Memoria Totale: {total:.2f} GB\n" \
                          f"Libera: {free:.2f} GB\n" \
                          f"Usata: {used:.2f} GB\n" \
                          f"SWAP: N/D"
                except Exception:
                    msg = "Dati RAM non disponibili"
            else:
                msg = "Dati RAM non disponibili"
            messaggi_da_inviare.append(f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n{msg}")

            # CPU Usage migliorato (con fallback completo)
            cpu_usage = None
            try:
                # Metodo 1: Get-CimInstance (Windows 11)
                stdin, stdout, stderr = ssh.exec_command(
                    "powershell -Command \"$cpu = Get-CimInstance Win32_Processor; $cpu.LoadPercentage\"", timeout=10)
                cpu_output = stdout.read().decode(errors="ignore").strip()
                cpu_values = [float(x.strip()) for x in cpu_output.split() if x.strip().replace('.', '', 1).isdigit()]
                if cpu_values:
                    cpu_usage = sum(cpu_values) / len(cpu_values)
                else:
                    # Metodo 2: Get-Counter (Windows 10/11 compatibile)
                    stdin, stdout, stderr = ssh.exec_command(
                        "powershell -Command \"(Get-Counter '\\\\Processor(_Total)\\% Processor Time').CounterSamples.CookedValue\"", timeout=15)
                    cpu_output = stdout.read().decode(errors="ignore").strip()
                    if cpu_output:
                        cpu_usage = float(cpu_output)
                    else:
                        # Metodo 3: typeperf (ultimo fallback)
                        stdin, stdout, stderr = ssh.exec_command(
                            "powershell -Command \"typeperf '\\\\Processor(_Total)\\% Processor Time' -sc 1\"", timeout=15)
                        cpu_output = stdout.read().decode(errors="ignore").strip()
                        match = re.search(r'(\d+\.\d+),$', cpu_output, re.MULTILINE)
                        if match:
                            cpu_usage = float(match.group(1))
            except Exception as e:
                logging.error("Errore CPU: %s", repr(e))
            cpu_msg = f"CPU Usage: {cpu_usage:.2f}%" if cpu_usage is not None else "CPU Usage: dati non disponibili"
            messaggi_da_inviare.append(f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n{cpu_msg}")

            # PROCESSI (Top 10 per CPU + RAM)
            stdin, stdout, stderr = ssh.exec_command(
                'powershell -Command "Get-Process | Select-Object Name, Id, WorkingSet, CPU | Sort-Object { $_.CPU + $_.WorkingSet } -Descending | Select-Object -First 10 | ConvertTo-Json"',
                timeout=15
            )
            output = stdout.read().decode(errors="ignore").strip()
            error = stderr.read().decode(errors="ignore").strip()
            if error:
                logging.error(f"[Errore PowerShell]: {error}")
            if not output:
                msg_proc = "Dati non disponibili"
            else:
                try:
                    processes = json.loads(output)
                    if isinstance(processes, dict):
                        processes = [processes]
                    msg_proc = "Top 10 processi per uso combinato di CPU e RAM:\n"
                    for p in processes:
                        name = p["Name"]
                        pid = p["Id"]
                        mem = int(p["WorkingSet"])
                        cpu = float(p["CPU"])
                        msg_proc += f"{name} (PID {pid}) - RAM: {mem / (1024 ** 3):.2f} GB | CPU: {cpu:.2f}s\n"
                except Exception as e:
                    logging.error(f"[Errore parsing JSON]: {e}")
                    msg_proc = "Dati non disponibili"
            messaggi_da_inviare.append(f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n{msg_proc}")

            # DISCO (con filtro su fs_monitor)
            fs_to_monitor = fs_monitor.get(indirizzo_ip, None)
            command = (
                'powershell -Command "Get-CimInstance Win32_LogicalDisk -Filter \\\"DriveType=3\\\" | '
                'ForEach-Object { \\\"$($_.DeviceID), $($_.Size), $($_.FreeSpace)\\\" }"'
            )
            stdin, stdout, stderr = ssh.exec_command(command, timeout=10)
            output = stdout.read().decode(errors="ignore").strip()
            lines = output.splitlines()
            msg_disco = "Spazio disco (GB):\n"
            for line in lines:
                if "," in line:
                    try:
                        drive, size, free = map(str.strip, line.split(",", 2))
                        if fs_to_monitor is None or drive in fs_to_monitor:
                            size_gb = int(size) / (1024 ** 3)
                            free_gb = int(free) / (1024 ** 3)
                            used_gb = size_gb - free_gb
                            msg_disco += f"{drive}: Totale {size_gb:.2f} GB | Usato {used_gb:.2f} GB | Libero {free_gb:.2f} GB\n"
                    except Exception as e:
                        logging.error("Errore parsing disco: %s", repr(e))
                        continue
            if msg_disco.strip() == "Spazio disco (GB):":
                msg_disco += "Nessun disco rilevato o dati non disponibili"
            messaggi_da_inviare.append(f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n{msg_disco}")

        else:
            # Parte Linux
            stdin, stdout, stderr = ssh.exec_command("uptime -s", timeout=10)
            output = stdout.read().decode(errors="ignore").strip() or stderr.read().decode(errors="ignore").strip()
            messaggi_da_inviare.append(
                f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n"
                f"Online da: `{output or 'dato non disponibile'}`")

            stdin, stdout, stderr = ssh.exec_command("top -bn1 | grep '%Cpu(s)'", timeout=10)
            cpu_output = stdout.read().decode(errors="ignore").strip()
            cpu_usage = None
            if cpu_output:
                match = re.search(r'(\d+\.\d+)\s*id', cpu_output)
                if match:
                    try:
                        idle = float(match.group(1))
                        cpu_usage = 100.0 - idle
                    except Exception:
                        cpu_usage = None
            if cpu_usage is not None:
                cpu_msg = f"CPU Usage: {cpu_usage:.2f}%"
            else:
                cpu_msg = "CPU Usage: dati non disponibili"
            stdin, stdout, stderr = ssh.exec_command("free -h", timeout=10)
            ram_output = stdout.read().decode(errors="ignore").strip() or stderr.read().decode(errors="ignore").strip()
            messaggi_da_inviare.append(
                f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n"
                f"{ram_output or 'Dati RAM non disponibili'}\n"
                f"{cpu_msg}")

            stdin, stdout, stderr = ssh.exec_command("ps aux --sort=-%mem | head -n 11", timeout=10)
            proc_output = stdout.read().decode(errors="ignore").strip() or stderr.read().decode(errors="ignore").strip()
            messaggi_da_inviare.append(
                f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n"
                f"Top 10 processi:\n"
                f"```\n{proc_output or 'Dati non disponibili'}\n```")

            # DISCO (con filtro su fs_monitor)
            fs_to_monitor = fs_monitor.get(indirizzo_ip, None)
            if fs_to_monitor is None:
                stdin, stdout, stderr = ssh.exec_command("df -h", timeout=10)
                output = stdout.read().decode(errors="ignore").strip()
            else:
                fs_list = [fs.strip() for fs in fs_to_monitor.split(",")]
                pattern = '|'.join(map(lambda x: re.escape(x), fs_list))
                command = f"df -h | grep -E '{pattern}'"
                stdin, stdout, stderr = ssh.exec_command(command, timeout=10)
                output = stdout.read().decode(errors="ignore").strip()
                error = stderr.read().decode(errors="ignore").strip()
                if error and not output:
                    output = error  # Mostra l'errore ma non blocca

            messaggi_da_inviare.append(
                f"🖥️ *{nome_dispositivo}* ({indirizzo_ip})\n"
                f"Spazio disco:\n"
                f"```\n{output or 'Dati non disponibili'}\n```")

    except paramiko.AuthenticationException:
        if chiedi_password:
            status = "auth_failed"
        else:
            if "\\" not in username and "@" not in username:
                status = "auth_failed_windows"
            else:
                messaggi_da_inviare.append("Autenticazione SSH fallita anche con credenziali Windows.")
    except Exception as e:
        logging.error("Eccezione SSH: %s", repr(e))
        if "timed out" in str(e).lower():
            messaggi_da_inviare.append(
                "Errore di timeout nella connessione SSH.\n"
                "Se il dispositivo è Windows, verifica che il servizio OpenSSH sia attivo e la porta 22 sia raggiungibile.\n"
                "Per abilitare SSH su Windows:\n"
                "1. Apri 'Servizi' e avvia 'OpenSSH Server'.\n"
                "2. Assicurati che la porta 22 sia aperta nel firewall."
            )
        else:
            messaggi_da_inviare.append(f"Errore SSH: {repr(e)}")
    finally:
        if ssh:
            try:
                ssh.close()
            except Exception:
                pass

    return status, messaggi_da_inviare

# Modifica la funzione esegui_system_advance per distinguere errore Windows
async def esegui_system_advance(update, nome_dispositivo, indirizzo_ip, username, password, chiedi_password=True):
    chat_id = update.effective_chat.id
    loop = asyncio.get_running_loop()

    await invia_messaggio_ui(f"⏳ Elaborazione in corso per {nome_dispositivo}...", chat_id, is_temp=True)

    # Esegui la parte bloccante in un executor
    status, messaggi = await loop.run_in_executor(
        executor,
        _esegui_system_advance_sync,
        chat_id, nome_dispositivo, indirizzo_ip, username, password, chiedi_password
    )

    if status not in ("auth_failed", "auth_failed_windows"):
        await pulisci_messaggi_temporanei(chat_id)
        await pulisci_messaggi_azione(chat_id)
        for msg in messaggi:
            await invia_messaggio_ui(msg, chat_id, is_action=True)

    return status

@richiede_autorizzazione
async def rimuovi_dispositivo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with get_db_cursor() as cursor:
        query = ("SELECT Nome, IP FROM monitor")
        cursor.execute(query)
        dispositivi = cursor.fetchall()

    if not dispositivi:
        await invia_messaggio_ui("Nessun dispositivo presente nel database.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        return

    pulsanti = []
    for dispositivo in dispositivi:
        pulsanti.append(InlineKeyboardButton(dispositivo[0], callback_data=f"rimuovi:{dispositivo[1]}"))
    keyboard = build_device_grid_keyboard(pulsanti, back_text="⬅️ Gestione Dispositivo", back_callback='gestione_dispositivo')

    messaggio = "🗑️ <b>Cancella Dispositivo</b>\n\nSeleziona il dispositivo da rimuovere:"
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.edit_message_text(messaggio, reply_markup=keyboard, parse_mode="HTML")
            return
        except Exception:
            pass

    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    if is_private and update.message:
        try:
            anchor = await update.message.reply_text(
                "🗑️ <b>Cancella Dispositivo</b> | Seleziona un host o usa la tastiera per uscire:",
                reply_markup=get_sub_navigation_keyboard("gestione"),
                parse_mode="HTML"
            )
            if anchor:
                registra_messaggio_azione(chat_id, anchor.message_id)
        except Exception:
            pass

    await invia_messaggio_ui(messaggio, chat_id, reply_markup=keyboard, parse_mode="HTML")

async def cancella_dispositivo_async(nome_dispositivo, indirizzo_ip):
    with get_db_cursor(commit=True) as cursor:
        cursor.execute("UPDATE monitor SET parent_ip = NULL WHERE parent_ip = %s", (indirizzo_ip,))
        query = ("DELETE FROM monitor WHERE Nome = %s AND IP = %s")
        cursor.execute(query, (nome_dispositivo, indirizzo_ip))

    scrivi_log(f"Rimosso Dispositivo : {nome_dispositivo} - {indirizzo_ip}")

@richiede_autorizzazione
async def modifica_dispositivo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    with get_db_cursor() as cursor:
        query = ("SELECT Nome, IP FROM monitor")
        cursor.execute(query)
        dispositivi = cursor.fetchall()

    if not dispositivi:
        await invia_messaggio_ui("Nessun dispositivo presente nel database.", chat_id, reply_markup=get_gestione_dispositivo_keyboard())
        return

    pulsanti = []
    for dispositivo in dispositivi:
        pulsanti.append(InlineKeyboardButton(dispositivo[0], callback_data=f"modifica:{dispositivo[1]}"))
    keyboard = build_device_grid_keyboard(pulsanti, back_text="⬅️ Gestione Dispositivo", back_callback='gestione_dispositivo')

    messaggio = "✏️ <b>Modifica Dispositivo</b>\n\nSeleziona il dispositivo da modificare:"
    if update.callback_query and update.callback_query.message:
        try:
            await update.callback_query.edit_message_text(messaggio, reply_markup=keyboard, parse_mode="HTML")
            return
        except Exception:
            pass

    is_private = (update.effective_chat and update.effective_chat.type == "private") or (str(chat_id) != str(getattr(config, 'chat_id', '')))
    if is_private and update.message:
        try:
            anchor = await update.message.reply_text(
                "✏️ <b>Modifica Dispositivo</b> | Seleziona un host o usa la tastiera per uscire:",
                reply_markup=get_sub_navigation_keyboard("gestione"),
                parse_mode="HTML"
            )
            if anchor:
                registra_messaggio_azione(chat_id, anchor.message_id)
        except Exception:
            pass

    await invia_messaggio_ui(messaggio, chat_id, reply_markup=keyboard, parse_mode="HTML")

async def monitoraggio():
    global allarme_attivo, manutenzione_programmata_scadenza, dispositivi_manutenzione_scadenza, modalita_manutenzione, report_pending_date, manutenzione_reason, last_monitor_heartbeat
    tutti_offline = False
    stato_precedente_connessioni = {}
    consecutive_failures = {}
    consecutive_successes = {}
    ultima_notifica = {}  # Dizionario per tenere traccia dell'ultimo momento in cui è stata inviata una notifica
    parent_recovery_times = {}  # Mappa parent_ip -> timestamp per grace period di avvio

    # Variabili per controllo aggiornamenti
    next_update_check = datetime.now()
    last_notified_remote_version = None

    while True:
        try:
            last_monitor_heartbeat = time.time()
            # Parametri di tolleranza e intervallo (configurabili da config.py con fallback)
            check_interval = getattr(config, 'CHECK_INTERVAL', 30)
            offline_threshold = getattr(config, 'OFFLINE_THRESHOLD', 5)
            online_threshold = getattr(config, 'ONLINE_THRESHOLD', 3)
            tempo_notifica_dispositivo = getattr(config, 'TEMPO_NOTIFICA_DISPOSITIVO', 1800)  # 30 minuti
            parent_recovery_grace_period = getattr(config, 'PARENT_RECOVERY_GRACE_PERIOD', 180)  # 3 minuti (boot grace period)

            # Sincronizzazione stato manutenzione da file (per modifiche esterne/Ansible)
            ext_global_expiry, ext_indiv_expiries, ext_global_manual, ext_reason = load_maintenance_data()

            # Se lo stato manuale globale è cambiato esternamente
            if ext_global_manual != (modalita_manutenzione and not manutenzione_programmata_scadenza):
                if ext_global_manual:
                    await avvia_manutenzione(None, None, reason=ext_reason)
                elif not ext_global_expiry:
                    await termina_manutenzione_logic()

            # Aggiorna variabili locali
            manutenzione_programmata_scadenza = ext_global_expiry
            dispositivi_manutenzione_scadenza = ext_indiv_expiries
            manutenzione_reason = ext_reason
            if ext_global_expiry or ext_global_manual:
                modalita_manutenzione = True
            else:
                modalita_manutenzione = False

            # Controllo aggiornamenti periodico (ogni 4 ore o all'avvio)
            if datetime.now() >= next_update_check:
                try:
                    latest_remote, is_new = await asyncio.get_running_loop().run_in_executor(
                        executor, check_new_release, version
                    )
                    if is_new and latest_remote != last_notified_remote_version:
                        scrivi_log(f"Rilevata nuova versione: {latest_remote} (versione attuale: {version})")
                        await invia_messaggio(
                            f"⚠️ Nuova versione disponibile: {latest_remote}\nVersione attuale: {version}",
                            config.chat_id
                        )
                        last_notified_remote_version = latest_remote
                except Exception as e:
                    print(f"Errore controllo aggiornamenti in monitoraggio: {e}")

                # Prossimo controllo tra 4 ore
                next_update_check = datetime.now() + timedelta(hours=4)

            # Controllo scadenza manutenzione temporanea globale
            if manutenzione_programmata_scadenza and datetime.now() > manutenzione_programmata_scadenza:
                print("Manutenzione temporanea globale scaduta. Disattivazione...")
                await termina_manutenzione_logic()
                manutenzione_programmata_scadenza = None
                save_maintenance_data(clear_global=True)

            # Controllo scadenza manutenzione temporanea dispositivi
            expired_ips = [ip for ip, scadenza in dispositivi_manutenzione_scadenza.items() if datetime.now() > scadenza]
            for ip in expired_ips:
                print(f"Manutenzione temporanea scaduta per {ip}. Disattivazione...")
                try:
                    nome = get_device_name_by_ip(ip)
                    asyncio.create_task(manutenzione_silent_off(nome, ip))
                except Exception as e:
                    print(f"Errore reset manutenzione singola scaduta: {e}")

                dispositivi_manutenzione_scadenza.pop(ip)

            if expired_ips:
                save_maintenance_data(individual_expiries=dispositivi_manutenzione_scadenza)

            if not modalita_manutenzione:
                tutti_offline = True
                monitorati_ips = []

                try:
                    with get_db_cursor() as cursor:
                        query = ("SELECT Nome, IP, Maintenence, Invisibile, parent_ip FROM monitor")
                        cursor.execute(query)
                        dispositivi = cursor.fetchall()
                except mysql.connector.Error as err:
                    print(f"Errore DB in monitoraggio: {err}")

                    # Log dell'errore
                    messaggio_errore = f"Errore critico connessione DB: {err}"
                    scrivi_log(messaggio_errore)

                    # Notifica Telegram
                    await invia_messaggio(f"⚠️ {messaggio_errore}", config.chat_id)

                    # Se sistema a più nodi, stop del servizio per failover
                    if len(getattr(config, 'NODE_ALIASES', {})) > 1:
                        print("Rilevato sistema a più nodi. Arresto del servizio per failover...")
                        scrivi_log("Arresto servizio per failover su errore DB")
                        sys.exit(1)

                    await asyncio.sleep(check_interval)
                    continue

                # Mappa veloce per verifica padre e figli
                dispositivi_dict = {}
                children_by_parent = {}
                for d in dispositivi:
                    d_ip = d[1]
                    p_ip = d[4] if len(d) > 4 and d[4] else None
                    dispositivi_dict[d_ip] = {
                        'nome': d[0],
                        'ip': d_ip,
                        'maint': d[2],
                        'invis': d[3] if len(d) > 3 else False,
                        'parent_ip': p_ip
                    }
                    if p_ip:
                        children_by_parent.setdefault(p_ip, []).append(d_ip)

                # Ordiniamo i dispositivi in modo da scansionare prima i Padri e poi i Figli
                dispositivi_ordinati = sorted(dispositivi, key=lambda x: 1 if (len(x) > 4 and x[4]) else 0)

                for item in dispositivi_ordinati:
                    nome_dispositivo = item[0]
                    indirizzo_ip = item[1]
                    in_manutenzione_singola = item[2]
                    is_invisibile = item[3] if len(item) > 3 else False
                    parent_ip = item[4] if len(item) > 4 and item[4] else None

                    last_monitor_heartbeat = time.time()

                    # 1. Manutenzione ereditata da Padre
                    parent_data = dispositivi_dict.get(parent_ip) if parent_ip else None
                    if parent_data and parent_data['maint']:
                        in_manutenzione_singola = True

                    if in_manutenzione_singola or is_invisibile:
                        consecutive_failures[indirizzo_ip] = 0
                        consecutive_successes[indirizzo_ip] = 0
                        continue

                    # 2. Silenziamento se il Padre è confermato OFFLINE
                    if parent_ip and stato_precedente_connessioni.get(parent_ip) is False:
                        consecutive_failures[indirizzo_ip] = 0
                        consecutive_successes[indirizzo_ip] = 0
                        continue

                    # 3. Grace Period al riavvio del Padre
                    in_grace_period = False
                    if parent_ip and parent_ip in parent_recovery_times:
                        elapsed = time.time() - parent_recovery_times[parent_ip]
                        if elapsed < parent_recovery_grace_period:
                            in_grace_period = True
                        else:
                            parent_recovery_times.pop(parent_ip, None)

                    monitorati_ips.append(indirizzo_ip)

                    connessione_attuale = await controlla_connessione(indirizzo_ip, skip_maintenance_check=True)
                    stato_precedente = stato_precedente_connessioni.get(indirizzo_ip, None)

                    if connessione_attuale:
                        consecutive_successes[indirizzo_ip] = consecutive_successes.get(indirizzo_ip, 0) + 1
                        consecutive_failures[indirizzo_ip] = 0

                        if stato_precedente is False:
                            # Era confermato offline: verifichiamo la soglia di stabilità per tornare online
                            if consecutive_successes[indirizzo_ip] >= online_threshold:
                                stato_precedente_connessioni[indirizzo_ip] = True
                                # Se questo dispositivo è un padre, registra il timestamp di ripristino per il grace period dei figli
                                if indirizzo_ip in children_by_parent:
                                    parent_recovery_times[indirizzo_ip] = time.time()

                                await invia_messaggio(
                                    f"✅ La connessione è ripristinata : {nome_dispositivo} ({indirizzo_ip}). ",
                                    config.chat_id
                                )
                                scrivi_log("Connessione Ripristinata", nome_dispositivo, indirizzo_ip)
                                ultima_notifica.pop(indirizzo_ip, None)
                        else:
                            # Era già online (o prima verifica all'avvio con esito positivo)
                            stato_precedente_connessioni[indirizzo_ip] = True

                    else:
                        # Se la sotto-VM fallisce ma il padre è ripartito da poco, concedi il tempo di boot (grace period)
                        if in_grace_period:
                            consecutive_failures[indirizzo_ip] = 0
                            consecutive_successes[indirizzo_ip] = 0
                            continue

                        consecutive_failures[indirizzo_ip] = consecutive_failures.get(indirizzo_ip, 0) + 1
                        consecutive_successes[indirizzo_ip] = 0

                        if stato_precedente is not False:
                            if consecutive_failures[indirizzo_ip] >= offline_threshold:
                                stato_precedente_connessioni[indirizzo_ip] = False
                                if stato_precedente is True or stato_precedente is None:
                                    figli_sospesi = children_by_parent.get(indirizzo_ip, [])
                                    extra_child_msg = f"\n⏸️ {len(figli_sospesi)} sotto-dispositivi silenziati per guasto dell'host padre." if figli_sospesi else ""

                                    print(f"Invio notifica: Connessione Persa per {nome_dispositivo} ({indirizzo_ip}) ({consecutive_failures[indirizzo_ip]}/{offline_threshold})")
                                    await invia_messaggio(
                                        f"⚠️ Avviso: la connessione è persa : {nome_dispositivo} ({indirizzo_ip}). {extra_child_msg}",
                                        config.chat_id
                                    )
                                    scrivi_log("Connessione interrotta", nome_dispositivo, indirizzo_ip)
                                    ultima_notifica[indirizzo_ip] = datetime.now()
                        else:
                            ultimo_avviso = ultima_notifica.get(indirizzo_ip)
                            if ultimo_avviso is None or (datetime.now() - ultimo_avviso).total_seconds() > tempo_notifica_dispositivo:
                                print(f"Invio promemoria: Connessione Persa per {nome_dispositivo} ({indirizzo_ip})")
                                await invia_messaggio(
                                    f"⚠️ Avviso: la connessione è persa : {nome_dispositivo} ({indirizzo_ip}). ",
                                    config.chat_id
                                )
                                ultima_notifica[indirizzo_ip] = datetime.now()

                # Gestione Allarme Generale "Tutti Offline" basato solo sui dispositivi effettivamente monitorati
                # (esclude invisibili, in manutenzione diretta/ereditata e sotto-dispositivi silenziati da padre offline)
                if monitorati_ips:
                    tutti_offline = all(
                        stato_precedente_connessioni.get(ip) is False
                        for ip in monitorati_ips
                    )
                else:
                    tutti_offline = False

                if tutti_offline and not allarme_attivo:
                    allarme_attivo = True
                    print("Allarme attivo")
                    await invia_messaggio("🚨 ATTENZIONE: Tutti i dispositivi sono OFFLINE! 🚨", config.chat_id)
                elif not tutti_offline and allarme_attivo:
                    allarme_attivo = False
                    print("Allarme disattivo")
                    await invia_messaggio("✅ Allarme Rientrato: Rilevata connessione attiva.", config.chat_id)

                await asyncio.sleep(check_interval)  # Pausa configurabile tra i cicli di scansione

                # Gestione cambio giorno e invio report
                await invia_file_testuale()

                # Gestione retry report in sospeso
                if report_pending_date:
                    print(f"Tentativo invio report in sospeso per {report_pending_date}...")
                    if await invia_contenuto_file(report_pending_date, silent=True):
                        print(f"Report in sospeso per {report_pending_date} inviato con successo.")
                        report_pending_date = None
                        save_pending_report(None)

            else:
                # Controllo scadenza manutenzione temporanea anche quando modalita_manutenzione è True
                # Globale
                if manutenzione_programmata_scadenza and datetime.now() > manutenzione_programmata_scadenza:
                    print("Manutenzione temporanea globale scaduta. Disattivazione...")
                    await termina_manutenzione_logic()
                    manutenzione_programmata_scadenza = None
                    save_maintenance_data(clear_global=True)

                # Individuale
                expired_ips = [ip for ip, scadenza in dispositivi_manutenzione_scadenza.items() if datetime.now() > scadenza]
                for ip in expired_ips:
                    print(f"Manutenzione temporanea scaduta per {ip} (mentre globale ON). Disattivazione...")
                    try:
                        nome = get_device_name_by_ip(ip)
                        asyncio.create_task(manutenzione_silent_off(nome, ip))
                    except Exception as e:
                        print(f"Errore reset manutenzione singola scaduta: {e}")
                    dispositivi_manutenzione_scadenza.pop(ip)

                if expired_ips:
                    save_maintenance_data(individual_expiries=dispositivi_manutenzione_scadenza)

                await asyncio.sleep(60)  # Attendi 60 secondi prima di rieseguire il controllo
                await invia_file_testuale()

                # Gestione retry report in sospeso anche in modalità manutenzione
                if report_pending_date:
                    if await invia_contenuto_file(report_pending_date, silent=True):
                        report_pending_date = None
                        save_pending_report(None)
        except Exception as e:
            print(f"Errore nel loop di monitoraggio: {e}")
            await asyncio.sleep(60)

async def avvio_monitoraggio():
    await monitoraggio()

def main():
    global modalita_manutenzione, report_pending_date

    flag_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stato", ".post_update")
    if os.path.exists(flag_path):
        nodo = get_nodo_corrente()
        msg = f"Aggiornamento su Nodo {nodo} - Versione {version}"
        scrivi_log(msg)
        invia_messaggio_sync(msg, config.chat_id)
        try:
            os.remove(flag_path)
        except Exception as e:
            print(f"Errore rimozione flag update: {e}")
    else:
        scrivi_log("Avvio dello script")

    # Inizializzazione database MySQL e tabella
    create_database_and_table()

    # Avvio server health check su thread daemon
    threading.Thread(target=start_health_server, daemon=True).start()

    async def post_init(app):
        # Avvia il loop di monitoraggio nativamente nel contesto dell'event loop di Application
        asyncio.create_task(avvio_monitoraggio())
        # Rinfresca automaticamente la dashboard /start nelle chat private (restart, post-update, failover)
        asyncio.create_task(invia_start_automatico(app))

    application = ApplicationBuilder().token(config.bot_token).post_init(post_init).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("menu", mostra_menu))
    application.add_handler(CallbackQueryHandler(button))
    REGEX_COMANDI_TASTIERA = (
        r"^(🔧 Manutenzione|📈 Stato Connessioni|📝 Log Giornaliero|⏲️ Manutenzione Temporanea|"
        r"🖥️ System Advance|⚙️ Gestione Dispositivo|☑️ Start|"
        r"➕ Aggiungi Dispositivo|➕ Aggiungi|✏️ Modifica Dispositivo|✏️ Modifica|"
        r"🗑️ Cancella Dispositivo|🗑️ Rimuovi Dispositivo|🗑️ Cancella|👻 Modalità Invisibile|"
        r"🟢 Attiva Manutenzione|🔴 Disattiva Manutenzione|✅ Attiva \(ON\)|✅ Attiva Manutenzione|❌ Disattiva \(OFF\)|❌ Disattiva Manutenzione|🔧 Manutenzione Dispositivo|"
        r"⏱️ 30 Minuti|⏱️ 1 Ora|⏱️ 2 Ore|"
        r"⬅️ Menu Principale|⬅️ Gestione Dispositivo|⬅️ Torna a Manutenzione|❌ Annulla)$"
    )
    application.add_handler(MessageHandler(filters.TEXT & filters.Regex(REGEX_COMANDI_TASTIERA), button_handler))
    application.add_handler(MessageHandler(filters.TEXT, gestisci_azione))

    # Carica dati manutenzione all'avvio
    global manutenzione_programmata_scadenza, dispositivi_manutenzione_scadenza, modalita_manutenzione, report_pending_date, manutenzione_reason
    manutenzione_programmata_scadenza, dispositivi_manutenzione_scadenza, global_manual, manutenzione_reason = load_maintenance_data()

    # Check globale
    if manutenzione_programmata_scadenza:
        print(f"Manutenzione temporanea globale caricata. Scadenza: {manutenzione_programmata_scadenza}")
        if datetime.now() > manutenzione_programmata_scadenza:
            print("Scadenza globale già passata. Resetto flag...")
            manutenzione_programmata_scadenza = None
            manutenzione_reason = None
            save_maintenance_data(clear_global=True)
            modalita_manutenzione = False
        else:
            modalita_manutenzione = True
    elif global_manual:
        print("Manutenzione manuale globale attiva caricata.")
        modalita_manutenzione = True

    # Check individuali
    expired_ips = [ip for ip, scadenza in dispositivi_manutenzione_scadenza.items() if datetime.now() > scadenza]
    for ip in expired_ips:
        print(f"Scadenza individuale già passata per {ip}. Resetto DB...")
        try:
            with get_db_cursor(commit=True) as cursor:
                query = ("UPDATE monitor SET Maintenence = FALSE WHERE IP = %s")
                cursor.execute(query, (ip,))
        except Exception as e:
            print(f"Errore reset DB all'avvio per {ip}: {e}")
        dispositivi_manutenzione_scadenza.pop(ip)

    if expired_ips:
        save_maintenance_data(individual_expiries=dispositivi_manutenzione_scadenza)

    # Carica report in sospeso all'avvio
    report_pending_date = load_pending_report()
    if report_pending_date:
        print(f"Trovato report in sospeso per la data: {report_pending_date}")

    application.run_polling()

if __name__ == '__main__':
    main()