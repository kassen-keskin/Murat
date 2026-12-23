from flask import Flask, jsonify, make_response, send_from_directory, request, Response, send_file
import io
import json
import pyodbc
import os
import subprocess
import re
import time
import datetime
from functools import wraps
from decimal import Decimal
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
import threading
import shutil
import base64
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__, static_folder='public', static_url_path='')

ph = PasswordHasher()

def verify_jtl_argon2(hash_str, password):
    parts = hash_str.split("$")
    if len(parts) >= 6:
        parts[4] = parts[4].rstrip("=")
        parts[5] = parts[5].rstrip("=")
        hash_str = "$".join(parts)
    try:
        return ph.verify(hash_str, password)
    except VerifyMismatchError:
        return False
    except Exception as e:
        print(f"Argon2 error: {e}")
        return False

CACHE_TTL = 300  # seconds
cache_store = {}

ELSTER_STATUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'elster_statuses.json')
CATALOG_DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog_data.json")
ELSTER_RECORDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'elster_records.json')
ELSTER_DEFAULT_STATUSES = [
    {"id": 1, "name": "Durum 1", "color": "#4caf50", "order": 1},
    {"id": 2, "name": "Durum 2", "color": "#ffb300", "order": 2},
    {"id": 3, "name": "Durum 3", "color": "#ef5350", "order": 3},
]


def make_cached_response(data, status='MISS'):
    resp = make_response(jsonify(data))
    resp.headers['X-Cache-Status'] = status
    resp.headers['Cache-Control'] = f'private, max-age={CACHE_TTL}'
    return resp


def get_cached_data(key):
    entry = cache_store.get(key)
    if entry and time.time() - entry['timestamp'] < CACHE_TTL:
        return entry['data']
    return None


def set_cached_data(key, data):
    cache_store[key] = {'data': data, 'timestamp': time.time()}


def save_json_file(file_path, payload):
    tmp_path = f"{file_path}.tmp"
    with open(tmp_path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=4)
    if os.path.exists(tmp_path):
        os.replace(tmp_path, file_path)


def load_json_file(file_path, fallback):
    if not os.path.exists(file_path):
        save_json_file(file_path, fallback)
        return fallback

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f"Error reading JSON file {file_path}: {e}")
        return fallback


def normalize_elster_statuses(statuses):
    if not isinstance(statuses, list) or len(statuses) == 0:
        return ELSTER_DEFAULT_STATUSES

    normalized = []
    for index, status in enumerate(statuses, start=1):
        status_id = int(status.get('id') or index)
        name = str(status.get('name') or f'Durum {status_id}').strip() or f'Durum {status_id}'
        color = str(status.get('color') or '#607d8b').strip() or '#607d8b'
        order = int(status.get('order') or index)
        normalized.append({
            'id': status_id,
            'name': name,
            'color': color,
            'order': order,
        })

    normalized.sort(key=lambda item: (item['order'], item['id']))
    return normalized


def build_elster_customer_text(customer_data):
    firma = customer_data.get('Firma') or ''
    inhabename = customer_data.get('InhabeName') or ''
    kunden_nr = customer_data.get('KundenNr') or ''
    address_parts = [
        customer_data.get('Strasse') or '',
        customer_data.get('PLZ') or '',
        customer_data.get('Ort') or ''
    ]
    address = ', '.join(part for part in address_parts if part).strip()
    return f"{kunden_nr} - {firma} - {inhabename} - {address}".strip(' - ')


def fetch_elster_customer_details(kunde_id):
    conn = get_db_connection()
    if not conn:
        return None

    cursor = conn.cursor()
    try:
        query = """
        SELECT TOP 1 [kKunde], [KundenNr], [Firma], [InhabeName], [FirmaAdress] AS [Strasse], [PLZ], [Ort]
        FROM [Custom].[Kunde] WITH (NOLOCK)
        WHERE [kKunde] = ?
        """
        cursor.execute(query, (kunde_id,))
        row = cursor.fetchone()
        if row:
            columns = [column[0] for column in cursor.description]
            return dict(zip(columns, row))

        query = """
        SELECT TOP 1 [kKunde], [KundenNr], [Firma], [InhabeName], [Strasse], [PLZ], '' AS [Ort]
        FROM [Custom].[MieteKundenMaster] WITH (NOLOCK)
        WHERE [kKunde] = ?
        """
        cursor.execute(query, (kunde_id,))
        row = cursor.fetchone()
        if row:
            columns = [column[0] for column in cursor.description]
            return dict(zip(columns, row))
        return None
    finally:
        conn.close()

# Database configuration
server = os.getenv('DB_SERVER')
database = os.getenv('DB_DATABASE')
username = os.getenv('DB_USER')
password = os.getenv('DB_PASSWORD')
driver = os.getenv('DB_DRIVER', '{ODBC Driver 17 for SQL Server}') # Read from env or use default

connection_string = f'DRIVER={driver};SERVER={server};DATABASE={database};UID={username};PWD={password};TrustServerCertificate=yes;'

def get_db_connection():
    try:
        conn = pyodbc.connect(connection_string)
        return conn
    except Exception as e:
        print(f"Database connection failed: {e}")
        return None


def create_attachment_record(cursor, uploaded_file, kBenutzer, created_at):
    if not uploaded_file or not getattr(uploaded_file, 'filename', None):
        return None

    file_bytes = uploaded_file.read()
    if not file_bytes:
        return None

    file_name = uploaded_file.filename or 'upload'
    mime_type = uploaded_file.mimetype or 'application/octet-stream'
    file_size_kb = max(1, (len(file_bytes) + 1023) // 1024)

    cursor.execute("""
        SET NOCOUNT ON;
        INSERT INTO [dbo].[tFile]
        ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
        VALUES (?, ?, ?, ?, ?, ?, ?);
        SELECT SCOPE_IDENTITY();
    """, (file_bytes, kBenutzer, created_at, '', file_name, mime_type, file_size_kb))
    return int(cursor.fetchone()[0])


@app.route('/')
def serve_index():
    return send_from_directory('public', 'index.html')


@app.route('/katalog')
@app.route('/katalog/')
def serve_katalog():
    return send_from_directory(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'public', 'katalog'), 'index.html')


SATIS_DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'satis_data.json')

@app.route('/api/satis', methods=['GET', 'POST'])
def manage_satis_data():
    if request.method == 'GET':
        try:
            if os.path.exists(SATIS_DATA_FILE):
                with open(SATIS_DATA_FILE, 'r', encoding='utf-8') as f:
                    return jsonify(json.load(f))
            return jsonify({})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
            
    if request.method == 'POST':
        try:
            data = request.get_json()
            with open(SATIS_DATA_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

TESLIMAT_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'teslimat_config.json')

@app.route('/api/teslimat_config', methods=['GET', 'POST'])
def manage_teslimat_config():
    if request.method == 'GET':
        try:
            if os.path.exists(TESLIMAT_CONFIG_FILE):
                with open(TESLIMAT_CONFIG_FILE, 'r', encoding='utf-8') as f:
                    return jsonify(json.load(f))
            # Return a default empty structure if file doesn't exist
            return jsonify({"steps": []})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
            
    if request.method == 'POST':
        try:
            data = request.get_json()
            with open(TESLIMAT_CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

KASA_HAZIRLAMA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kasa_hazirlama')
os.makedirs(KASA_HAZIRLAMA_DIR, exist_ok=True)

def _sanitize_hazirlama_filename(marka_model):
    tr_map = str.maketrans({
        'ç': 'c', 'Ç': 'C', 'ğ': 'g', 'Ğ': 'G',
        'ı': 'i', 'İ': 'I', 'ö': 'o', 'Ö': 'O',
        'ş': 's', 'Ş': 'S', 'ü': 'u', 'Ü': 'U'
    })
    cleaned = (marka_model or '').strip().translate(tr_map)
    cleaned = re.sub(r'[^A-Za-z0-9._-]+', '_', cleaned).strip('._-')
    if not cleaned:
        cleaned = f'kasa_{int(time.time())}'
    return f'{cleaned}.json'

def _safe_hazirlama_path(filename):
    if not filename or '/' in filename or '\\' in filename or '..' in filename:
        return None
    if not filename.endswith('.json'):
        return None
    base_dir = os.path.abspath(KASA_HAZIRLAMA_DIR)
    full_path = os.path.abspath(os.path.join(base_dir, filename))
    if not full_path.startswith(base_dir + os.sep):
        return None
    return full_path

@app.route('/api/kasa-hazirlama', methods=['GET', 'POST'])
def manage_kasa_hazirlama():
    os.makedirs(KASA_HAZIRLAMA_DIR, exist_ok=True)
    if request.method == 'GET':
        try:
            records = []
            for fname in os.listdir(KASA_HAZIRLAMA_DIR):
                if not fname.endswith('.json'):
                    continue
                fpath = os.path.join(KASA_HAZIRLAMA_DIR, fname)
                if not os.path.isfile(fpath):
                    continue
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        payload = json.load(f)
                    records.append({
                        "filename": fname,
                        "marka_model": payload.get("marka_model", fname[:-5]),
                        "updated_at": payload.get("updated_at", ""),
                        "updated_at_iso": payload.get("updated_at_iso", ""),
                        "item_count": len(payload.get("items", []))
                    })
                except Exception:
                    continue
            records.sort(key=lambda r: (r.get("marka_model") or "").lower())
            return jsonify({"models": records})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    if request.method == 'POST':
        try:
            body = request.get_json() or {}
            marka_model = (body.get("marka_model") or "").strip()
            if not marka_model:
                return jsonify({"error": "Kasa Marka Model boş olamaz."}), 400

            raw_items = body.get("items", [])
            items = [str(item).strip() for item in raw_items if str(item).strip() != ""]
            original_filename = (body.get("original_filename") or "").strip()

            target_filename = _sanitize_hazirlama_filename(marka_model)
            target_path = _safe_hazirlama_path(target_filename)
            if not target_path:
                return jsonify({"error": "Geçersiz dosya adı."}), 400

            if original_filename and original_filename != target_filename:
                if os.path.exists(target_path) and not body.get("overwrite"):
                    return jsonify({"error": "Bu Marka Model adıyla kayıtlı başka bir liste zaten mevcut."}), 409

            now = datetime.datetime.now()
            payload = {
                "marka_model": marka_model,
                "updated_at": now.strftime('%d.%m.%Y %H:%M'),
                "updated_at_iso": now.isoformat(timespec='seconds'),
                "items": items
            }

            with open(target_path, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)

            if original_filename and original_filename != target_filename:
                old_path = _safe_hazirlama_path(original_filename)
                if old_path and os.path.exists(old_path):
                    try:
                        os.remove(old_path)
                    except OSError:
                        pass

            return jsonify({
                "success": True,
                "filename": target_filename,
                "data": payload
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 500

@app.route('/api/kasa-hazirlama/<filename>', methods=['GET', 'DELETE'])
def manage_kasa_hazirlama_item(filename):
    fpath = _safe_hazirlama_path(filename)
    if not fpath:
        return jsonify({"error": "Geçersiz dosya adı."}), 400

    if request.method == 'GET':
        if not os.path.exists(fpath):
            return jsonify({"error": "Kayıt bulunamadı."}), 404
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                payload = json.load(f)
            payload["filename"] = filename
            return jsonify(payload)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    if request.method == 'DELETE':
        if not os.path.exists(fpath):
            return jsonify({"error": "Kayıt bulunamadı."}), 404
        try:
            os.remove(fpath)
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

@app.route('/api/customers')
def get_customers():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        cached = get_cached_data('customers')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT M.[kKunde]
              ,M.[KundenNr]
              ,M.[Firma]
              ,M.[InhabeName]
              ,M.[Tel]
              ,M.[Mobil]
              ,M.[Strasse]
              ,M.[PLZ]
              ,M.[LisansNo]
              ,M.[KundenKategorie]
              ,M.[KundenGruppe]
              ,M.[Elster]
              ,M.[TamKontrolTarihi]
              ,M.[TSEBitisTarihi]
              ,K.[ElsterDurumu]
              ,K.[EcCihazi]
              ,M.[Servis]
              ,K.[Ort]
              ,K.[KassenNo]
          FROM [Custom].[MieteKundenMaster] M WITH (NOLOCK)
          LEFT JOIN [Custom].[Kunde] K WITH (NOLOCK) ON K.kKunde = M.kKunde
          ORDER BY M.[KundenNr]
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))

        set_cached_data('customers', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/customers_custom')
def get_customers_custom():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        cached = get_cached_data('customers_custom')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT M.[kKunde]
              ,M.[KundenNr]
              ,M.[Firma]
              ,M.[InhabeName]
              ,M.[KundenKategorie]
              ,M.[KundenGruppe]
              ,M.[KasaSayisi]
              ,M.[SeriKodluKasaSayisi]
              ,M.[ElsterSayisi]
              ,M.[AuftragSayisi]
              ,M.[NotSayisi]
              ,CASE WHEN M.[ElsterSayisi] > 0 THEN 1 ELSE 0 END AS [Elster]
              ,M.[BorcToplami]
              ,M.[BorcTarihi]
              ,M.[BorcTarihiGunSayisi]
              ,M.[Gesperrt]
              ,M.[TamKontrolTarihi]
              ,M.[TSEBitisTarihi]
              ,M.[ElsterDurumu]
              ,M.[EcCihazi]
              ,M.[Servis]
              ,K.[FirmaAdress] AS [Strasse]
              ,K.[PLZ]
              ,K.[Ort]
              ,K.[KassenNo]
          FROM [Custom].[KundenMaster] M WITH (NOLOCK)
          LEFT JOIN [Custom].[Kunde] K WITH (NOLOCK) ON K.kKunde = M.kKunde
          ORDER BY M.[KundenNr]
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))

        set_cached_data('customers_custom', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/pos-customers')
def get_pos_customers():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        cached = get_cached_data('pos_customers')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT *
          FROM [Custom].[Kunde] WITH (NOLOCK)
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            row_dict = dict(zip(columns, row))
            for k, v in row_dict.items():
                if isinstance(v, (datetime.datetime, datetime.date)):
                    row_dict[k] = v.isoformat()
                elif isinstance(v, Decimal):
                    row_dict[k] = float(v)
            results.append(row_dict)

        set_cached_data('pos_customers', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/aylik-fatura')
def get_aylik_fatura():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        cached = get_cached_data('aylik_fatura')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT *
        FROM [Custom].[MieteKundenSonFaturaDetay] WITH (NOLOCK)
        ORDER BY [Kundennummer], [Artikelnummer]
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))

        set_cached_data('aylik_fatura', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/faturasiz-siparisler')
def get_faturasiz_siparisler():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        cached = get_cached_data('faturasiz_siparisler')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT [Rechnung]
              ,[Auftrag] AS [BelgeNo]
              ,[AuftragDate] AS [BelgeTarigi]
              ,[BorcToplami]
              ,[KundenNo]
              ,[kKunde]
              ,[Firma]
              ,[FirmaAdress]
              ,[InhabeName]
        FROM [Custom].[FaturasizSiparisler] WITH (NOLOCK)
        ORDER BY [AuftragDate] DESC
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            row_dict = dict(zip(columns, row))
            if isinstance(row_dict.get('BelgeTarigi'), (datetime.datetime, datetime.date)):
                row_dict['BelgeTarigi'] = row_dict['BelgeTarigi'].strftime('%Y-%m-%d %H:%M:%S') if isinstance(row_dict['BelgeTarigi'], datetime.datetime) else row_dict['BelgeTarigi'].strftime('%Y-%m-%d')
            results.append(row_dict)

        set_cached_data('faturasiz_siparisler', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/acik-faturalar')
def get_acik_faturalar():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        cached = get_cached_data('acik_faturalar')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT *
        FROM [Custom].[AcikFaturalar] WITH (NOLOCK)
        ORDER BY [BelgeTarigi] DESC
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            row_dict = dict(zip(columns, row))
            if isinstance(row_dict.get('BelgeTarigi'), (datetime.datetime, datetime.date)):
                row_dict['BelgeTarigi'] = row_dict['BelgeTarigi'].strftime('%Y-%m-%d %H:%M:%S') if isinstance(row_dict['BelgeTarigi'], datetime.datetime) else row_dict['BelgeTarigi'].strftime('%Y-%m-%d')
            results.append(row_dict)

        set_cached_data('acik_faturalar', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/ayin-odemeleri')
def get_ayin_odemeleri():
    now = datetime.date.today()
    try:
        year = int(request.args.get('year', now.year))
        month = int(request.args.get('month', now.month))
        if year < 2000 or year > 2100 or month < 1 or month > 12:
            return jsonify({"error": "Geçersiz yıl veya ay parametresi"}), 400
    except (TypeError, ValueError):
        return jsonify({"error": "Geçersiz yıl veya ay parametresi"}), 400

    mode = (request.args.get('mode') or 'all').strip().lower()
    if mode not in ('all', 'previous', 'same'):
        mode = 'all'

    start_date = datetime.date(year, month, 1)
    if month == 12:
        end_date = datetime.date(year + 1, 1, 1)
    else:
        end_date = datetime.date(year, month + 1, 1)

    start_str = start_date.strftime('%Y-%m-%d')
    end_str = end_date.strftime('%Y-%m-%d')

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        where_clauses = [
            "Z.dDatum >= CAST(? AS DATE) AND Z.dDatum < CAST(? AS DATE)"
        ]
        params = [start_str, end_str]

        if mode == 'previous':
            where_clauses.append("R.dErstellt < CAST(? AS DATE)")
            params.append(start_str)
        elif mode == 'same':
            where_clauses.append("R.dErstellt >= CAST(? AS DATE) AND R.dErstellt < CAST(? AS DATE)")
            params.extend([start_str, end_str])

        query = f"""
        SELECT
            R.kKunde,
            R.cRechnungsnr AS RechnungNr,
            CAST(Z.dDatum AS DATE) AS ZahlungDatum,
            CAST(R.dErstellt AS DATE) AS RechnungDatum,
            R.cKundennr AS KundenNr,
            K.cFirma AS Firma,
            ZA.cName AS ZahlungArt,
            REPLACE(CAST(CAST(SUM(Z.fBetrag) AS DECIMAL(13,2)) AS NVARCHAR), '.', ',') AS Zahlung
        FROM tZahlung AS Z WITH (NOLOCK)
        INNER JOIN Rechnung.tRechnung AS R WITH (NOLOCK) ON R.kRechnung = Z.kRechnung
        INNER JOIN Kunde.lvKunde AS K WITH (NOLOCK) ON R.kKunde = K.kKunde
        INNER JOIN tZahlungsart AS ZA WITH (NOLOCK) ON ZA.kZahlungsart = Z.kZahlungsart
        WHERE 1 = 1
          AND {' AND '.join(where_clauses)}
        GROUP BY R.kKunde, R.cRechnungsnr, Z.dDatum, R.cKundennr, K.cFirma, ZA.cName, R.dErstellt
        ORDER BY Z.dDatum
        """
        cursor.execute(query, params)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            row_dict = dict(zip(columns, row))
            for date_col in ('ZahlungDatum', 'RechnungDatum'):
                if isinstance(row_dict.get(date_col), (datetime.datetime, datetime.date)):
                    row_dict[date_col] = row_dict[date_col].strftime('%Y-%m-%d')
            results.append(row_dict)

        return jsonify(results)
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/ayin-odemeleri-yillik-ortalama')
def get_ayin_odemeleri_yillik_ortalama():
    now = datetime.date.today()
    try:
        year = int(request.args.get('year', now.year))
        if year < 2000 or year > 2100:
            return jsonify({"error": "Geçersiz yıl parametresi"}), 400
    except (TypeError, ValueError):
        return jsonify({"error": "Geçersiz yıl parametresi"}), 400

    mode = (request.args.get('mode') or 'all').strip().lower()
    if mode not in ('all', 'previous', 'same'):
        mode = 'all'

    year_start = f"{year}-01-01"
    year_end = f"{year + 1}-01-01"

    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        where_clauses = [
            "Z.dDatum >= CAST(? AS DATE) AND Z.dDatum < CAST(? AS DATE)"
        ]
        params = [year_start, year_end]

        if mode == 'previous':
            where_clauses.append(
                "(YEAR(R.dErstellt) < YEAR(Z.dDatum) OR (YEAR(R.dErstellt) = YEAR(Z.dDatum) AND MONTH(R.dErstellt) < MONTH(Z.dDatum)))"
            )
        elif mode == 'same':
            where_clauses.append("YEAR(R.dErstellt) = YEAR(Z.dDatum) AND MONTH(R.dErstellt) = MONTH(Z.dDatum)")

        query = f"""
        SELECT
            MONTH(Z.dDatum) AS PayMonth,
            CAST(SUM(Z.fBetrag) AS DECIMAL(18,2)) AS MonthTotal
        FROM tZahlung AS Z WITH (NOLOCK)
        INNER JOIN Rechnung.tRechnung AS R WITH (NOLOCK) ON R.kRechnung = Z.kRechnung
        INNER JOIN Kunde.lvKunde AS K WITH (NOLOCK) ON R.kKunde = K.kKunde
        INNER JOIN tZahlungsart AS ZA WITH (NOLOCK) ON ZA.kZahlungsart = Z.kZahlungsart
        WHERE 1 = 1
          AND {' AND '.join(where_clauses)}
        GROUP BY MONTH(Z.dDatum)
        """
        cursor.execute(query, params)
        rows = cursor.fetchall()
        month_totals = [float(r[1]) for r in rows if r[1] is not None]
        yearly_total = sum(month_totals)
        month_count = len(month_totals)
        monthly_average = (yearly_total / month_count) if month_count > 0 else 0.0

        return jsonify({
            "year": year,
            "mode": mode,
            "yearly_total": round(yearly_total, 2),
            "month_count": month_count,
            "monthly_average": round(monthly_average, 2)
        })
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/lotus-lisans')
def get_lotus_lisans():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        cached = get_cached_data('lotus_lisans')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT *
        FROM [Custom].[LotusKundenLisans] WITH (NOLOCK)
        ORDER BY [kKunde] DESC
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))

        set_cached_data('lotus_lisans', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/details/<int:id>')
def get_details(id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        query = "SELECT [kKunde], [Detay] FROM [Custom].[MieteKundenDetay] WHERE [kKunde] = ?"
        cursor.execute(query, (id,))
        
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
        
        results = []
        for row in rows:
            results.append(dict(zip(columns, row)))
            
        return jsonify(results)
            
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

KUNDEN_MAPPINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kunden_mappings.json')

@app.route('/api/kunde_columns')
def get_kunde_columns():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT TOP 1 * FROM [Custom].[Kunde]")
        columns = [column[0] for column in cursor.description]
        return jsonify(columns)
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/kunde/<kunden_nr>')
def get_kunde(kunden_nr):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        query = "SELECT * FROM [Custom].[Kunde] WITH (NOLOCK) WHERE KundenNr = ?"
        cursor.execute(query, (kunden_nr,))
        
        columns = [column[0] for column in cursor.description]
        row = cursor.fetchone()
        
        if row:
            result = dict(zip(columns, row))
            for k, v in result.items():
                if isinstance(v, (datetime.datetime, datetime.date)):
                    result[k] = v.isoformat()
                elif isinstance(v, Decimal):
                    result[k] = float(v)
            return jsonify(result)
        else:
            return jsonify({"error": "Not found"}), 404
            
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/kunde-by-id/<int:k_kunde>')
def get_kunde_by_id(k_kunde):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        query = "SELECT * FROM [Custom].[Kunde] WITH (NOLOCK) WHERE kKunde = ?"
        cursor.execute(query, (k_kunde,))
        
        columns = [column[0] for column in cursor.description]
        row = cursor.fetchone()
        
        if row:
            result = dict(zip(columns, row))
            for k, v in result.items():
                if isinstance(v, (datetime.datetime, datetime.date)):
                    result[k] = v.isoformat()
                elif isinstance(v, Decimal):
                    result[k] = float(v)
            return jsonify(result)
        else:
            return jsonify({"error": "Not found"}), 404
            
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/mappings/<form_id>', methods=['GET', 'POST'])
def manage_mappings(form_id):
    if request.method == 'GET':
        try:
            if os.path.exists(KUNDEN_MAPPINGS_FILE):
                with open(KUNDEN_MAPPINGS_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    return jsonify(data.get(form_id, {}))
            return jsonify({})
        except Exception as e:
            return jsonify({"error": str(e)}), 500
            
    if request.method == 'POST':
        try:
            new_mapping = request.get_json()
            data = {}
            if os.path.exists(KUNDEN_MAPPINGS_FILE):
                with open(KUNDEN_MAPPINGS_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
            
            data[form_id] = new_mapping
            
            with open(KUNDEN_MAPPINGS_FILE, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=4)
            return jsonify({"success": True})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

import datetime

@app.route('/api/ticket-users')
def get_ticket_users():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        cached = get_cached_data('ticket_users')
        if cached is not None:
            return make_cached_response(cached, 'HIT')

        query = """
        SELECT [kBenutzer]
              ,[cLogin]
              ,[cName]
          FROM [eazybusiness].[dbo].[tBenutzer] WITH (NOLOCK)
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            results.append(dict(zip(columns, row)))

        set_cached_data('ticket_users', results)
        return make_cached_response(results, 'MISS')
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets', methods=['GET'])
def get_tickets():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        query = """
        SELECT t.[kTicket]
              ,t.[cEindeutigeId]
              ,t.[kStatus]
              ,t.[nPrioritaet]
              ,t.[dLoesung]
              ,t.[dAenderung]
              ,t.[dFaelligAm]
              ,t.[kBenutzer_Ersteller]
              ,t.[kBenutzer_Bearbeiter]
              ,t.[kKunde]
              ,c.[KundenNr]
              ,c.[Firma]
              ,e.[cTitelErsteNachricht]
              ,e.[nAnzahlNachrichten]
              ,e.[dEmpfangLetzteNachricht]
          FROM [Ticketsystem].[tTicket] t WITH (NOLOCK)
          LEFT JOIN [Custom].[KundenMaster] c WITH (NOLOCK) ON t.[kKunde] = c.[kKunde]
          LEFT JOIN [Ticketsystem].[tTicketEckdaten] e WITH (NOLOCK) ON t.[kTicket] = e.[kTicket]
          ORDER BY CASE WHEN t.[dFaelligAm] IS NULL THEN 1 ELSE 0 END, t.[dFaelligAm] ASC, t.[dAenderung] DESC
        """
        cursor.execute(query)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            row_dict = dict(zip(columns, row))
            # Format datetime objects for JSON serialization
            for key, value in row_dict.items():
                if isinstance(value, datetime.datetime):
                    row_dict[key] = value.isoformat()
            results.append(row_dict)

        return jsonify(results)
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets/<int:id>', methods=['GET'])
def get_ticket_details(id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    cursor = conn.cursor()
    try:
        # 1. Fetch ticket main info
        query_ticket = """
        SELECT t.[kTicket], t.[cEindeutigeId], t.[kStatus], t.[nPrioritaet], t.[dAenderung], t.[dFaelligAm], t.[kKunde], t.[kBenutzer_Bearbeiter], t.[kBenutzer_Ersteller], c.[Firma], c.[KundenNr]
        FROM [Ticketsystem].[tTicket] t WITH (NOLOCK)
        LEFT JOIN [Custom].[KundenMaster] c WITH (NOLOCK) ON t.[kKunde] = c.[kKunde]
        WHERE t.[kTicket] = ?
        """
        cursor.execute(query_ticket, (id,))
        columns_t = [column[0] for column in cursor.description]
        row_t = cursor.fetchone()
        if not row_t:
             return jsonify({"error": "Ticket not found"}), 404
        
        ticket_data = dict(zip(columns_t, row_t))
        for key, value in ticket_data.items():
            if isinstance(value, datetime.datetime):
                ticket_data[key] = value.isoformat()

        # 2. Fetch messages
        query_msgs = """
        SELECT n.[kNachricht], n.[cInhalt], n.[dErstellung], n.[kBenutzer_Ersteller], n.[nRichtung], n.[cBeschreibung],
               f.[kFile] AS file_id, f.[cFileName] AS file_name, f.[cFileType] AS file_type
        FROM [Ticketsystem].[tNachricht] n WITH (NOLOCK)
        LEFT JOIN [dbo].[tFile] f WITH (NOLOCK) ON n.[kFile_HtmlInhalt] = f.[kFile]
        WHERE n.[kTicket] = ?
        ORDER BY n.[dErstellung] ASC
        """
        cursor.execute(query_msgs, (id,))
        columns_m = [column[0] for column in cursor.description]
        messages = []
        for row in cursor.fetchall():
            msg_dict = dict(zip(columns_m, row))
            for key, value in msg_dict.items():
                if isinstance(value, datetime.datetime):
                    msg_dict[key] = value.isoformat()

            attachment = None
            if msg_dict.get('file_id'):
                file_name = (msg_dict.get('file_name') or '').strip()
                file_type = (msg_dict.get('file_type') or '').strip()
                if file_name.lower() != 'message.html' and file_type.lower() not in ('.html', 'text/html'):
                    attachment = {
                        'kFile': msg_dict['file_id'],
                        'cFileName': file_name or 'attachment',
                        'cFileType': file_type or 'application/octet-stream',
                        'url': f"/api/ticket-files/{msg_dict['file_id']}"
                    }

            msg_dict.pop('file_id', None)
            msg_dict.pop('file_name', None)
            msg_dict.pop('file_type', None)
            if attachment:
                msg_dict['attachment'] = attachment
            messages.append(msg_dict)
            
        ticket_data['messages'] = messages
        return jsonify(ticket_data)
        
    except Exception as e:
        print(f"Query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets', methods=['POST'])
def create_ticket():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    if 'multipart/form-data' in request.content_type:
        data = request.form.to_dict()
        uploaded_file = request.files.get('file')
    else:
        data = request.get_json(silent=True) or {}
        uploaded_file = None

    kKunde = data.get('kKunde', None)
    cTitel = data.get('cTitel', '')
    cInhalt = data.get('cInhalt', '')
    kBenutzer = int(data.get('kBenutzer') or 1)
    kBenutzer_Bearbeiter = int(data.get('kBenutzer_Bearbeiter') or 0)
    nPrioritaet = int(data.get('nPrioritaet') or 2)
    dFaelligAm = data.get('dFaelligAm', None)

    # Simple validation
    if not cInhalt and not uploaded_file:
         return jsonify({"error": "Content is required"}), 400

    if dFaelligAm:
        try:
            dFaelligAm = datetime.datetime.fromisoformat(dFaelligAm)
        except ValueError:
            return jsonify({"error": "Geçersiz tarih formatı. YYYY-MM-DDTHH:MM şeklinde olmalı."}), 400

    cursor = conn.cursor()
    try:
        # Using 1 as Open status, Priority 1 as Normal.
        now = datetime.datetime.now()
        
        # Format Ticket ID: T{YY}-{DD}{AY}{Seq}
        tr_months = {
            1: 'OCAK', 2: 'SUBAT', 3: 'MART', 4: 'NISAN', 5: 'MAYIS', 6: 'HAZIRAN',
            7: 'TEMMUZ', 8: 'AGUSTOS', 9: 'EYLUL', 10: 'EKIM', 11: 'KASIM', 12: 'ARALIK'
        }
        yy = now.strftime("%y")
        dd = now.strftime("%d")
        ay = tr_months[now.month]
        prefix = f"T{yy}-{dd}{ay}"
        
        cursor.execute("SELECT cEindeutigeId FROM [Ticketsystem].[tTicket] WITH (NOLOCK) WHERE cEindeutigeId LIKE ?", (prefix + '%',))
        existing_ids = cursor.fetchall()
        max_seq = 0
        for row in existing_ids:
            if row[0] and row[0].startswith(prefix):
                seq_str = row[0][len(prefix):]
                if seq_str.isdigit():
                    seq = int(seq_str)
                    if seq > max_seq:
                        max_seq = seq
        new_seq = max_seq + 1
        new_eindeutige_id = f"{prefix}{new_seq}"
        
        # 1. Insert into tTicket
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [Ticketsystem].[tTicket] 
            ([cEindeutigeId], [kStatus], [nPrioritaet], [dAenderung], [dFaelligAm], [kBenutzer_Ersteller], [kBenutzer_Bearbeiter], [kKunde], [nIstInPapierkorb], [nBenutzererstellt], [nVollstaendigAngelegt])
            VALUES (?, 1, ?, ?, ?, ?, ?, ?, 0, 1, 1);
            SELECT SCOPE_IDENTITY();
        """, (new_eindeutige_id, nPrioritaet, now, dFaelligAm, kBenutzer, kBenutzer_Bearbeiter, kKunde))
        
        new_ticket_id = int(cursor.fetchone()[0])

        attachment_file_id = create_attachment_record(cursor, uploaded_file, kBenutzer, now) if uploaded_file else None
        if attachment_file_id:
            kFile_HtmlInhalt = attachment_file_id
        else:
            # 2. Insert dummy file for HTML content
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [dbo].[tFile]
                ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
                VALUES (?, ?, ?, ?, ?, ?, ?);
                SELECT SCOPE_IDENTITY();
            """, (b'', kBenutzer, now, '', 'message.html', '.html', 0))
            kFile_HtmlInhalt = int(cursor.fetchone()[0])
        
        # 3. Insert initial message into tNachricht
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [Ticketsystem].[tNachricht]
            ([cInhalt], [dErstellung], [cBeschreibung], [kTicket], [kBenutzer_Ersteller], [nRichtung], [dEmpfangen], [nVorgangserkennungGelaufen], [kFile_HtmlInhalt], [nVollstaendigAngelegt])
            VALUES (?, ?, ?, ?, ?, 0, ?, 1, ?, 1);
            SELECT SCOPE_IDENTITY();
        """, (cInhalt, now, cTitel, new_ticket_id, kBenutzer, now, kFile_HtmlInhalt))
        
        # 4. Insert or update tTicketEckdaten
        cursor.execute("""
            INSERT INTO [Ticketsystem].[tTicketEckdaten]
            ([kTicket], [nAnzahlNachrichten], [nAnzahlAnhaenge], [cInhaltErsteNachricht], [nRichtungLetzteNachricht], [cTitelErsteNachricht], [dEmpfangLetzteNachricht])
            VALUES (?, 1, ?, ?, 0, ?, ?)
        """, (new_ticket_id, 1 if attachment_file_id else 0, cInhalt, cTitel, now))
        
        # 5. Insert into tNotiz (Ticket Created)
        if kKunde:
            cursor.execute("SELECT cName, cLogin FROM [eazybusiness].[dbo].[tBenutzer] WITH (NOLOCK) WHERE kBenutzer = ?", (kBenutzer,))
            user_row = cursor.fetchone()
            user_name = user_row[0] or user_row[1] if user_row else "Bilinmeyen Kullanıcı"
            
            date_str = now.strftime("%d.%m.%Y")
            notiz_text = f"{new_eindeutige_id} nolu '{cTitel}' konulu Ticket {user_name} tarafindan {date_str} tarihinde açıldı."
            
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [Kunde].[tNotiz] ([kKunde], [kAuftrag], [cNotiz], [nTyp], [dErstellt], [kBenutzer])
                VALUES (?, 0, ?, 0, ?, ?);
            """, (kKunde, notiz_text, now, kBenutzer))

        conn.commit()
        return jsonify({"success": True, "kTicket": new_ticket_id})
        
    except Exception as e:
        conn.rollback()
        import traceback
        err_msg = traceback.format_exc()
        print(f"Insert failed: {err_msg}")
        save_json_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'last_error.txt'), {"error": err_msg})
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets/<int:id>/reply', methods=['POST'])
def reply_ticket(id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    if 'multipart/form-data' in request.content_type:
        data = request.form.to_dict()
        uploaded_file = request.files.get('file')
    else:
        data = request.get_json(silent=True) or {}
        uploaded_file = None

    cInhalt = data.get('cInhalt', '')
    kBenutzer = int(data.get('kBenutzer', 1))
    
    if not cInhalt and not uploaded_file:
         return jsonify({"error": "Content is required"}), 400

    cursor = conn.cursor()
    try:
        now = datetime.datetime.now()

        attachment_file_id = create_attachment_record(cursor, uploaded_file, kBenutzer, now) if uploaded_file else None
        if attachment_file_id:
            kFile_HtmlInhalt = attachment_file_id
        else:
            # 1. Insert dummy file for HTML content
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [dbo].[tFile]
                ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
                VALUES (?, ?, ?, ?, ?, ?, ?);
                SELECT SCOPE_IDENTITY();
            """, (b'', kBenutzer, now, '', 'message.html', '.html', 0))
            kFile_HtmlInhalt = int(cursor.fetchone()[0])
        
        # 2. Insert message
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [Ticketsystem].[tNachricht]
            ([cInhalt], [dErstellung], [kTicket], [kBenutzer_Ersteller], [nRichtung], [dEmpfangen], [nVorgangserkennungGelaufen], [kFile_HtmlInhalt], [nVollstaendigAngelegt])
            VALUES (?, ?, ?, ?, 0, ?, 1, ?, 1);
            SELECT SCOPE_IDENTITY();
        """, (cInhalt, now, id, kBenutzer, now, kFile_HtmlInhalt))
        
        # 3. Update Ticket Modification Date
        cursor.execute("""
            UPDATE [Ticketsystem].[tTicket]
            SET [dAenderung] = ?
            WHERE [kTicket] = ?
        """, (now, id))
        
        # 3. Update Eckdaten
        cursor.execute("""
            UPDATE [Ticketsystem].[tTicketEckdaten]
            SET [nAnzahlNachrichten] = [nAnzahlNachrichten] + 1,
                [nAnzahlAnhaenge] = [nAnzahlAnhaenge] + ?,
                [dEmpfangLetzteNachricht] = ?,
                [nRichtungLetzteNachricht] = 0
            WHERE [kTicket] = ?
        """, (1 if attachment_file_id else 0, now, id))
        
        conn.commit()
        return jsonify({"success": True, "attachment": {'kFile': attachment_file_id, 'url': f'/api/ticket-files/{attachment_file_id}'} if attachment_file_id else None})
        
    except Exception as e:
        conn.rollback()
        print(f"Reply failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/ticket-files/<int:file_id>')
def get_ticket_file(file_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        cursor.execute("SELECT [bFile], [cFileName], [cFileType] FROM [dbo].[tFile] WITH (NOLOCK) WHERE [kFile] = ?", (file_id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({"error": "File not found"}), 404

        file_bytes = row[0]
        if file_bytes is None or len(file_bytes) == 0:
            return jsonify({"error": "File is empty"}), 404

        if isinstance(file_bytes, memoryview):
            file_bytes = file_bytes.tobytes()
        elif isinstance(file_bytes, bytearray):
            file_bytes = bytes(file_bytes)

        file_name = row[1] or f'attachment-{file_id}'
        content_type = row[2] or 'application/octet-stream'
        download = request.args.get('download')
        as_attachment = bool(download and download not in ('0', 'false', 'False', ''))
        return send_file(io.BytesIO(file_bytes), mimetype=content_type, as_attachment=as_attachment, download_name=file_name)
    except Exception as e:
        print(f"File fetch failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets/<int:id>/attachments/<int:file_id>', methods=['DELETE'])
def delete_ticket_attachment(id, file_id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        cursor.execute("SELECT [kNachricht], [cInhalt] FROM [Ticketsystem].[tNachricht] WITH (NOLOCK) WHERE [kTicket] = ? AND [kFile_HtmlInhalt] = ?", (id, file_id))
        row = cursor.fetchone()
        if not row:
            return jsonify({"error": "Attachment not found for this ticket."}), 404

        message_id, message_content = row
        message_text = (message_content or '').strip()
        if message_text == '':
            cursor.execute("DELETE FROM [Ticketsystem].[tNachricht] WHERE [kNachricht] = ?", (message_id,))
        else:
            now = datetime.datetime.now()
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [dbo].[tFile]
                ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
                VALUES (?, ?, ?, ?, ?, ?, ?);
                SELECT SCOPE_IDENTITY();
            """, (b'', 1, now, '', 'message.html', '.html', 0))
            dummy_file_id = int(cursor.fetchone()[0])
            cursor.execute("UPDATE [Ticketsystem].[tNachricht] SET [kFile_HtmlInhalt] = ? WHERE [kNachricht] = ?", (dummy_file_id, message_id))

        cursor.execute("UPDATE [Ticketsystem].[tTicketEckdaten] SET [nAnzahlAnhaenge] = CASE WHEN [nAnzahlAnhaenge] > 0 THEN [nAnzahlAnhaenge] - 1 ELSE 0 END WHERE [kTicket] = ?", (id,))
        conn.commit()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        print(f"Delete attachment failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets/<int:id>/status', methods=['PATCH'])
def update_ticket_status(id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    data = request.get_json()
    new_status = data.get('kStatus')
    kBenutzer = data.get('kBenutzer', 1)
    
    if not new_status:
         return jsonify({"error": "Status is required"}), 400

    cursor = conn.cursor()
    try:
        now = datetime.datetime.now()
        
        cursor.execute("SELECT kBenutzer_Ersteller, kStatus FROM [Ticketsystem].[tTicket] WITH (NOLOCK) WHERE kTicket = ?", (id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({"error": "Ticket not found"}), 404
            
        kBenutzer_Ersteller = row[0]
        current_status = row[1]
        
        if new_status == 3 and str(kBenutzer) != str(kBenutzer_Ersteller):
            return jsonify({"error": "Sadece bileti oluşturan kullanıcı bileti kapatabilir."}), 403
            
        if current_status == 3 and str(kBenutzer) != str(kBenutzer_Ersteller):
            return jsonify({"error": "Sadece bileti oluşturan kullanıcı kapalı bileti tekrar açabilir."}), 403

        # If status is 3 (resolved), we can also set dLoesung
        if new_status == 3:
            cursor.execute("""
                UPDATE [Ticketsystem].[tTicket]
                SET [kStatus] = ?, [dAenderung] = ?, [dLoesung] = ?
                WHERE [kTicket] = ?
            """, (new_status, now, now, id))
        else:
            cursor.execute("""
                UPDATE [Ticketsystem].[tTicket]
                SET [kStatus] = ?, [dAenderung] = ?
                WHERE [kTicket] = ?
            """, (new_status, now, id))
            
        # Fetch ticket info for Notiz
        cursor.execute("""
            SELECT t.kKunde, t.cEindeutigeId, e.cTitelErsteNachricht 
            FROM [Ticketsystem].[tTicket] t WITH (NOLOCK)
            LEFT JOIN [Ticketsystem].[tTicketEckdaten] e WITH (NOLOCK) ON t.kTicket = e.kTicket
            WHERE t.kTicket = ?
        """, (id,))
        ticket_row = cursor.fetchone()
        
        # Determine action text
        action_str = "durumu değiştirildi"
        if new_status == 1:
            action_str = "yeniden açıldı"
        elif new_status == 2:
            action_str = "beklemeye alındı"
        elif new_status == 3:
            action_str = "çözüldü"

        # System Message for chat
        system_msg = f"Sistem Bilgisi: Bilet durumu {action_str}."
        
        # 1. Insert dummy file for HTML content
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [dbo].[tFile]
            ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
            VALUES (?, ?, ?, ?, ?, ?, ?);
            SELECT SCOPE_IDENTITY();
        """, (b'', kBenutzer, now, '', 'message.html', '.html', 0))
        kFile_HtmlInhalt = int(cursor.fetchone()[0])
        
        # 2. Insert message
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [Ticketsystem].[tNachricht]
            ([cInhalt], [dErstellung], [kTicket], [kBenutzer_Ersteller], [nRichtung], [dEmpfangen], [nVorgangserkennungGelaufen], [kFile_HtmlInhalt], [nVollstaendigAngelegt])
            VALUES (?, ?, ?, ?, 0, ?, 1, ?, 1);
        """, (system_msg, now, id, kBenutzer, now, kFile_HtmlInhalt))
        
        # 3. Update Eckdaten
        cursor.execute("""
            UPDATE [Ticketsystem].[tTicketEckdaten]
            SET [nAnzahlNachrichten] = [nAnzahlNachrichten] + 1,
                [dEmpfangLetzteNachricht] = ?,
                [nRichtungLetzteNachricht] = 0
            WHERE [kTicket] = ?
        """, (now, id))

        # Handle Kunde Note if kKunde exists
        if ticket_row and ticket_row[0] and new_status in (1, 3):
            kKunde = ticket_row[0]
            cEindeutigeId = ticket_row[1] or str(id)
            cTitel = ticket_row[2] or "Başlıksız"
            
            # Fetch user name
            cursor.execute("SELECT cName, cLogin FROM [eazybusiness].[dbo].[tBenutzer] WITH (NOLOCK) WHERE kBenutzer = ?", (kBenutzer,))
            user_row = cursor.fetchone()
            user_name = user_row[0] or user_row[1] if user_row else "Bilinmeyen Kullanıcı"
            
            # Format date DD.MM.YYYY
            date_str = now.strftime("%d.%m.%Y")
            notiz_text = f"{cEindeutigeId} nolu '{cTitel}' konulu Ticket {user_name} tarafindan {date_str} tarihinde {action_str}."
            
            # Insert into Kunde.tNotiz
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [Kunde].[tNotiz] ([kKunde], [kAuftrag], [cNotiz], [nTyp], [dErstellt], [kBenutzer])
                VALUES (?, 0, ?, 0, ?, ?);
            """, (kKunde, notiz_text, now, kBenutzer))
            
        conn.commit()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        print(f"Update failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets/<int:id>/priority', methods=['PATCH'])
def update_ticket_priority(id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
    
    data = request.get_json()
    new_priority = data.get('nPrioritaet')
    kBenutzer = data.get('kBenutzer', 1)
    
    if not new_priority:
         return jsonify({"error": "Priority is required"}), 400

    cursor = conn.cursor()
    try:
        now = datetime.datetime.now()
        
        cursor.execute("SELECT kBenutzer_Ersteller FROM [Ticketsystem].[tTicket] WITH (NOLOCK) WHERE kTicket = ?", (id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({"error": "Ticket not found"}), 404

        cursor.execute("""
            UPDATE [Ticketsystem].[tTicket]
            SET [nPrioritaet] = ?, [dAenderung] = ?
            WHERE [kTicket] = ?
        """, (new_priority, now, id))
            
        # Fetch ticket info for Notiz
        cursor.execute("""
            SELECT t.kKunde, t.cEindeutigeId, e.cTitelErsteNachricht 
            FROM [Ticketsystem].[tTicket] t WITH (NOLOCK)
            LEFT JOIN [Ticketsystem].[tTicketEckdaten] e WITH (NOLOCK) ON t.kTicket = e.kTicket
            WHERE t.kTicket = ?
        """, (id,))
        ticket_row = cursor.fetchone()
        
        priority_names = {1: "Düşük", 2: "Normal", 3: "Yüksek"}
        priority_name = priority_names.get(new_priority, "Bilinmeyen")
        action_str = f"önceliği '{priority_name}' olarak değiştirildi"

        system_msg = f"Sistem Bilgisi: Bilet {action_str}."
        
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [dbo].[tFile]
            ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
            VALUES (?, ?, ?, ?, ?, ?, ?);
            SELECT SCOPE_IDENTITY();
        """, (b'', kBenutzer, now, '', 'message.html', '.html', 0))
        kFile_HtmlInhalt = int(cursor.fetchone()[0])
        
        cursor.execute("""
            SET NOCOUNT ON;
            INSERT INTO [Ticketsystem].[tNachricht]
            ([cInhalt], [dErstellung], [kTicket], [kBenutzer_Ersteller], [nRichtung], [dEmpfangen], [nVorgangserkennungGelaufen], [kFile_HtmlInhalt], [nVollstaendigAngelegt])
            VALUES (?, ?, ?, ?, 0, ?, 1, ?, 1);
        """, (system_msg, now, id, kBenutzer, now, kFile_HtmlInhalt))
        
        cursor.execute("""
            UPDATE [Ticketsystem].[tTicketEckdaten]
            SET [nAnzahlNachrichten] = [nAnzahlNachrichten] + 1,
                [dEmpfangLetzteNachricht] = ?,
                [nRichtungLetzteNachricht] = 0
            WHERE [kTicket] = ?
        """, (now, id))

        conn.commit()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        print(f"Update failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tickets/<int:id>/duedate', methods=['PATCH'])
def update_ticket_due_date(id):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    data = request.get_json()
    dFaelligAm = data.get('dFaelligAm', None)
    kBenutzer = data.get('kBenutzer', 1)

    if dFaelligAm is not None and dFaelligAm != "":
        try:
            dFaelligAm = datetime.datetime.fromisoformat(dFaelligAm)
        except ValueError:
            return jsonify({"error": "Geçersiz tarih formatı. YYYY-MM-DDTHH:MM şeklinde olmalı."}), 400
    else:
        dFaelligAm = None

    cursor = conn.cursor()
    try:
        now = datetime.datetime.now()
        cursor.execute("SELECT kKunde, cEindeutigeId FROM [Ticketsystem].[tTicket] WITH (NOLOCK) WHERE kTicket = ?", (id,))
        ticket_row = cursor.fetchone()
        if not ticket_row:
            return jsonify({"error": "Ticket not found"}), 404

        cursor.execute("""
            UPDATE [Ticketsystem].[tTicket]
            SET [dFaelligAm] = ?, [dAenderung] = ?
            WHERE [kTicket] = ?
        """, (dFaelligAm, now, id))

        if ticket_row[0]:
            cEindeutigeId = ticket_row[1] or str(id)
            due_label = dFaelligAm.strftime("%d.%m.%Y %H:%M") if dFaelligAm else "Kaldırıldı"
            system_msg = f"Sistem Bilgisi: Takip tarihi {due_label} olarak güncellendi."

            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [dbo].[tFile]
                ([bFile], [kBenutzer], [dErstellDatum], [cFileHash], [cFileName], [cFileType], [nFileSizeKB])
                VALUES (?, ?, ?, ?, ?, ?, ?);
                SELECT SCOPE_IDENTITY();
            """, (b'', kBenutzer, now, '', 'message.html', '.html', 0))
            kFile_HtmlInhalt = int(cursor.fetchone()[0])

            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO [Ticketsystem].[tNachricht]
                ([cInhalt], [dErstellung], [kTicket], [kBenutzer_Ersteller], [nRichtung], [dEmpfangen], [nVorgangserkennungGelaufen], [kFile_HtmlInhalt], [nVollstaendigAngelegt])
                VALUES (?, ?, ?, ?, 0, ?, 1, ?, 1);
            """, (system_msg, now, id, kBenutzer, now, kFile_HtmlInhalt))

            cursor.execute("""
                UPDATE [Ticketsystem].[tTicketEckdaten]
                SET [nAnzahlNachrichten] = [nAnzahlNachrichten] + 1,
                    [dEmpfangLetzteNachricht] = ?,
                    [nRichtungLetzteNachricht] = 0
                WHERE [kTicket] = ?
            """, (now, id))

        conn.commit()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        print(f"Update failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/ticket-reports/list', methods=['GET'])
def get_ticket_report_list():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        kBenutzer = request.args.get('kBenutzer', type=int)
        kStatus = request.args.get('kStatus', type=str)
        search_query = request.args.get('q', default='', type=str).strip()
        date_from = request.args.get('dateFrom', default='', type=str).strip()
        date_to = request.args.get('dateTo', default='', type=str).strip()
        limit = request.args.get('limit', default=100, type=int)
        if limit <= 0 or limit > 500:
            limit = 100

        where_clauses = ["t.[nIstInPapierkorb] = 0"]
        params = []

        if kBenutzer:
            where_clauses.append("(t.[kBenutzer_Ersteller] = ? OR t.[kBenutzer_Bearbeiter] = ? OR lm.[kBenutzer_Ersteller] = ?)")
            params.extend([kBenutzer, kBenutzer, kBenutzer])

        if kStatus:
            if kStatus == '1_2':
                where_clauses.append("t.[kStatus] IN (1, 2)")
            elif kStatus.isdigit():
                where_clauses.append("t.[kStatus] = ?")
                params.append(int(kStatus))

        if date_from:
            try:
                df = datetime.datetime.strptime(date_from, "%Y-%m-%d")
                dt_from = datetime.datetime(df.year, df.month, df.day, 0, 0, 0)
                where_clauses.append("COALESCE(lm.[dErstellung], t.[dAenderung], fm.[dErstellung], t.[dLoesung]) >= ?")
                params.append(dt_from)
            except Exception as e:
                print(f"date_from parse error: {e}")

        if date_to:
            try:
                dt = datetime.datetime.strptime(date_to, "%Y-%m-%d")
                dt_to = datetime.datetime(dt.year, dt.month, dt.day, 23, 59, 59)
                where_clauses.append("COALESCE(lm.[dErstellung], t.[dAenderung], fm.[dErstellung], t.[dLoesung]) <= ?")
                params.append(dt_to)
            except Exception as e:
                print(f"date_to parse error: {e}")

        if search_query:
            term = f"%{search_query}%"
            where_clauses.append("""(
                t.[cEindeutigeId] LIKE ? OR
                e.[cTitelErsteNachricht] LIKE ? OR
                e.[cInhaltErsteNachricht] LIKE ? OR
                c.[Firma] LIKE ? OR
                c.[KundenNr] LIKE ? OR
                EXISTS (
                    SELECT 1 FROM [Ticketsystem].[tNachricht] sn WITH (NOLOCK)
                    WHERE sn.[kTicket] = t.[kTicket] AND (sn.[cInhalt] LIKE ? OR sn.[cBeschreibung] LIKE ?)
                )
            )""")
            params.extend([term, term, term, term, term, term, term])

        where_sql = " AND ".join(where_clauses)
        if where_sql:
            where_sql = "WHERE " + where_sql

        query = f"""
        SELECT TOP (?)
               t.[kTicket],
               t.[cEindeutigeId],
               t.[kStatus],
               t.[nPrioritaet],
               t.[dAenderung],
               t.[dLoesung],
               t.[dFaelligAm],
               t.[kBenutzer_Ersteller],
               t.[kBenutzer_Bearbeiter],
               t.[kKunde],
               c.[KundenNr],
               c.[Firma],
               e.[cTitelErsteNachricht],
               e.[nAnzahlNachrichten],
               fm.[dErstellung] AS [dErstellung],
               lm.[kBenutzer_Ersteller] AS [kBenutzer_Letzter],
               lm.[dErstellung] AS [dLetzteNachricht],
               lm.[cInhalt] AS [cLetzteNachrichtInhalt],
               lm.[cBeschreibung] AS [cLetzteNachrichtTitel]
        FROM [Ticketsystem].[tTicket] t WITH (NOLOCK)
        LEFT JOIN [Custom].[KundenMaster] c WITH (NOLOCK) ON t.[kKunde] = c.[kKunde]
        LEFT JOIN [Ticketsystem].[tTicketEckdaten] e WITH (NOLOCK) ON t.[kTicket] = e.[kTicket]
        OUTER APPLY (
            SELECT TOP 1 [dErstellung]
            FROM [Ticketsystem].[tNachricht] n1 WITH (NOLOCK)
            WHERE n1.[kTicket] = t.[kTicket]
            ORDER BY n1.[dErstellung] ASC
        ) fm
        OUTER APPLY (
            SELECT TOP 1 [kBenutzer_Ersteller], [dErstellung], [cInhalt], [cBeschreibung]
            FROM [Ticketsystem].[tNachricht] n2 WITH (NOLOCK)
            WHERE n2.[kTicket] = t.[kTicket]
            ORDER BY n2.[dErstellung] DESC
        ) lm
        {where_sql}
        ORDER BY COALESCE(lm.[dErstellung], t.[dAenderung], fm.[dErstellung]) DESC
        """

        cursor.execute(query, [limit] + params)
        columns = [column[0] for column in cursor.description]
        results = []
        for row in cursor.fetchall():
            row_dict = dict(zip(columns, row))
            for key, value in row_dict.items():
                if isinstance(value, datetime.datetime):
                    row_dict[key] = value.isoformat()
            results.append(row_dict)

        return jsonify(results)
    except Exception as e:
        print(f"Report query failed: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route('/api/elster-statuses', methods=['GET', 'POST'])
def manage_elster_statuses():
    statuses = load_json_file(ELSTER_STATUS_FILE, ELSTER_DEFAULT_STATUSES)
    normalized = normalize_elster_statuses(statuses)

    if request.method == 'GET':
        return jsonify(normalized)

    data = request.get_json(silent=True) or {}
    submitted = data.get('statuses') or statuses
    normalized = normalize_elster_statuses(submitted)
    save_json_file(ELSTER_STATUS_FILE, normalized)
    return jsonify({'success': True, 'statuses': normalized})


@app.route('/api/elster-records', methods=['GET', 'POST'])
def manage_elster_records():
    statuses = normalize_elster_statuses(load_json_file(ELSTER_STATUS_FILE, ELSTER_DEFAULT_STATUSES))
    status_map = {str(status['id']): status for status in statuses}
    records = load_json_file(ELSTER_RECORDS_FILE, [])

    if request.method == 'GET':
        enriched = []
        for record in records:
            status_id = str(record.get('kStatus') or 1)
            status = status_map.get(status_id, {
                'id': int(status_id),
                'name': f'Durum {status_id}',
                'color': '#607d8b',
                'order': 999,
            })
            enriched.append({
                **record,
                'statusName': status['name'],
                'statusColor': status['color'],
                'statusOrder': status['order'],
                'customerText': record.get('customerText') or build_elster_customer_text(record)
            })

        enriched.sort(key=lambda item: (item['statusOrder'], -int(item.get('statusChangeOrder') or 0), item.get('id', 0)))
        return jsonify(enriched)

    data = request.get_json(silent=True) or {}
    k_kunde = data.get('kKunde')
    k_status = data.get('kStatus')
    user_name = data.get('userName', 'Bilinmiyor')

    if not k_kunde or k_status is None:
        return jsonify({'error': 'Müşteri ve durum bilgisi zorunludur.'}), 400

    customer = fetch_elster_customer_details(int(k_kunde))
    if not customer:
        return jsonify({'error': 'Müşteri detayları alınamadı.'}), 404

    customer_text = build_elster_customer_text(customer)
    now = datetime.datetime.now().isoformat()
    existing = None
    for record in records:
        if int(record.get('kKunde')) == int(k_kunde):
            existing = record
            break

    if existing:
        existing['kStatus'] = int(k_status)
        existing['customerText'] = customer_text
        existing['KundenNr'] = customer.get('KundenNr')
        existing['Firma'] = customer.get('Firma')
        existing['InhabeName'] = customer.get('InhabeName')
        existing['Strasse'] = customer.get('Strasse')
        existing['PLZ'] = customer.get('PLZ')
        existing['Ort'] = customer.get('Ort')
        existing['dAenderung'] = now
        existing['statusChangeOrder'] = int(existing.get('statusChangeOrder') or 0) + 1
        existing['userName'] = user_name
        record = existing
    else:
        next_id = max((int(item.get('id', 0)) for item in records), default=0) + 1
        record = {
            'id': next_id,
            'kKunde': int(k_kunde),
            'kStatus': int(k_status),
            'KundenNr': customer.get('KundenNr'),
            'Firma': customer.get('Firma'),
            'InhabeName': customer.get('InhabeName'),
            'Strasse': customer.get('Strasse'),
            'PLZ': customer.get('PLZ'),
            'Ort': customer.get('Ort'),
            'customerText': customer_text,
            'dAenderung': now,
            'statusChangeOrder': 1,
            'userName': user_name,
        }
        records.append(record)

    save_json_file(ELSTER_RECORDS_FILE, records)
    status = status_map.get(str(record.get('kStatus')), {
        'id': int(record.get('kStatus')),
        'name': f'Durum {record.get("kStatus")}',
        'color': '#607d8b',
        'order': 999,
    })
    record['statusName'] = status['name']
    record['statusColor'] = status['color']
    record['statusOrder'] = status['order']
    return jsonify({'success': True, 'record': record})


@app.route('/api/elster-records/<int:id>', methods=['PATCH'])
def update_elster_record(id):
    data = request.get_json(silent=True) or {}
    k_status = data.get('kStatus')
    user_name = data.get('userName', 'Bilinmiyor')
    if k_status is None:
        return jsonify({'error': 'Durum bilgisi zorunludur.'}), 400

    records = load_json_file(ELSTER_RECORDS_FILE, [])
    found = None
    for record in records:
        if int(record.get('id')) == id:
            found = record
            break

    if not found:
        return jsonify({'error': 'Kayıt bulunamadı.'}), 404

    found['kStatus'] = int(k_status)
    found['dAenderung'] = datetime.datetime.now().isoformat()
    found['statusChangeOrder'] = int(found.get('statusChangeOrder') or 0) + 1
    found['userName'] = user_name
    save_json_file(ELSTER_RECORDS_FILE, records)
    return jsonify({'success': True, 'record': found})


@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    
    if not username or not password:
        return jsonify({"error": "Kullanıcı adı ve şifre gerekli."}), 400
        
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500
        
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT kBenutzer, cName, cLogin, cPasswort FROM [eazybusiness].[dbo].[tBenutzer] WHERE cLogin = ?", (username,))
        row = cursor.fetchone()
        
        if not row:
            return jsonify({"error": "Kullanıcı bulunamadı."}), 401
            
        kBenutzer, cName, cLogin, cPasswort = row
        
        if cPasswort and cPasswort.startswith("$argon2"):
            is_valid = verify_jtl_argon2(cPasswort, password)
        else:
            is_valid = (cPasswort == password)
            
        if is_valid:
            return jsonify({
                "success": True, 
                "user": {
                    "kBenutzer": kBenutzer, 
                    "cName": cName or cLogin, 
                    "cLogin": cLogin
                }
            })
        else:
            return jsonify({"error": "Hatalı şifre."}), 401
            
    except Exception as e:
        print(f"Login error: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

catalog_lock = threading.Lock()
CATALOG_BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'catalog_backups')
os.makedirs(CATALOG_BACKUP_DIR, exist_ok=True)

DEFAULT_CATALOG_BRANDS = ['Noris', 'Quorion', 'Olympia', 'RCH', 'Lotus Pecas', 'Lacash']
DEFAULT_CATALOG_INDUSTRIES = ['Imbiss', 'Restaurant', 'Kiosk', 'Spätikauf', 'Berber', 'Market', 'Cafe']

KATALOG_IMAGE_DIR = os.path.join(app.static_folder, 'katalog', 'image')
os.makedirs(KATALOG_IMAGE_DIR, exist_ok=True)
ALLOWED_CATALOG_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'bmp', 'gif', 'avif', 'svg'}

def sanitize_folder_name(name):
    if not name:
        return ""
    tr_map = {'ç': 'c', 'Ç': 'c', 'ğ': 'g', 'Ğ': 'g', 'ı': 'i', 'İ': 'i', 
              'ö': 'o', 'Ö': 'o', 'ş': 's', 'Ş': 's', 'ü': 'u', 'Ü': 'u'}
    res = []
    for char in str(name):
        res.append(tr_map.get(char, char))
    s = "".join(res).lower().strip()
    s = re.sub(r'[^a-z0-9_-]+', '-', s)
    s = re.sub(r'-+', '-', s).strip('-_')
    return s

def get_product_folder(brand, model, product_id=None, existing_folder=None):
    if existing_folder:
        clean_existing = sanitize_folder_name(existing_folder)
        if clean_existing:
            return clean_existing
    b = sanitize_folder_name(brand) or 'urun'
    m = sanitize_folder_name(model) or str(product_id or 'yeni')
    folder = f"{b}_{m}".strip('_')
    return folder or f"urun_{product_id or int(time.time())}"

def ensure_product_image_folder(folder_name):
    target_dir = os.path.join(KATALOG_IMAGE_DIR, folder_name)
    os.makedirs(target_dir, exist_ok=True)
    return target_dir

def process_base64_image(base64_str, folder_name, index=0):
    try:
        match = re.match(r'^data:image/([a-zA-Z0-9\+\-]+);base64,(.+)$', base64_str)
        if not match:
            return base64_str
        ext = match.group(1).lower()
        if ext == 'jpeg': ext = 'jpg'
        b64data = match.group(2)
        raw_bytes = base64.b64decode(b64data)
        
        folder_dir = ensure_product_image_folder(folder_name)
        filename = f"img_{index}_{int(time.time() * 1000)}.{ext}"
        filepath = os.path.join(folder_dir, filename)
        with open(filepath, 'wb') as f:
            f.write(raw_bytes)
        return f"image/{folder_name}/{filename}"
    except Exception as e:
        print(f"Error saving base64 image: {e}")
        return base64_str

def get_catalog_data():
    with catalog_lock:
        raw_data = load_json_file(CATALOG_DATA_FILE, fallback=None)
        if raw_data is None:
            if os.path.exists(CATALOG_DATA_FILE):
                try:
                    with open(CATALOG_DATA_FILE, 'r', encoding='utf-8') as f:
                        raw_data = json.load(f)
                except Exception as e:
                    print(f"Direct catalog read failed: {e}")
        if isinstance(raw_data, list) and len(raw_data) > 0:
            products = raw_data
            brands = list(DEFAULT_CATALOG_BRANDS)
            industries = list(DEFAULT_CATALOG_INDUSTRIES)
            for p in products:
                b = p.get('brand')
                if b and b not in brands:
                    brands.append(b)
                for ind in p.get('industries', []):
                    if ind and ind not in industries:
                        industries.append(ind)
            catalog_obj = {
                "products": products,
                "brands": brands,
                "industries": industries,
                "version": int(time.time() * 1000),
                "lastModified": datetime.datetime.now().isoformat()
            }
            save_json_file(CATALOG_DATA_FILE, catalog_obj)
            return catalog_obj
        elif isinstance(raw_data, dict):
            if 'products' not in raw_data or not isinstance(raw_data['products'], list):
                raw_data['products'] = []
            if 'brands' not in raw_data or not isinstance(raw_data['brands'], list):
                raw_data['brands'] = list(DEFAULT_CATALOG_BRANDS)
            if 'industries' not in raw_data or not isinstance(raw_data['industries'], list):
                raw_data['industries'] = list(DEFAULT_CATALOG_INDUSTRIES)
            if 'version' not in raw_data:
                raw_data['version'] = int(time.time() * 1000)
            return raw_data
        else:
            return {
                "products": [],
                "brands": list(DEFAULT_CATALOG_BRANDS),
                "industries": list(DEFAULT_CATALOG_INDUSTRIES),
                "version": int(time.time() * 1000),
                "lastModified": datetime.datetime.now().isoformat()
            }

def save_catalog_data(catalog_obj, create_backup=True):
    with catalog_lock:
        catalog_obj['version'] = int(time.time() * 1000)
        catalog_obj['lastModified'] = datetime.datetime.now().isoformat()
        
        # Ensure brand and industries lists contain all values used in products
        brands = list(catalog_obj.get('brands', DEFAULT_CATALOG_BRANDS))
        industries = list(catalog_obj.get('industries', DEFAULT_CATALOG_INDUSTRIES))
        for p in catalog_obj.get('products', []):
            b = p.get('brand')
            if b and b not in brands:
                brands.append(b)
            for ind in p.get('industries', []):
                if ind and ind not in industries:
                    industries.append(ind)
        catalog_obj['brands'] = brands
        catalog_obj['industries'] = industries
        
        if create_backup:
            try:
                ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                backup_file = os.path.join(CATALOG_BACKUP_DIR, f"catalog_backup_{ts}.json")
                with open(backup_file, 'w', encoding='utf-8') as bf:
                    json.dump(catalog_obj, bf, ensure_ascii=False, indent=4)
                
                bak_path = f"{CATALOG_DATA_FILE}.bak"
                with open(bak_path, 'w', encoding='utf-8') as bf:
                    json.dump(catalog_obj, bf, ensure_ascii=False, indent=4)

                backups = sorted(os.listdir(CATALOG_BACKUP_DIR))
                if len(backups) > 30:
                    for old_b in backups[:-30]:
                        try:
                            os.remove(os.path.join(CATALOG_BACKUP_DIR, old_b))
                        except Exception:
                            pass
            except Exception as e:
                print(f"Catalog backup failed: {e}")
        
        save_json_file(CATALOG_DATA_FILE, catalog_obj)
        try:
            web_katalog_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'kassen.berlin', 'katalog')
            if os.path.isdir(web_katalog_dir):
                web_json_path = os.path.join(web_katalog_dir, 'catalog_data.json')
                web_js_path = os.path.join(web_katalog_dir, 'catalog_data.js')
                with open(web_json_path, 'w', encoding='utf-8') as wf:
                    json.dump(catalog_obj, wf, ensure_ascii=False, indent=4)
                with open(web_js_path, 'w', encoding='utf-8') as wjsf:
                    wjsf.write('window.KATALOG_DATA = ' + json.dumps(catalog_obj, ensure_ascii=False, indent=4) + ';')
        except Exception as e:
            print(f"Web catalog sync warning: {e}")
        return catalog_obj

@app.route('/api/catalog', methods=['GET', 'POST'])
def manage_catalog_data():
    if request.method == 'GET':
        catalog = get_catalog_data()
        is_v2 = request.args.get('v') == '2' or request.args.get('full') == '1'
        if is_v2:
            resp = make_response(jsonify(catalog))
        else:
            resp = make_response(jsonify(catalog.get('products', [])))
        
        resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
        resp.headers['Pragma'] = 'no-cache'
        resp.headers['Expires'] = '0'
        resp.headers['X-Catalog-Version'] = str(catalog.get('version', 0))
        return resp
    elif request.method == 'POST':
        payload = request.get_json()
        catalog = get_catalog_data()
        if isinstance(payload, list):
            catalog['products'] = payload
        elif isinstance(payload, dict):
            if 'products' in payload and isinstance(payload['products'], list):
                catalog['products'] = payload['products']
            if 'brands' in payload and isinstance(payload['brands'], list):
                catalog['brands'] = payload['brands']
            if 'industries' in payload and isinstance(payload['industries'], list):
                catalog['industries'] = payload['industries']
        save_catalog_data(catalog)
        return jsonify({"status": "success", "message": "Catalog data saved successfully", "version": catalog["version"]})

@app.route('/api/catalog/version', methods=['GET'])
def get_catalog_version():
    catalog = get_catalog_data()
    resp = make_response(jsonify({
        "version": catalog.get("version", 0),
        "count": len(catalog.get("products", [])),
        "lastModified": catalog.get("lastModified")
    }))
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp

@app.route('/api/catalog/upload-image', methods=['POST'])
def upload_catalog_image():
    brand = request.form.get('brand', '')
    model = request.form.get('model', '')
    product_id = request.form.get('productId', '')
    folder = request.form.get('folder', '')

    folder_name = get_product_folder(brand, model, product_id, folder)
    folder_dir = ensure_product_image_folder(folder_name)

    files = request.files.getlist('files')
    if not files and 'file' in request.files:
        files = [request.files['file']]
    if not files and 'images' in request.files:
        files = request.files.getlist('images')

    if not files:
        return jsonify({"error": "Hiçbir görsel dosyası seçilmedi."}), 400

    saved_urls = []
    for file in files:
        if not file or not file.filename:
            continue
        orig_name = file.filename
        ext = orig_name.rsplit('.', 1)[-1].lower() if '.' in orig_name else ''
        if ext not in ALLOWED_CATALOG_IMAGE_EXTENSIONS:
            continue

        raw_base = orig_name.rsplit('.', 1)[0]
        base_name = secure_filename(sanitize_folder_name(raw_base)) or f"img_{int(time.time()*1000)}"
        safe_fn = f"{base_name}.{ext}"
        dest_path = os.path.join(folder_dir, safe_fn)

        if os.path.exists(dest_path):
            safe_fn = f"{base_name}_{int(time.time() * 1000)}.{ext}"
            dest_path = os.path.join(folder_dir, safe_fn)

        file.save(dest_path)
        saved_urls.append(f"image/{folder_name}/{safe_fn}")

    if not saved_urls:
        return jsonify({"error": "Desteklenmeyen görsel formatı. Lütfen PNG, JPG veya WEBP formatında yükleyin."}), 400

    return jsonify({
        "success": True,
        "folder": folder_name,
        "urls": saved_urls,
        "url": saved_urls[0]
    })

@app.route('/api/catalog/product', methods=['POST'])
def save_single_product():
    req_data = request.get_json() or {}
    product = req_data.get('product', req_data)
    if not isinstance(product, dict) or not product.get('brand') or not product.get('model'):
        return jsonify({"error": "Marka ve Model alanları zorunludur!"}), 400

    catalog = get_catalog_data()
    products = catalog.get('products', [])

    prod_id = product.get('id')
    if not prod_id:
        prod_id = int(time.time() * 1000)
        product['id'] = prod_id

    # Normalization
    if 'images' not in product:
        product['images'] = [product['image']] if product.get('image') else []
    if 'price' not in product:
        product['price'] = ''
    if 'priceAylik' not in product:
        product['priceAylik'] = ''
    if 'priceDetay' not in product:
        product['priceDetay'] = ''
    if 'priceSatis' not in product:
        product['priceSatis'] = ''
    if 'priceSatisAylik' not in product:
        product['priceSatisAylik'] = ''
    if 'priceSatisDetay' not in product:
        product['priceSatisDetay'] = ''
    if 'priceHibrit' not in product:
        product['priceHibrit'] = ''
    if 'priceHibritAylik' not in product:
        product['priceHibritAylik'] = ''
    if 'priceHibritDetay' not in product:
        product['priceHibritDetay'] = ''
    if 'industries' not in product or not isinstance(product['industries'], list):
        product['industries'] = []

    # Associate image folder
    folder_name = get_product_folder(product.get('brand'), product.get('model'), prod_id, product.get('imageFolder'))
    product['imageFolder'] = folder_name
    ensure_product_image_folder(folder_name)

    # Process and convert any base64 images to physical files in the folder
    converted_images = []
    for idx, img_val in enumerate(product.get('images', [])):
        if isinstance(img_val, str) and img_val.startswith('data:image/'):
            converted_images.append(process_base64_image(img_val, folder_name, idx))
        else:
            converted_images.append(img_val)
    product['images'] = converted_images

    # Update or append
    found_idx = next((i for i, p in enumerate(products) if p.get('id') == prod_id), -1)
    if found_idx >= 0:
        products[found_idx] = product
    else:
        products.append(product)

    catalog['products'] = products
    save_catalog_data(catalog)
    return jsonify({
        "success": True,
        "product": product,
        "version": catalog["version"],
        "brands": catalog["brands"],
        "industries": catalog["industries"]
    })

@app.route('/api/catalog/delete-product', methods=['POST'])
def delete_single_product():
    req_data = request.get_json() or {}
    prod_id = req_data.get('id')
    if not prod_id:
        return jsonify({"error": "Ürün ID belirtilmelidir!"}), 400

    catalog = get_catalog_data()
    products = catalog.get('products', [])
    initial_len = len(products)
    products = [p for p in products if p.get('id') != prod_id]

    if len(products) == initial_len:
        # Also try matching as string/int
        products = [p for p in products if str(p.get('id')) != str(prod_id)]

    catalog['products'] = products
    save_catalog_data(catalog)
    return jsonify({
        "success": True,
        "deleted_id": prod_id,
        "version": catalog["version"],
        "count": len(products)
    })

@app.route('/api/catalog/reorder', methods=['POST'])
def reorder_catalog_products():
    req_data = request.get_json() or {}
    ordered_ids = req_data.get('ids', [])
    if not isinstance(ordered_ids, list):
        return jsonify({"error": "Geçersiz ID listesi"}), 400

    catalog = get_catalog_data()
    products = catalog.get('products', [])

    id_map = {str(p.get('id')): p for p in products}
    reordered = []
    for oid in ordered_ids:
        s_oid = str(oid)
        if s_oid in id_map:
            reordered.append(id_map.pop(s_oid))
    # Add any remaining products that weren't in ordered_ids
    for remaining in id_map.values():
        reordered.append(remaining)

    catalog['products'] = reordered
    save_catalog_data(catalog)
    return jsonify({"success": True, "version": catalog["version"]})

@app.route('/api/catalog/categories', methods=['GET', 'POST'])
def manage_catalog_categories():
    catalog = get_catalog_data()
    if request.method == 'GET':
        return jsonify({
            "brands": catalog.get('brands', []),
            "industries": catalog.get('industries', []),
            "version": catalog.get('version', 0)
        })
    elif request.method == 'POST':
        req_data = request.get_json() or {}
        if 'brands' in req_data and isinstance(req_data['brands'], list):
            catalog['brands'] = req_data['brands']
        if 'industries' in req_data and isinstance(req_data['industries'], list):
            catalog['industries'] = req_data['industries']
        
        # Add single brand/industry if requested
        new_brand = req_data.get('add_brand')
        if new_brand and new_brand not in catalog['brands']:
            catalog['brands'].append(new_brand)

        new_ind = req_data.get('add_industry')
        if new_ind and new_ind not in catalog['industries']:
            catalog['industries'].append(new_ind)

        save_catalog_data(catalog)
        return jsonify({
            "success": True,
            "brands": catalog['brands'],
            "industries": catalog['industries'],
            "version": catalog['version']
        })

@app.route('/api/catalog/backups', methods=['GET'])
def list_catalog_backups():
    backups = []
    if os.path.exists(CATALOG_BACKUP_DIR):
        for fname in sorted(os.listdir(CATALOG_BACKUP_DIR), reverse=True):
            if fname.endswith('.json'):
                fpath = os.path.join(CATALOG_BACKUP_DIR, fname)
                try:
                    stat = os.stat(fpath)
                    with open(fpath, 'r', encoding='utf-8') as f:
                        bdata = json.load(f)
                        pcount = len(bdata.get('products', [])) if isinstance(bdata, dict) else len(bdata)
                    backups.append({
                        "filename": fname,
                        "size": stat.st_size,
                        "time": datetime.datetime.fromtimestamp(stat.st_mtime).strftime("%d.%m.%Y %H:%M:%S"),
                        "productCount": pcount
                    })
                except Exception:
                    pass
    return jsonify({"backups": backups})

@app.route('/api/catalog/restore', methods=['POST'])
def restore_catalog_backup():
    req_data = request.get_json() or {}
    filename = req_data.get('filename')
    if not filename or '/' in filename or '\\' in filename:
        return jsonify({"error": "Geçersiz dosya adı"}), 400

    target = os.path.join(CATALOG_BACKUP_DIR, filename)
    if not os.path.exists(target):
        return jsonify({"error": "Yedek dosyası bulunamadı"}), 404

    try:
        with open(target, 'r', encoding='utf-8') as f:
            bdata = json.load(f)
        if isinstance(bdata, list):
            catalog = {
                "products": bdata,
                "brands": list(DEFAULT_CATALOG_BRANDS),
                "industries": list(DEFAULT_CATALOG_INDUSTRIES)
            }
        else:
            catalog = bdata
        
        save_catalog_data(catalog, create_backup=True)
        return jsonify({
            "success": True,
            "message": "Yedek başarıyla geri yüklendi",
            "version": catalog["version"],
            "count": len(catalog.get("products", []))
        })
    except Exception as e:
        return jsonify({"error": f"Geri yükleme başarısız: {e}"}), 500

POS_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pos_config.json')
POS_DEFAULT_CONFIG = {
    "pos_user_id": None,
    "statuses": [
        {"id": 100, "name": "Talep Edildi", "color": "#4caf50", "order": 1},
        {"id": 101, "name": "Beklemede", "color": "#ffb300", "order": 2}
    ],
    "suppliers": [
        {"id": 1, "name": "Tedarikçi A"}
    ],
    "models": [
        {"id": 1, "name": "Verifone V400m"}
    ]
}

@app.route('/api/pos-config', methods=['GET', 'POST'])
def manage_pos_config():
    if request.method == 'GET':
        return jsonify(load_json_file(POS_CONFIG_FILE, POS_DEFAULT_CONFIG))
    if request.method == 'POST':
        data = request.get_json()
        save_json_file(POS_CONFIG_FILE, data)
        return jsonify({"success": True})

POS_RECORDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pos_records.json')

@app.route('/api/pos-tickets', methods=['GET', 'POST'])
def manage_pos_tickets():
    if request.method == 'GET':
        return jsonify(load_json_file(POS_RECORDS_FILE, {}))
    if request.method == 'POST':
        data = request.get_json() # expects { ticket_id: status_id }
        records = load_json_file(POS_RECORDS_FILE, {})
        records.update(data)
        save_json_file(POS_RECORDS_FILE, records)
        return jsonify({"success": True})

LACASH_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lacash_config.json')
LACASH_DEFAULT_CONFIG = POS_DEFAULT_CONFIG

@app.route('/api/lacash-config', methods=['GET', 'POST'])
def manage_lacash_config():
    if request.method == 'GET':
        return jsonify(load_json_file(LACASH_CONFIG_FILE, LACASH_DEFAULT_CONFIG))
    if request.method == 'POST':
        data = request.get_json()
        save_json_file(LACASH_CONFIG_FILE, data)
        return jsonify({"success": True})

LACASH_RECORDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lacash_records.json')

@app.route('/api/lacash-tickets', methods=['GET', 'POST'])
def manage_lacash_tickets():
    if request.method == 'GET':
        return jsonify(load_json_file(LACASH_RECORDS_FILE, {}))
    if request.method == 'POST':
        data = request.get_json() # expects { ticket_id: status_id }
        records = load_json_file(LACASH_RECORDS_FILE, {})
        records.update(data)
        save_json_file(LACASH_RECORDS_FILE, records)
        return jsonify({"success": True})

LOTUS_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lotus_config.json')
LOTUS_DEFAULT_CONFIG = LACASH_DEFAULT_CONFIG

@app.route('/api/lotus-config', methods=['GET', 'POST'])
def manage_lotus_config():
    if request.method == 'GET':
        return jsonify(load_json_file(LOTUS_CONFIG_FILE, LOTUS_DEFAULT_CONFIG))
    if request.method == 'POST':
        data = request.get_json()
        save_json_file(LOTUS_CONFIG_FILE, data)
        return jsonify({"success": True})

LOTUS_RECORDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lotus_records.json')

@app.route('/api/lotus-tickets', methods=['GET', 'POST'])
def manage_lotus_tickets():
    if request.method == 'GET':
        return jsonify(load_json_file(LOTUS_RECORDS_FILE, {}))
    if request.method == 'POST':
        data = request.get_json() # expects { ticket_id: status_id }
        records = load_json_file(LOTUS_RECORDS_FILE, {})
        records.update(data)
        save_json_file(LOTUS_RECORDS_FILE, records)
        return jsonify({"success": True})

KARGO_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kargo_config.json')
KARGO_DEFAULT_CONFIG = POS_DEFAULT_CONFIG

@app.route('/api/kargo-config', methods=['GET', 'POST'])
def manage_kargo_config():
    if request.method == 'GET':
        return jsonify(load_json_file(KARGO_CONFIG_FILE, KARGO_DEFAULT_CONFIG))
    if request.method == 'POST':
        data = request.get_json()
        save_json_file(KARGO_CONFIG_FILE, data)
        return jsonify({"success": True})

KARGO_RECORDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kargo_records.json')

@app.route('/api/kargo-tickets', methods=['GET', 'POST'])
def manage_kargo_tickets():
    if request.method == 'GET':
        return jsonify(load_json_file(KARGO_RECORDS_FILE, {}))
    if request.method == 'POST':
        data = request.get_json() # expects { ticket_id: status_id }
        records = load_json_file(KARGO_RECORDS_FILE, {})
        records.update(data)
        save_json_file(KARGO_RECORDS_FILE, records)
        return jsonify({"success": True})

@app.route('/api/tse/scan', methods=['GET'])
def scan_tse():
    candidates = [
        os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'tools', 'TseInfoReader', 'TseInfoReader.exe')),
        os.path.join(app.static_folder, 'TseInfoReader', 'TseInfoReader.exe')
    ]
    exe_path = next((p for p in candidates if os.path.exists(p)), candidates[0])
    if not os.path.exists(exe_path):
        return jsonify({"error": f"TseInfoReader.exe bulunamadı: {exe_path}"}), 404
         
    try:
        result = subprocess.run([exe_path, '-a'], capture_output=True, text=True, check=False)
        output = result.stdout
        
        if "Hata:" in output:
             err_match = re.search(r'Hata: (.*)', output)
             err_msg = err_match.group(1) if err_match else "Bilinmeyen bir hata oluştu."
             return jsonify({"error": err_msg}), 400
             
        parsed = {}
        if "Software Versiyon:" in output:
             match = re.search(r'Software Versiyon:\s*(.*)', output)
             if match: parsed["TseSoftwareVersion"] = match.group(1).strip()
        if "TSE Serial" in output:
             match = re.search(r'TSE Serial\s*:\s*(.*)', output)
             if match: parsed["TseSerial"] = match.group(1).strip()
        if "BIS Kodu" in output:
             match = re.search(r'BIS Kodu\s*:\s*(.*)', output)
             if match: parsed["TseDescription"] = match.group(1).strip()
        if "Bitis Tarihi" in output:
             match = re.search(r'Bitis Tarihi\s*:\s*(.*)', output)
             if match: parsed["CertificateExpirationDateStr"] = match.group(1).strip()
             
        if not parsed:
             return jsonify({"error": "Veri okunamadı. USB'de TSE_INFO.DAT dosyası yok veya boş. Çıktı: " + output}), 400
             
        return jsonify(parsed)
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/tse/customer/<int:kKunde>', methods=['GET'])
def get_customer_tse(kKunde):
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Veritabanı bağlantısı başarısız."}), 500
    
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT kAttribut, cWertVarchar, dWertDateTime 
            FROM [Kunde].[tKundeEigenesFeld] 
            WHERE kKunde = ? AND kAttribut IN (244, 246, 247)
        """, (kKunde,))
        
        tse_data = {
            "TseSerial": "-",
            "TseDescription": "-",
            "CertificateExpirationDateStr": "-",
            "TseSoftwareVersion": "-"
        }
        
        for row in cursor.fetchall():
            kAttr = row[0]
            val_str = row[1]
            val_dt = row[2]
            
            if kAttr == 244:
                tse_data["TseSerial"] = val_str if val_str else "-"
            elif kAttr == 247:
                tse_data["TseDescription"] = val_str if val_str else "-"
            elif kAttr == 246:
                tse_data["CertificateExpirationDateStr"] = val_dt.strftime('%d.%m.%Y') if val_dt else "-"
                
        return jsonify(tse_data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

@app.route('/api/tse/save', methods=['POST'])
def save_tse():
    data = request.get_json()
    kKunde = data.get('kKunde')
    tse_serial = data.get('TseSerial')
    tse_desc = data.get('TseDescription')
    tse_date_str = data.get('CertificateExpirationDateStr')
    
    if not kKunde or not tse_serial:
         return jsonify({"error": "Müşteri ve TSE Seri No gereklidir."}), 400
         
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Veritabanı bağlantısı başarısız."}), 500
        
    cursor = conn.cursor()
    try:
        def upsert_varchar(kAttribut, value):
            cursor.execute("SELECT 1 FROM [Kunde].[tKundeEigenesFeld] WHERE kKunde = ? AND kAttribut = ?", (kKunde, kAttribut))
            if cursor.fetchone():
                cursor.execute("UPDATE [Kunde].[tKundeEigenesFeld] SET cWertVarchar = ? WHERE kKunde = ? AND kAttribut = ?", (value, kKunde, kAttribut))
            else:
                cursor.execute("INSERT INTO [Kunde].[tKundeEigenesFeld] (kKunde, kAttribut, cWertVarchar) VALUES (?, ?, ?)", (kKunde, kAttribut, value))
                
        def upsert_datetime(kAttribut, value_dt):
            cursor.execute("SELECT 1 FROM [Kunde].[tKundeEigenesFeld] WHERE kKunde = ? AND kAttribut = ?", (kKunde, kAttribut))
            if cursor.fetchone():
                cursor.execute("UPDATE [Kunde].[tKundeEigenesFeld] SET dWertDateTime = ? WHERE kKunde = ? AND kAttribut = ?", (value_dt, kKunde, kAttribut))
            else:
                cursor.execute("INSERT INTO [Kunde].[tKundeEigenesFeld] (kKunde, kAttribut, dWertDateTime) VALUES (?, ?, ?)", (kKunde, kAttribut, value_dt))

        upsert_varchar(244, tse_serial)
        if tse_desc:
            upsert_varchar(247, tse_desc)
            
        if tse_date_str and tse_date_str not in ["Invalid/Uninitialized", "Geçersiz/Tanımsız"]:
            try:
                dt_obj = datetime.datetime.strptime(tse_date_str, "%dd.%m.%Y")
            except ValueError:
                try:
                    dt_obj = datetime.datetime.strptime(tse_date_str, "%d.%m.%Y")
                except ValueError:
                    dt_obj = None
            if dt_obj:
                upsert_datetime(246, dt_obj)
                
        conn.commit()
        return jsonify({"success": True})
    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@app.route('/api/rma/save-pdf', methods=['POST'])
def save_rma_pdf():
    try:
        data = request.get_json() or {}
        kunden_nr = str(data.get('kundenNr') or '').strip()
        filename = str(data.get('filename') or '').strip()
        pdf_base64 = data.get('pdfBase64') or ''
        
        if not kunden_nr:
            return jsonify({"error": "Müşteri numarası gereklidir."}), 400
        if not pdf_base64:
            return jsonify({"error": "PDF verisi eksik."}), 400
            
        # Linux mount path requested (/mnt/Ortak_Alan/2026/kunden/Nolular)
        # with fallback to Windows network share (\\fileserver\Ortak_Alan\2026\kunden\Nolular) in Windows dev environment
        candidate_paths = [
            '/mnt/Ortak_Alan/2026/kunden/Nolular',
            r'\mnt\Ortak_Alan\2026\kunden\Nolular',
            r'\\fileserver\Ortak_Alan\2026\kunden\Nolular'
        ]
        base_path = None
        for p in candidate_paths:
            if os.path.exists(p):
                base_path = p
                break
                
        if not base_path:
            base_path = '/mnt/Ortak_Alan/2026/kunden/Nolular'
            if not os.path.exists(base_path):
                return jsonify({"error": f"Ağ klasörüne erişilemedi: {base_path}"}), 500
            
        num_match = re.search(r'\d+', kunden_nr)
        pure_num = num_match.group(0) if num_match else kunden_nr
        
        target_folder_name = None
        entries = [d for d in os.listdir(base_path) if os.path.isdir(os.path.join(base_path, d))]
        
        patterns = []
        if kunden_nr != pure_num:
            patterns.append(re.compile(rf'^{re.escape(kunden_nr)}(?:[^\d].*)?$', re.IGNORECASE))
        patterns.extend([
            re.compile(rf'^{re.escape(pure_num)}(?:[^\d].*)?$', re.IGNORECASE),
            re.compile(rf'^S-{re.escape(pure_num)}(?:[^\d].*)?$', re.IGNORECASE),
            re.compile(rf'^M-{re.escape(pure_num)}(?:[^\d].*)?$', re.IGNORECASE),
            re.compile(rf'^[A-Za-z]+-{re.escape(pure_num)}(?:[^\d].*)?$', re.IGNORECASE),
            re.compile(rf'\b{re.escape(pure_num)}\b', re.IGNORECASE)
        ])
        
        for idx, pat in enumerate(patterns):
            for d in entries:
                if (pat.search(d) if idx == len(patterns)-1 else pat.match(d)):
                    target_folder_name = d
                    break
            if target_folder_name:
                break
                
        if not target_folder_name:
            target_folder_name = kunden_nr
            full_cust_path = os.path.join(base_path, target_folder_name)
            os.makedirs(full_cust_path, exist_ok=True)
        else:
            full_cust_path = os.path.join(base_path, target_folder_name)
            
        rma_path = os.path.join(full_cust_path, "RMA")
        os.makedirs(rma_path, exist_ok=True)
        
        safe_name = re.sub(r'[\\/:*?"<>|]', '_', filename).strip()
        if not safe_name.lower().endswith('.pdf'):
            safe_name += '.pdf'
            
        final_file_path = os.path.join(rma_path, safe_name)
        
        if ',' in pdf_base64:
            pdf_base64 = pdf_base64.split(',', 1)[1]
        pdf_bytes = base64.b64decode(pdf_base64)
        
        with open(final_file_path, 'wb') as f:
            f.write(pdf_bytes)
            
        # Convert to Windows network share path for Windows users
        win_file_path = final_file_path.replace('/', '\\')
        if win_file_path.startswith('\\mnt\\Ortak_Alan'):
            win_file_path = '\\\\fileserver\\Ortak_Alan' + win_file_path[len('\\mnt\\Ortak_Alan'):]
        elif win_file_path.startswith('mnt\\Ortak_Alan'):
            win_file_path = '\\\\fileserver\\Ortak_Alan' + win_file_path[len('mnt\\Ortak_Alan'):]
        elif 'Ortak_Alan' in win_file_path and not win_file_path.startswith('\\\\fileserver\\Ortak_Alan'):
            idx = win_file_path.find('Ortak_Alan')
            win_file_path = '\\\\fileserver\\' + win_file_path[idx:]

        return jsonify({
            "success": True,
            "filePath": win_file_path,
            "folderPath": rma_path,
            "customerFolder": target_folder_name
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# =========================================================
# KASA HABERLERİ & MEVZUAT RADARI API ENDPOINTS
# =========================================================
import sys as _sys
_kasahaberleri_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kasahaberleri')
if _kasahaberleri_dir not in _sys.path:
    _sys.path.insert(0, _kasahaberleri_dir)

from news_service import (
    load_news_store,
    save_news_store,
    refresh_news,
    build_article_reader_content,
    ask_kasa_knowledge_ai,
    call_gemini_json,
    CATEGORY_META,
    DEFAULT_QUERIES
)


@app.route('/api/kasahaberleri', methods=['GET'])
def api_get_kasahaberleri():
    try:
        store = load_news_store()
        return jsonify({
            "success": True,
            "last_updated": store.get("last_updated"),
            "categories": CATEGORY_META,
            "queries": store.get("queries", DEFAULT_QUERIES),
            "articles": store.get("articles", [])
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/kasahaberleri/fetch', methods=['POST'])
def api_fetch_kasahaberleri():
    try:
        payload = request.get_json(silent=True) or {}
        days = int(payload.get("days", 30))
        max_new = int(payload.get("max_new", 20))
        stats = refresh_news(max_new_items=max_new, days=days)
        store = load_news_store()
        return jsonify({
            "success": True,
            "added_count": stats.get("added_count", 0),
            "total_count": stats.get("total_count", 0),
            "last_updated": store.get("last_updated"),
            "articles": store.get("articles", [])
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/kasahaberleri/read', methods=['POST'])
def api_read_kasahaberi():
    try:
        payload = request.get_json(silent=True) or {}
        article_id = str(payload.get("id") or "").strip()
        force_refresh = bool(payload.get("force_refresh", False))
        if not article_id:
            return jsonify({"error": "Haber ID gereklidir."}), 400
        res = build_article_reader_content(article_id, force_refresh=force_refresh)
        if "error" in res:
            return jsonify(res), 404
        return jsonify({"success": True, **res})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/kasahaberleri/update-item', methods=['POST'])
def api_update_kasahaberi_item():
    try:
        payload = request.get_json(silent=True) or {}
        article_id = str(payload.get("id") or "").strip()
        action = str(payload.get("action") or "").strip()
        if not article_id:
            return jsonify({"error": "Haber ID gereklidir."}), 400

        store = load_news_store()
        articles = store.get("articles", [])

        if action == "delete":
            store["articles"] = [a for a in articles if a.get("id") != article_id]
            save_news_store(store)
            return jsonify({"success": True})

        target = next((a for a in articles if a.get("id") == article_id), None)
        if not target:
            return jsonify({"error": "Haber bulunamadı."}), 404

        if "is_bookmarked" in payload:
            target["is_bookmarked"] = bool(payload["is_bookmarked"])
        if "is_read" in payload:
            target["is_read"] = bool(payload["is_read"])
        if "user_note" in payload:
            target["user_note"] = str(payload["user_note"] or "").strip()

        save_news_store(store)
        return jsonify({"success": True, "article": target})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/kasahaberleri/ask', methods=['POST'])
def api_ask_kasahaberleri():
    try:
        payload = request.get_json(silent=True) or {}
        question = str(payload.get("question") or "").strip()
        res = ask_kasa_knowledge_ai(question)
        if "error" in res:
            return jsonify(res), 400
        return jsonify({"success": True, **res})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route('/api/kasahaberleri/queries', methods=['POST'])
def api_save_kasahaberleri_queries():
    try:
        payload = request.get_json(silent=True) or {}
        queries = payload.get("queries")
        if payload.get("reset"):
            queries = list(DEFAULT_QUERIES)
        if not isinstance(queries, list) or len(queries) == 0:
            return jsonify({"error": "Geçerli bir sorgu listesi gereklidir."}), 400

        cleaned = []
        for q in queries:
            if isinstance(q, dict) and q.get("query"):
                cleaned.append({
                    "query": str(q["query"]).strip(),
                    "category": str(q.get("category") or "sektor").strip(),
                    "label": str(q.get("label") or q["query"]).strip()
                })
        store = load_news_store()
        store["queries"] = cleaned or list(DEFAULT_QUERIES)
        save_news_store(store)
        return jsonify({"success": True, "queries": store["queries"]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# =========================================================
# WIKI.JS INTEGRATION FOR TICKETS
# =========================================================
import urllib.request as _urllib_req
import urllib.error as _urllib_err
import urllib.parse as _urllib_parse

WIKI_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'wiki_config.json')
WIKI_DEFAULT_CONFIG = {
    "base_url": os.getenv("WIKI_BASE_URL", "http://192.168.178.82:3000").rstrip("/"),
    "locale": os.getenv("WIKI_LOCALE", "de").strip("/"),
    "api_key": os.getenv("WIKI_API_KEY", "").strip(),
    "default_folder": os.getenv("WIKI_DEFAULT_FOLDER", "cozumler").strip("/")
}
_wiki_pages_cache = {"timestamp": 0, "pages": []}
WIKI_CACHE_TTL = 45  # seconds


def load_wiki_config():
    cfg = load_json_file(WIKI_CONFIG_FILE, WIKI_DEFAULT_CONFIG)
    if not isinstance(cfg, dict):
        cfg = dict(WIKI_DEFAULT_CONFIG)
    base_url = str(cfg.get("base_url") or WIKI_DEFAULT_CONFIG["base_url"]).strip().rstrip("/")
    locale = str(cfg.get("locale") or WIKI_DEFAULT_CONFIG["locale"]).strip().strip("/") or "de"
    api_key = str(cfg.get("api_key") or os.getenv("WIKI_API_KEY") or "").strip()
    default_folder = str(cfg.get("default_folder") or "cozumler").strip().strip("/")
    return {
        "base_url": base_url,
        "locale": locale,
        "api_key": api_key,
        "default_folder": default_folder
    }


def normalize_wiki_text(text: str) -> str:
    if not text:
        return ""
    tr_map = str.maketrans("çğıöşüÇĞİÖŞÜäöüßÄÖÜ", "cgiosuCGIOSUaousAOU")
    cleaned = str(text).translate(tr_map).lower()
    return re.sub(r"[^a-z0-9\s/_-]", " ", cleaned)


def slugify_wiki_Segment(text: str) -> str:
    norm = normalize_wiki_text(text)
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")
    return slug[:80] or "cozum"


def wiki_graphql_request(query: str, variables: dict = None, timeout: int = 8):
    cfg = load_wiki_config()
    gql_url = f"{cfg['base_url']}/graphql"
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "PanelTicketWikiIntegration/1.0"
    }
    if cfg["api_key"]:
        headers["Authorization"] = f"Bearer {cfg['api_key']}"

    payload = {"query": query}
    if variables is not None:
        payload["variables"] = variables

    req = _urllib_req.Request(
        gql_url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST"
    )
    try:
        with _urllib_req.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            parsed = json.loads(raw)
            if "errors" in parsed and parsed["errors"]:
                err_msg = parsed["errors"][0].get("message", "GraphQL Hatası")
                return parsed.get("data"), err_msg
            return parsed.get("data"), None
    except _urllib_err.HTTPError as he:
        err_body = ""
        try:
            err_body = he.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        if he.code in (401, 403):
            return None, f"Wiki API yetkilendirme hatası (HTTP {he.code}). Lütfen Wiki API Anahtarını kontrol edin."
        return None, f"Wiki sunucu hatası (HTTP {he.code}): {err_body}"
    except Exception as e:
        return None, f"Wiki sunucusuna ({cfg['base_url']}) bağlanılamadı: {str(e)}"


def fetch_all_wiki_pages(force_refresh: bool = False):
    now = time.time()
    if not force_refresh and _wiki_pages_cache["pages"] and (now - _wiki_pages_cache["timestamp"] < WIKI_CACHE_TTL):
        return _wiki_pages_cache["pages"], None

    query = """
    query ListAllPages {
      pages {
        list(orderBy: TITLE) {
          id
          path
          locale
          title
          description
          updatedAt
        }
      }
    }
    """
    data, err = wiki_graphql_request(query)
    if data and "pages" in data and isinstance(data["pages"].get("list"), list):
        pages = data["pages"]["list"]
        _wiki_pages_cache["pages"] = pages
        _wiki_pages_cache["timestamp"] = now
        return pages, None
    return _wiki_pages_cache["pages"] or [], err


def extract_wiki_folders(pages: list, default_folder: str = "cozumler") -> list:
    folders = set()
    if default_folder:
        folders.add(default_folder.strip("/"))
    for p in pages:
        path_str = str(p.get("path") or "").strip("/")
        if "/" in path_str:
            parts = path_str.split("/")[:-1]
            curr = ""
            for part in parts:
                curr = f"{curr}/{part}" if curr else part
                folders.add(curr)
    sorted_folders = sorted(f for f in folders if f)
    return sorted_folders


@app.route('/api/wiki/config', methods=['GET', 'POST'])
def api_wiki_config():
    if request.method == 'POST':
        payload = request.get_json(silent=True) or {}
        current = load_wiki_config()
        base_url = str(payload.get("base_url") or current["base_url"]).strip().rstrip("/")
        locale = str(payload.get("locale") or current["locale"]).strip().strip("/") or "de"
        default_folder = str(payload.get("default_folder") or current["default_folder"]).strip().strip("/") or "cozumler"
        api_key = current["api_key"]
        if "api_key" in payload:
            new_key = str(payload.get("api_key") or "").strip()
            if new_key != "***" and not new_key.endswith("..."):
                api_key = new_key

        updated = {
            "base_url": base_url,
            "locale": locale,
            "api_key": api_key,
            "default_folder": default_folder
        }
        save_json_file(WIKI_CONFIG_FILE, updated)
        _wiki_pages_cache["timestamp"] = 0
        pages, err = fetch_all_wiki_pages(force_refresh=True)
        return jsonify({
            "success": True,
            "base_url": updated["base_url"],
            "locale": updated["locale"],
            "default_folder": updated["default_folder"],
            "has_api_key": bool(updated["api_key"]),
            "connected": err is None,
            "page_count": len(pages),
            "connection_error": err
        })

    cfg = load_wiki_config()
    test_conn = request.args.get("test") == "1"
    pages = []
    err = None
    if test_conn:
        pages, err = fetch_all_wiki_pages(force_refresh=True)
    return jsonify({
        "success": True,
        "base_url": cfg["base_url"],
        "locale": cfg["locale"],
        "default_folder": cfg["default_folder"],
        "has_api_key": bool(cfg["api_key"]),
        "connected": (err is None) if test_conn else None,
        "page_count": len(pages) if test_conn else None,
        "connection_error": err
    })


@app.route('/api/wiki/folders', methods=['GET'])
def api_wiki_folders():
    cfg = load_wiki_config()
    pages, err = fetch_all_wiki_pages()
    folders = extract_wiki_folders(pages, cfg["default_folder"])
    return jsonify({
        "success": True,
        "folders": folders,
        "default_folder": cfg["default_folder"],
        "base_url": cfg["base_url"],
        "locale": cfg["locale"],
        "has_api_key": bool(cfg["api_key"]),
        "warning": err
    })


@app.route('/api/wiki/search', methods=['GET'])
def api_wiki_search():
    q = (request.args.get("q") or "").strip()
    cfg = load_wiki_config()
    pages, list_err = fetch_all_wiki_pages()
    folders = extract_wiki_folders(pages, cfg["default_folder"])

    def format_page_item(p, score=1):
        loc = p.get("locale") or cfg["locale"]
        path_clean = str(p.get("path") or "").lstrip("/")
        folder = "/".join(path_clean.split("/")[:-1]) if "/" in path_clean else ""
        return {
            "id": p.get("id"),
            "title": p.get("title") or path_clean,
            "description": p.get("description") or "",
            "path": path_clean,
            "folder": folder,
            "locale": loc,
            "url": f"{cfg['base_url']}/{loc}/{path_clean}",
            "updatedAt": p.get("updatedAt") or "",
            "score": score
        }

    # If query is empty, return recent/all pages (up to 25)
    if not q:
        sorted_pages = sorted(pages, key=lambda x: x.get("updatedAt") or "", reverse=True)[:25]
        return jsonify({
            "success": True,
            "query": "",
            "results": [format_page_item(p) for p in sorted_pages],
            "folders": folders,
            "base_url": cfg["base_url"],
            "locale": cfg["locale"],
            "has_api_key": bool(cfg["api_key"]),
            "warning": list_err
        })

    # 1. Keyword scoring on all pages (title, path/folder, description)
    norm_q = normalize_wiki_text(q)
    stop_words = {"ve", "ile", "icin", "bir", "bu", "su", "mi", "mu", "de", "da", "den", "dan", "var", "yok", "olan", "und", "der", "die", "das", "mit", "bei", "von"}
    tokens = [t for t in norm_q.split() if len(t) >= 2 and t not in stop_words]
    if not tokens and norm_q.strip():
        tokens = [norm_q.strip()]

    scored_by_id = {}
    for p in pages:
        pid = p.get("id")
        title_norm = normalize_wiki_text(p.get("title") or "")
        desc_norm = normalize_wiki_text(p.get("description") or "")
        path_norm = normalize_wiki_text(p.get("path") or "")

        score = 0
        if norm_q and norm_q in title_norm:
            score += 15
        if norm_q and norm_q in path_norm:
            score += 10
        if norm_q and norm_q in desc_norm:
            score += 8

        for tok in tokens:
            if tok in title_norm:
                score += 6
            if tok in path_norm:
                score += 4
            if tok in desc_norm:
                score += 2

        if score > 0:
            scored_by_id[pid] = format_page_item(p, score=score)

    # 2. Also run Wiki.js full-text search (matches inside page body content!)
    search_query = """
    query SearchPages($query: String!) {
      pages {
        search(query: $query) {
          results {
            id
            title
            description
            path
            locale
          }
        }
      }
    }
    """
    s_data, s_err = wiki_graphql_request(search_query, {"query": q}, timeout=6)
    if s_data and "pages" in s_data and isinstance(s_data["pages"].get("search", {}).get("results"), list):
        for sp in s_data["pages"]["search"]["results"]:
            sp_id = sp.get("id")
            if sp_id in scored_by_id:
                scored_by_id[sp_id]["score"] += 10
            else:
                scored_by_id[sp_id] = format_page_item(sp, score=10)

    results = sorted(scored_by_id.values(), key=lambda x: x["score"], reverse=True)[:15]
    return jsonify({
        "success": True,
        "query": q,
        "results": results,
        "folders": folders,
        "base_url": cfg["base_url"],
        "locale": cfg["locale"],
        "has_api_key": bool(cfg["api_key"]),
        "warning": list_err or s_err
    })


@app.route('/api/wiki/page/<int:page_id>', methods=['GET'])
def api_wiki_get_page(page_id):
    cfg = load_wiki_config()
    query = """
    query GetSinglePage($id: Int!) {
      pages {
        single(id: $id) {
          id
          path
          locale
          title
          description
          content
          updatedAt
        }
      }
    }
    """
    data, err = wiki_graphql_request(query, {"id": page_id})
    if err or not data or not data.get("pages", {}).get("single"):
        return jsonify({"error": err or "Wiki sayfası bulunamadı."}), 404

    page = data["pages"]["single"]
    loc = page.get("locale") or cfg["locale"]
    path_clean = str(page.get("path") or "").lstrip("/")
    return jsonify({
        "success": True,
        "page": {
            "id": page.get("id"),
            "title": page.get("title") or path_clean,
            "description": page.get("description") or "",
            "path": path_clean,
            "locale": loc,
            "content": page.get("content") or "",
            "updatedAt": page.get("updatedAt") or "",
            "url": f"{cfg['base_url']}/{loc}/{path_clean}"
        }
    })


@app.route('/api/wiki/summarize-ticket', methods=['POST'])
def api_wiki_summarize_ticket():
    payload = request.get_json(silent=True) or {}
    ticket_id = payload.get("ticket_id")
    title = str(payload.get("title") or "").strip()
    messages = payload.get("messages") or []

    cfg = load_wiki_config()
    pages, _ = fetch_all_wiki_pages()
    folders = extract_wiki_folders(pages, cfg["default_folder"])

    # If ticket_id is given and messages not passed, fetch from DB
    if ticket_id and not messages:
        conn = get_db_connection()
        if conn:
            try:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT e.cTitelErsteNachricht
                    FROM [Ticketsystem].[tTicketEckdaten] e WITH (NOLOCK)
                    WHERE e.kTicket = ?
                """, (ticket_id,))
                r = cursor.fetchone()
                if r and r[0] and not title:
                    title = r[0]

                cursor.execute("""
                    SELECT cInhalt, nRichtung, dErstellung
                    FROM [Ticketsystem].[tNachricht] WITH (NOLOCK)
                    WHERE kTicket = ?
                    ORDER BY dErstellung ASC
                """, (ticket_id,))
                for m_row in cursor.fetchall():
                    txt = (m_row[0] or "").strip()
                    if txt and not txt.startswith("Sistem Bilgisi:"):
                        messages.append({
                            "role": "Destek Ekibi" if m_row[1] == 0 else "Müşteri",
                            "text": txt
                        })
            except Exception as e:
                print(f"[wiki] Ticket mesajları okunamadı: {e}")
            finally:
                conn.close()

    conv_lines = []
    for m in messages:
        if isinstance(m, dict):
            txt = str(m.get("text") or m.get("cInhalt") or "").strip()
            role = m.get("role") or ("Destek" if m.get("nRichtung") == 0 else "Müşteri")
        else:
            txt = str(m).strip()
            role = "Mesaj"
        if txt and not txt.startswith("Sistem Bilgisi:"):
            conv_lines.append(f"[{role}]: {txt}")

    conversation_text = "\n".join(conv_lines)
    clean_title = title or "Teknik Destek Çözümü"
    default_slug = slugify_wiki_Segment(clean_title)

    # Try AI summary via Gemini
    prompt = f"""Sen teknik destek ekibinin iç bilgi bankası (Wiki) yazarısın.
Aşağıdaki destek biletinin (Ticket) başlığını ve mesaj geçmişini inceleyerek, gelecekte benzer bir sorun başka bir müşteride yaşandığında ekip arkadaşlarımızın hızlıca uygulayabileceği **genel, net ve müşteri özel bilgilerinden (firma adı, telefon, müşteri no vb.) arındırılmış** bir Wiki çözüm sayfası hazırla.

Mevcut Wiki Klasörleri: {json.dumps(folders, ensure_ascii=False)}

Bilet Başlığı: {clean_title}
Mesaj Geçmişi:
{conversation_text[:4000]}

Lütfen aşağıdaki JSON formatında yanıt ver:
{{
  "title": "Wiki sayfası için net ve anlaşılır başlık",
  "slug": "url-uyumlu-kisa-sayfa-adi",
  "folder": "Mevcut klasörlerden en uygunu veya yeni mantıklı klasör adı (örn: {cfg['default_folder']})",
  "description": "Sorun ve çözümün 1 cümlelik kısa özeti",
  "tags": ["etiket1", "etiket2"],
  "content": "## 🔍 Sorun / Belirti\\n...\\n\\n## 🛠️ Çözüm Adımları\\n1. ...\\n\\n## 💡 Önemli Notlar\\n..."
}}
"""
    parsed, err = call_gemini_json(prompt, temperature=0.2, max_tokens=2500)
    if parsed and isinstance(parsed, dict) and parsed.get("content"):
        return jsonify({
            "success": True,
            "ai_generated": True,
            "title": str(parsed.get("title") or clean_title).strip(),
            "slug": slugify_wiki_Segment(parsed.get("slug") or clean_title),
            "folder": str(parsed.get("folder") or cfg["default_folder"]).strip().strip("/"),
            "description": str(parsed.get("description") or f"{clean_title} için çözüm rehberi").strip(),
            "tags": parsed.get("tags") if isinstance(parsed.get("tags"), list) else ["ticket-cozum"],
            "content": str(parsed.get("content")).strip()
        })

    # Fallback template if Gemini is unavailable
    fallback_md = f"""## 🔍 Konu / Sorun
**{clean_title}**

## 🛠️ Uygulanan Çözüm
{conversation_text if conversation_text else 'Çözüm detaylarını buraya yazın...'}

## 💡 Ek Notlar
- Bilet üzerinden kaydedilmiştir.
"""
    return jsonify({
        "success": True,
        "ai_generated": False,
        "ai_warning": err,
        "title": clean_title,
        "slug": default_slug,
        "folder": cfg["default_folder"],
        "description": f"{clean_title} konusu için çözüm notları",
        "tags": ["ticket-cozum"],
        "content": fallback_md
    })


@app.route('/api/wiki/pages', methods=['POST'])
def api_wiki_create_page():
    payload = request.get_json(silent=True) or {}
    cfg = load_wiki_config()

    title = str(payload.get("title") or "").strip()
    folder = str(payload.get("folder") or cfg["default_folder"]).strip().strip("/")
    slug = slugify_wiki_Segment(payload.get("slug") or title)
    description = str(payload.get("description") or f"{title} çözüm sayfası").strip()
    content = str(payload.get("content") or "").strip()
    tags_raw = payload.get("tags")
    locale = str(payload.get("locale") or cfg["locale"]).strip().strip("/") or "de"

    if not title or not content:
        return jsonify({"error": "Sayfa başlığı ve çözüm içeriği zorunludur."}), 400

    if isinstance(tags_raw, list):
        tags = [str(t).strip() for t in tags_raw if str(t).strip()]
    elif isinstance(tags_raw, str) and tags_raw.strip():
        tags = [t.strip() for t in tags_raw.split(",") if t.strip()]
    else:
        tags = ["ticket-cozum"]

    full_path = f"{folder}/{slug}" if folder else slug
    full_path = re.sub(r"/+", "/", full_path).strip("/")

    mutation = """
    mutation CreateWikiPage(
      $content: String!,
      $description: String!,
      $editor: String!,
      $isPublished: Boolean!,
      $isPrivate: Boolean!,
      $locale: String!,
      $path: String!,
      $tags: [String]!,
      $title: String!
    ) {
      pages {
        create(
          content: $content,
          description: $description,
          editor: $editor,
          isPublished: $isPublished,
          isPrivate: $isPrivate,
          locale: $locale,
          path: $path,
          tags: $tags,
          title: $title
        ) {
          responseResult {
            succeeded
            errorCode
            slug
            message
          }
          page {
            id
            path
            title
          }
        }
      }
    }
    """

    variables = {
        "content": content,
        "description": description,
        "editor": "markdown",
        "isPublished": True,
        "isPrivate": False,
        "locale": locale,
        "path": full_path,
        "tags": tags,
        "title": title
    }

    data, err = wiki_graphql_request(mutation, variables, timeout=12)
    if err:
        return jsonify({
            "error": err,
            "fallback_url": f"{cfg['base_url']}/{locale}/{full_path}"
        }), 502

    create_res = (data or {}).get("pages", {}).get("create", {})
    resp_result = create_res.get("responseResult") or {}

    # If duplicate path error, append short timestamp suffix and retry once
    if not resp_result.get("succeeded"):
        err_slug = str(resp_result.get("slug") or "")
        if "Duplicate" in err_slug or resp_result.get("errorCode") == 6002:
            full_path = f"{full_path}-{int(time.time()) % 10000}"
            variables["path"] = full_path
            data, err = wiki_graphql_request(mutation, variables, timeout=12)
            if not err and data:
                create_res = data.get("pages", {}).get("create", {})
                resp_result = create_res.get("responseResult") or {}

    if not resp_result.get("succeeded"):
        msg = resp_result.get("message") or "Wiki sayfası oluşturulamadı (Yetki veya API anahtarı eksik olabilir)."
        return jsonify({
            "error": msg,
            "fallback_url": f"{cfg['base_url']}/{locale}/{full_path}"
        }), 400

    # Clear page cache so new page is immediately searchable
    _wiki_pages_cache["timestamp"] = 0
    created_page = create_res.get("page") or {}
    final_path = created_page.get("path") or full_path

    return jsonify({
        "success": True,
        "page": {
            "id": created_page.get("id"),
            "title": created_page.get("title") or title,
            "path": final_path,
            "url": f"{cfg['base_url']}/{locale}/{final_path}"
        }
    })


# ==============================================================================
# CUSTOMER GEOCODING CACHE & INCREMENTAL BATCH SCANNER (Müşteri Haritası)
# ==============================================================================
GEOCODE_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'geocode_cache.json')
_geocode_lock = threading.Lock()
_geocode_cache_mem = None
_geocode_job = {
    "running": False,
    "stop_requested": False,
    "total": 0,
    "processed": 0,
    "found": 0,
    "not_found": 0,
    "errors": 0,
    "current_label": "",
    "started_at": None,
    "finished_at": None,
}


def _load_geocode_cache():
    global _geocode_cache_mem
    with _geocode_lock:
        if _geocode_cache_mem is not None:
            return _geocode_cache_mem
        if os.path.exists(GEOCODE_CACHE_FILE):
            try:
                with open(GEOCODE_CACHE_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        _geocode_cache_mem = data
                        return _geocode_cache_mem
            except Exception as e:
                print(f"Geocode cache load error: {e}")
        _geocode_cache_mem = {}
        return _geocode_cache_mem


def _save_geocode_cache():
    with _geocode_lock:
        if _geocode_cache_mem is None:
            return
        tmp_path = GEOCODE_CACHE_FILE + '.tmp'
        try:
            with open(tmp_path, 'w', encoding='utf-8') as f:
                json.dump(_geocode_cache_mem, f, ensure_ascii=False, indent=2)
            os.replace(tmp_path, GEOCODE_CACHE_FILE)
        except Exception as e:
            print(f"Geocode cache save error: {e}")


def _clean_street_for_geocode(strasse):
    s = str(strasse or '').strip()
    if not s:
        return ''
    # Remove common extra annotations like "c/o ...", "(...)", "ggü", "u-bhf", "u7"
    s = re.sub(r'\(.*?\)', '', s)
    s = re.sub(r'\bc/o\b.*', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\bggü\.?\b', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\bu-?bhf\.?\b', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\bs-?bhf\.?\b', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\bu\d+\b', '', s, flags=re.IGNORECASE)
    # Insert missing space between letter/dot and house number (e.g. "allee27" -> "allee 27", "str.54" -> "str. 54")
    s = re.sub(r'([A-Za-zÄÖÜäöüß\.])(\d+)', r'\1 \2', s)
    # Expand common German street abbreviations
    s = re.sub(r'str\.(?=\s|$)', 'straße', s, flags=re.IGNORECASE)
    s = re.sub(r'\bstr(?=\s+\d)', 'straße', s, flags=re.IGNORECASE)
    s = re.sub(r'\s+', ' ', s).strip(' ,;-')
    return s


def _clean_city_for_geocode(ort):
    o = str(ort or '').strip()
    if not o:
        return ''
    # Remove Ortsteil suffix like "Groß Kreuz OT Jeserig" -> "Groß Kreuz"
    o = re.sub(r'\bOT\b.*', '', o, flags=re.IGNORECASE)
    o = re.sub(r'\s+', ' ', o).strip(' ,;-')
    return o


def _http_get_json(url, timeout=10):
    req = _urllib_req.Request(
        url,
        headers={
            'User-Agent': 'KassenKeskinDashboard/1.0 (Berlin Customer Map)',
            'Accept': 'application/json',
        }
    )
    with _urllib_req.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode('utf-8', errors='replace')
        return json.loads(raw)


def _geocode_via_photon(query_str):
    q = _urllib_parse.quote(query_str)
    # Bias towards Berlin (52.52, 13.405)
    url = f"https://photon.komoot.io/api/?q={q}&limit=3&lang=de&lat=52.5200&lon=13.4050"
    data = _http_get_json(url, timeout=10)
    features = (data or {}).get('features') or []
    for feat in features:
        props = feat.get('properties') or {}
        coords = (feat.get('geometry') or {}).get('coordinates') or []
        if len(coords) < 2:
            continue
        country = str(props.get('countrycode') or props.get('country') or '').upper()
        if country and country not in ('DE', 'GERMANY', 'DEUTSCHLAND'):
            continue
        lng, lat = float(coords[0]), float(coords[1])
        # Sanity bounds for Germany
        if 47.0 <= lat <= 55.5 and 5.5 <= lng <= 15.5:
            parts = [
                props.get('street') or props.get('name') or '',
                props.get('housenumber') or '',
                props.get('postcode') or '',
                props.get('city') or ''
            ]
            display = ' '.join(p for p in parts if p).strip()
            return {"lat": round(lat, 6), "lng": round(lng, 6), "display_name": display, "source": "photon"}
    return None


def _geocode_via_nominatim(strasse, plz, ort):
    params = {
        'format': 'json',
        'limit': '1',
        'countrycodes': 'de',
    }
    if strasse and (plz or ort):
        params['street'] = strasse
        if plz:
            params['postalcode'] = plz
        if ort:
            params['city'] = ort
    else:
        q_parts = [p for p in [strasse, plz, ort, 'Deutschland'] if p]
        params['q'] = ', '.join(q_parts)

    url = "https://nominatim.openstreetmap.org/search?" + _urllib_parse.urlencode(params)
    data = _http_get_json(url, timeout=10)
    if isinstance(data, list) and len(data) > 0:
        item = data[0]
        lat = float(item['lat'])
        lng = float(item['lon'])
        if 47.0 <= lat <= 55.5 and 5.5 <= lng <= 15.5:
            return {
                "lat": round(lat, 6),
                "lng": round(lng, 6),
                "display_name": item.get('display_name', ''),
                "source": "nominatim"
            }
    return None


def _geocode_via_arcgis(query_str):
    # Free ArcGIS World Geocoder with strong fuzzy typo tolerance for German addresses
    params = {
        'SingleLine': query_str,
        'countryCode': 'DEU',
        'f': 'json',
        'maxLocations': '1',
        'outFields': 'Match_addr,Addr_type,Postal',
    }
    url = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates?" + _urllib_parse.urlencode(params)
    data = _http_get_json(url, timeout=10)
    cands = (data or {}).get('candidates') or []
    if not cands:
        return None
    best = cands[0]
    score = float(best.get('score') or 0)
    attrs = best.get('attributes') or {}
    addr_type = str(attrs.get('Addr_type') or '')
    # Reject very vague city/postal-only fallback matches when score is low
    if score < 72 or addr_type in ('Locality', 'Postal', 'PostalExt', 'Subadmin', 'Admin'):
        return None
    loc = best.get('location') or {}
    lat = float(loc.get('y', 0))
    lng = float(loc.get('x', 0))
    if 47.0 <= lat <= 55.5 and 5.5 <= lng <= 15.5:
        return {
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "display_name": best.get('address', ''),
            "source": f"arcgis({int(score)})"
        }
    return None


def _geocode_single_address(strasse, plz, ort):
    s_raw = str(strasse or '').strip()
    s_clean = _clean_street_for_geocode(s_raw)
    p = str(plz or '').strip()
    o_raw = str(ort or '').strip()
    o = _clean_city_for_geocode(o_raw)

    if not s_clean and not p:
        return None

    # 1) Try Photon with full cleaned address
    query_parts = [x for x in [s_clean, f"{p} {o}".strip(), "Deutschland"] if x]
    try:
        res = _geocode_via_photon(', '.join(query_parts))
        if res:
            return res
    except Exception:
        pass

    # 2) Try Photon with Street + PLZ only (avoids misspelled city names like "Henningsdorf", "Bergfelder")
    if s_clean and p:
        try:
            res = _geocode_via_photon(f"{s_clean}, {p}")
            if res:
                return res
        except Exception:
            pass

    # 3) Try ArcGIS free fuzzy geocoder (handles German typos like "Panierstraße", "Rodower Straße", "Kaiser-Frierich-Str.")
    try:
        arcgis_q = ', '.join([x for x in [s_clean, p, o, 'Deutschland'] if x])
        res = _geocode_via_arcgis(arcgis_q)
        if res:
            return res
    except Exception:
        pass

    # 4) Fallback to Nominatim structured query
    time.sleep(1.05)
    try:
        res = _geocode_via_nominatim(s_clean, p, o)
        if res:
            return res
    except Exception:
        pass

    # 5) Fallback to Nominatim free-text with compound-merged street (e.g. "Nonnendamm Allee" -> "Nonnendammallee")
    s_merged = re.sub(r'\s+(allee|straße|strasse|weg|damm|platz)\b', r'\1', s_clean, flags=re.IGNORECASE)
    if s_merged != s_clean:
        try:
            res = _geocode_via_arcgis(f"{s_merged}, {p} {o}, Deutschland")
            if res:
                return res
        except Exception:
            pass

    if s_clean and (p or o):
        time.sleep(1.05)
        try:
            res = _geocode_via_nominatim('', '', f"{s_clean}, {p} {o}".strip())
            if res:
                return res
        except Exception:
            pass

    return None


def _run_geocode_batch_worker(items):
    cache = _load_geocode_cache()
    try:
        for idx, item in enumerate(items):
            if _geocode_job["stop_requested"]:
                break

            key = item["key"]
            strasse = item.get("strasse", "")
            plz = item.get("plz", "")
            ort = item.get("ort", "")
            label = item.get("label", key)

            _geocode_job["current_label"] = label

            try:
                res = _geocode_single_address(strasse, plz, ort)
                now_iso = datetime.datetime.now().isoformat(timespec='seconds')
                with _geocode_lock:
                    if res:
                        cache[key] = {
                            "lat": res["lat"],
                            "lng": res["lng"],
                            "status": "ok",
                            "display_name": res.get("display_name", ""),
                            "source": res.get("source", ""),
                            "updated_at": now_iso,
                        }
                        _geocode_job["found"] += 1
                    else:
                        cache[key] = {
                            "lat": None,
                            "lng": None,
                            "status": "not_found",
                            "updated_at": now_iso,
                        }
                        _geocode_job["not_found"] += 1
            except Exception as e:
                print(f"Geocode item error ({label}): {e}")
                _geocode_job["errors"] += 1

            _geocode_job["processed"] = idx + 1

            # Persist every 5 items so progress is never lost
            if (idx + 1) % 5 == 0:
                _save_geocode_cache()

            # Polite delay between requests
            time.sleep(0.45)
    finally:
        _save_geocode_cache()
        _geocode_job["running"] = False
        _geocode_job["stop_requested"] = False
        _geocode_job["current_label"] = ""
        _geocode_job["finished_at"] = datetime.datetime.now().isoformat(timespec='seconds')


@app.route('/api/geocode/cache', methods=['GET'])
def api_geocode_cache():
    cache = _load_geocode_cache()
    with _geocode_lock:
        cache_copy = dict(cache)
    return jsonify({
        "cache": cache_copy,
        "count": len(cache_copy),
        "job": dict(_geocode_job),
    })


@app.route('/api/geocode/status', methods=['GET'])
def api_geocode_status():
    cache = _load_geocode_cache()
    return jsonify({
        "job": dict(_geocode_job),
        "cache_count": len(cache),
    })


@app.route('/api/geocode/stop', methods=['POST'])
def api_geocode_stop():
    if _geocode_job["running"]:
        _geocode_job["stop_requested"] = True
    return jsonify({"success": True, "job": dict(_geocode_job)})


@app.route('/api/geocode/batch', methods=['POST'])
def api_geocode_batch():
    if _geocode_job["running"]:
        return jsonify({"error": "Tarama zaten devam ediyor.", "job": dict(_geocode_job)}), 409

    payload = request.get_json(silent=True) or {}
    raw_items = payload.get("items") or []
    limit = int(payload.get("limit") or 50)
    limit = max(1, min(limit, 300))
    retry_not_found = bool(payload.get("retry_not_found", False))

    cache = _load_geocode_cache()
    queue = []
    seen_keys = set()

    for it in raw_items:
        key = str(it.get("key") or "").strip()
        if not key or key in seen_keys:
            continue
        existing = cache.get(key)
        if existing:
            if existing.get("status") == "ok":
                continue
            if existing.get("status") == "not_found" and not retry_not_found:
                continue
        seen_keys.add(key)
        queue.append({
            "key": key,
            "strasse": str(it.get("strasse") or "").strip(),
            "plz": str(it.get("plz") or "").strip(),
            "ort": str(it.get("ort") or "").strip(),
            "label": str(it.get("label") or key).strip(),
        })
        if len(queue) >= limit:
            break

    if not queue:
        return jsonify({
            "started": False,
            "message": "Taranacak yeni adres bulunamadı.",
            "job": dict(_geocode_job),
        })

    _geocode_job.update({
        "running": True,
        "stop_requested": False,
        "total": len(queue),
        "processed": 0,
        "found": 0,
        "not_found": 0,
        "errors": 0,
        "current_label": queue[0]["label"],
        "started_at": datetime.datetime.now().isoformat(timespec='seconds'),
        "finished_at": None,
    })

    t = threading.Thread(target=_run_geocode_batch_worker, args=(queue,), daemon=True)
    t.start()

    return jsonify({
        "started": True,
        "queued": len(queue),
        "job": dict(_geocode_job),
    })


@app.route('/api/geocode/manual', methods=['POST'])
def api_geocode_manual():
    payload = request.get_json(silent=True) or {}
    key = str(payload.get("key") or "").strip()
    if not key:
        return jsonify({"error": "Adres anahtarı (key) gerekli."}), 400

    lat = payload.get("lat")
    lng = payload.get("lng")
    raw_input = str(payload.get("input") or "").strip()
    source = "manual"
    display_name = ""

    # Parse Google Maps URL or "lat, lng" string if provided
    if (lat is None or lng is None) and raw_input:
        # 1) Direct coordinates "52.5105, 13.2834"
        m_coord = re.search(r'(-?\d{1,2}\.\d+)\s*[,;\s]\s*(-?\d{1,3}\.\d+)', raw_input)
        # 2) Google Maps @lat,lng pattern
        m_at = re.search(r'@(-?\d{1,2}\.\d+),(-?\d{1,3}\.\d+)', raw_input)
        # 3) Google Maps !3dLAT!4dLNG exact pin pattern (prefer over @ viewport center!)
        m_pin = re.search(r'!3d(-?\d{1,2}\.\d+)!4d(-?\d{1,3}\.\d+)', raw_input)

        if m_pin:
            lat, lng = float(m_pin.group(1)), float(m_pin.group(2))
            source = "manual_gmaps_url"
        elif m_at:
            lat, lng = float(m_at.group(1)), float(m_at.group(2))
            source = "manual_gmaps_url"
        elif m_coord and not raw_input.lower().startswith('http'):
            lat, lng = float(m_coord.group(1)), float(m_coord.group(2))
            source = "manual_coords"
        else:
            # Treat as a corrected free-text address and geocode it
            res = _geocode_single_address(raw_input, '', '')
            if res:
                lat, lng = res["lat"], res["lng"]
                display_name = res.get("display_name", raw_input)
                source = f"manual_{res.get('source', 'search')}"
            else:
                return jsonify({"error": "Girilen adres veya linkten koordinat bulunamadı. Google Maps'ten doğrudan koordinat (örn: 52.5105, 13.2834) veya harita linkini yapıştırabilirsiniz."}), 404

    if lat is None or lng is None:
        return jsonify({"error": "Geçerli koordinat gerekli."}), 400

    lat = round(float(lat), 6)
    lng = round(float(lng), 6)
    now_iso = datetime.datetime.now().isoformat(timespec='seconds')

    cache = _load_geocode_cache()
    with _geocode_lock:
        cache[key] = {
            "lat": lat,
            "lng": lng,
            "status": "ok",
            "display_name": display_name or raw_input,
            "source": source,
            "updated_at": now_iso,
        }
    _save_geocode_cache()

    return jsonify({
        "success": True,
        "key": key,
        "entry": cache[key],
    })


if __name__ == '__main__':
    app.run(host='0.0.0.0', debug=False, port=3000)
