from airflow import DAG
from airflow.operators.python import PythonOperator
from datetime import datetime, timedelta
import requests
import psycopg2
import json
import os

default_args = {
    'owner': 'rasyid',
    'retries': 2,
    'retry_delay': timedelta(minutes=2),
}

API_URL = "http://host.docker.internal:8000/articles"
# Lokasi penyimpanan file cadangan di dalam kontainer
STORAGE_PATH = "/tmp/scraped_articles_{}.json"

# ── TASK 1: Fetch API ─────────────────────────────────────────────
def fetch_api(**context):
    try:
        response = requests.get(API_URL, timeout=60)
        
        if response.status_code != 200:
            raise Exception(f"Gagal ambil API. Status Code: {response.status_code}")

        data = response.json()

        if data is None:
            raise ValueError("API mengembalikan data kosong (None)")

        # Normalisasi data menjadi list
        if isinstance(data, list):
            articles = data
        elif isinstance(data, dict):
            articles = data.get("articles", [])
        else:
            raise ValueError(f"Format data tidak dikenali: {type(data)}")

        if not isinstance(articles, list):
            raise ValueError(f"Hasil ekstraksi bukan list, tapi: {type(articles)}")

        # Push ke XCom untuk diteruskan ke Task 2
        context['ti'].xcom_push(key='articles_data', value=articles)
        print(f"Berhasil mengambil {len(articles)} artikel")
        
    except requests.exceptions.RequestException as e:
        print(f"Error koneksi ke API: {e}")
        raise

# ── TASK 2: Simpan Hasil Scraping (File JSON) ─────────────────────
def save_scraping_results(**context):
    # Ambil data dari Task 1 via XCom
    articles = context['ti'].xcom_pull(task_ids='fetch_api', key='articles_data')
    
    if not articles:
        print("Tidak ada data untuk disimpan.")
        return

    # Buat nama file berdasarkan tanggal eksekusi DAG
    file_name = STORAGE_PATH.format(context['ds'])
    
    try:
        with open(file_name, 'w', encoding='utf-8') as f:
            json.dump(articles, f, ensure_ascii=False, indent=4)
        
        print(f"Berhasil menyimpan {len(articles)} data ke {file_name}")
        # Kirim path file ke Task 3
        context['ti'].xcom_push(key='backup_file_path', value=file_name)
    except Exception as e:
        print(f"Gagal menyimpan file: {e}")
        raise

# ── TASK 3: Insert ke DB ──────────────────────────────────────────
def insert_to_db(**context):
    # Ambil data dari XCom (Bisa dari Task 1 atau Task 2)
    articles = context['ti'].xcom_pull(task_ids='fetch_api', key='articles_data')
    file_path = context['ti'].xcom_pull(task_ids='save_results', key='backup_file_path')

    if not articles:
        print("Data kosong, membatalkan proses insert.")
        return

    # Koneksi ke Postgres
    conn = psycopg2.connect(
        host="postgres",
        database="airflow",
        user="airflow",
        password="airflow"
    )
    cur = conn.cursor()

    # Pastikan tabel tersedia
    cur.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id SERIAL PRIMARY KEY,
            title TEXT,
            url TEXT UNIQUE,
            description TEXT,
            author TEXT,
            category TEXT,
            scraped_at TIMESTAMP,
            source TEXT
        );
    """)

    inserted = 0
    for art in articles:
        try:
            cur.execute("""
                INSERT INTO articles
                (title, url, description, author, category, scraped_at, source)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (url) DO NOTHING;
            """, (
                art.get("title"),
                art.get("url"),
                art.get("description"),
                art.get("author"),
                art.get("category"),
                art.get("scraped_at"),
                art.get("source"),
            ))
            inserted += cur.rowcount # Menghitung baris yang benar-benar masuk
        except Exception as e:
            print(f"Error insert pada URL {art.get('url')}: {e}")

    conn.commit()
    cur.close()
    conn.close()

    print(f"Berhasil memasukkan {inserted} data baru ke database.")
    print(f"Backup file tersedia di: {file_path}")

# ── DAG DEFINITION ────────────────────────────────────────────────
with DAG(
    dag_id="api_to_postgres_pipeline_v3",
    start_date=datetime(2024, 1, 1),
    schedule_interval="@daily",
    catchup=False,
    default_args=default_args,
    tags=["api", "etl", "backup"],
) as dag:

    t1 = PythonOperator(
        task_id="fetch_api",
        python_callable=fetch_api
    )

    t2 = PythonOperator(
        task_id="save_results",
        python_callable=save_scraping_results
    )

    t3 = PythonOperator(
        task_id="insert_db",
        python_callable=insert_to_db
    )

    # Alur kerja: Ambil -> Simpan File -> Masukkan ke DB
    t1 >> t2 >> t3