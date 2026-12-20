#!/usr/bin/env python3
"""Check PostgreSQL connectivity before running migrations."""
from __future__ import annotations

import os
import sys
import time

import psycopg2
from psycopg2 import OperationalError
from dotenv import load_dotenv

load_dotenv()


def get_db_params():
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_PORT", "5432")),
        "database": os.getenv("DB_NAME", "pwd"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "root@123"),
    }


def check_connection(max_retries: int = 10, delay: float = 2.0) -> bool:
    """Attempt to connect to PostgreSQL with retries."""
    params = get_db_params()

    print(f"Checking PostgreSQL connection to {params['host']}:{params['port']}/{params['database']}...")

    for attempt in range(1, max_retries + 1):
        try:
            conn = psycopg2.connect(**params, connect_timeout=5)
            conn.close()
            print(f"[OK] Connection successful (attempt {attempt}/{max_retries})")
            return True
        except OperationalError as e:
            print(f"[FAIL] Attempt {attempt}/{max_retries} failed: {e}")
            if attempt < max_retries:
                print(f"  Retrying in {delay}s...")
                time.sleep(delay)
            else:
                print("  Max retries reached.")
                return False

    return False


def check_mailpit() -> bool:
    """Check if Mailpit is accessible."""
    import urllib.request
    import urllib.error

    url = "http://127.0.0.1:8025"
    try:
        req = urllib.request.Request(url, method="HEAD")
        urllib.request.urlopen(req, timeout=3)
        print("[OK] Mailpit UI accessible at http://127.0.0.1:8025")
        return True
    except urllib.error.URLError as e:
        print(f"[WARN] Mailpit UI not accessible: {e}")
        print("  Make sure Mailpit is running: mailpit")
        return False


if __name__ == "__main__":
    db_ok = check_connection()
    mailpit_ok = check_mailpit()

    if not db_ok:
        print("\n[ERROR] PostgreSQL connection failed. Please ensure:")
        print("  1. PostgreSQL is running")
        print("  2. Database 'pwd' exists")
        print("  3. User 'postgres' has access")
        print("  4. .env file has correct credentials")
        sys.exit(1)

    if not mailpit_ok:
        print("\n[WARN] Mailpit not running. Email features will not work in local development.")
        print("  Start it with: mailpit")
        print("  Or via Docker: docker run -p 1025:1025 -p 8025:8025 axllent/mailpit")

    print("\n[OK] All checks passed. Ready to run migrations.")
    sys.exit(0)