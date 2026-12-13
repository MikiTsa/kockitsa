"""Skupne nastavitve za teste E2E: backend na testni bazi in začetni podatki pred vsakim testom."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import bcrypt
import httpx
import psycopg
import pytest
from dotenv import load_dotenv
from playwright.sync_api import expect

KOREN = Path(__file__).parent.parent
SHEMA = (KOREN / "db" / "schema.sql").read_text()
GESLO = "geslo-e2e"

load_dotenv(KOREN / ".env")
BAZA = os.environ["TEST_DATABASE_URL"]


def prosta_vrata():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def base_url():
    """Backend z vgrajenim frontendom, ki teče na testni bazi v ločenem procesu."""
    vrata = prosta_vrata()
    okolje = {**os.environ, "DATABASE_URL": BAZA, "SECRET_KEY": "e2e-kljuc"}
    proces = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--port", str(vrata)],
        cwd=KOREN, env=okolje, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    naslov = f"http://127.0.0.1:{vrata}"
    for _ in range(50):
        try:
            httpx.get(f"{naslov}/listings", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        proces.kill()
        raise RuntimeError("Backend za teste E2E se ni zagnal.")
    yield naslov
    proces.terminate()
    proces.wait()


@pytest.fixture(autouse=True)
def baza():
    """Pred vsakim testom ustvari prazno bazo s katalogom treh kompletov in administratorjem."""
    geslo = bcrypt.hashpw(GESLO.encode(), bcrypt.gensalt()).decode()
    with psycopg.connect(BAZA, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS searches, listings, sets, users CASCADE")
        conn.execute(SHEMA)
        conn.execute(
            "INSERT INTO sets (set_number, name, theme, piece_count, release_year) "
            "VALUES ('10497-1', 'Galaxy Explorer', 'Icons', 1254, 2022), "
            "('31120-1', 'Medieval Castle', 'Creator', 1426, 2021), "
            "('10321-1', 'Corvette', 'Icons', 1210, 2023)"
        )
        conn.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES ('Admin', 'admin@e2e.si', %s, 'admin')",
            (geslo,),
        )


@pytest.fixture
def api(base_url):
    """Pomočnik za pripravo podatkov prek REST API (brez brskalnika)."""

    def uporabnik(ime, vloga):
        odjemalec = httpx.Client(base_url=base_url)
        email = f"{ime.lower()}@e2e.si"
        odjemalec.post("/register", json={"name": ime, "email": email, "password": GESLO, "role": vloga})
        odjemalec.post("/login", json={"email": email, "password": GESLO})
        return odjemalec

    return uporabnik


def prijava(page, email, geslo=GESLO):
    """Prijavi uporabnika prek obrazca in počaka na začetno stran."""
    page.goto("/login.html")
    page.get_by_label("E-pošta").fill(email)
    page.get_by_label("Geslo").fill(geslo)
    page.get_by_role("button", name="Prijavi se").click()
    expect(page.get_by_role("button", name="Odjava")).to_be_visible()


def odjava(page):
    """Odjavi uporabnika in počaka, da se v glavi znova prikaže povezava za prijavo."""
    page.get_by_role("button", name="Odjava").click()
    expect(page.get_by_role("link", name="Prijava")).to_be_visible()