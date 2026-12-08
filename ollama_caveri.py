"""Valmistele Caverin oma paikallinen kielimalli käyttöön."""

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from malli import ChatMalli
from tyokalut import CaveriVirhe


MALLI = "qwen3.5:9b"
OSOITE = "http://127.0.0.1:11434"


def etsi_ollama() -> str | None:
    komento = shutil.which("ollama")
    paikalliset = os.environ.get("LOCALAPPDATA")
    if komento is None and paikalliset:
        tiedosto = Path(paikalliset) / "Programs" / "Ollama" / "ollama.exe"
        if tiedosto.is_file():
            komento = str(tiedosto)
    return komento


class CaverinOllama:
    def __init__(self, osoite: str = OSOITE):
        self.osoite = osoite
        self._opener = build_opener(ProxyHandler({}))
        self._lukko = threading.Lock()
        self._loppu = threading.Event()
        self._tyo: threading.Thread | None = None
        self._palvelin: subprocess.Popen | None = None
        self._tila = {"vaihe": "kaynnistyy", "viesti": "Tarkistetaan Ollamaa."}

    def tila(self) -> dict:
        with self._lukko:
            return dict(self._tila)

    def alusta(self) -> None:
        with self._lukko:
            if self._loppu.is_set() or (self._tyo and self._tyo.is_alive()):
                return
            self._tila = {"vaihe": "kaynnistyy", "viesti": "Tarkistetaan Ollamaa."}
            self._tyo = threading.Thread(target=self._valmistele, daemon=True)
            self._tyo.start()

    def sulje(self) -> None:
        self._loppu.set()
        with self._lukko:
            prosessi = self._palvelin
        if prosessi and prosessi.poll() is None:
            try:
                prosessi.terminate()
                prosessi.wait(timeout=3)
            except subprocess.TimeoutExpired:
                prosessi.kill()
                prosessi.wait()
            except ProcessLookupError:
                pass

    def kielimalli(self) -> ChatMalli | None:
        if self.tila()["vaihe"] == "valmis":
            return ChatMalli(MALLI, self.osoite + "/v1")
        return None

    def _aseta_tila(self, vaihe: str, viesti: str, tiedoston_prosentti: int | None = None) -> None:
        with self._lukko:
            self._tila = {"vaihe": vaihe, "viesti": viesti}
            if tiedoston_prosentti is not None:
                self._tila["tiedoston_prosentti"] = tiedoston_prosentti

    def _mallit(self) -> set[str] | None:
        try:
            with self._opener.open(self.osoite + "/api/tags", timeout=2) as vastaus:
                tulos = json.load(vastaus)
        except (OSError, ValueError):
            return None
        if not isinstance(tulos, dict) or not isinstance(tulos.get("models"), list):
            return None
        nimet = set()
        for tiedot in tulos["models"]:
            if isinstance(tiedot, dict):
                nimi = tiedot.get("name") or tiedot.get("model")
                if isinstance(nimi, str):
                    nimet.add(nimi)
        return nimet

    def _asenna(self) -> None:
        winget = shutil.which("winget") if os.name == "nt" else None
        if winget is None:
            raise CaveriVirhe("Asenna Ollama lataussivulta ja tarkista yhteys uudelleen.")
        self._aseta_tila("asentaa", "Asennetaan Ollamaa. Seuraa tarvittaessa käynnistysikkunan ohjeita.")
        tulos = subprocess.run(
            [winget, "install", "--id", "Ollama.Ollama", "--exact", "--source", "winget"],
            timeout=900,
        )
        if tulos.returncode != 0 and not etsi_ollama() and self._mallit() is None:
            raise CaveriVirhe("Ollaman asennus ei valmistunut. Avaa lataussivu tai yritä uudelleen.")

    def _odota_palvelinta(self, sekuntia: float) -> set[str] | None:
        loppuaika = time.monotonic() + sekuntia
        while not self._loppu.is_set():
            mallit = self._mallit()
            if mallit is not None or time.monotonic() >= loppuaika:
                return mallit
            self._loppu.wait(0.5)
        return None

    def _kaynnista(self) -> set[str] | None:
        komento = etsi_ollama()
        if komento is None:
            self._asenna()
            if self._loppu.is_set():
                return None
            # Windowsin asennus käynnistää yleensä myös Ollaman.
            mallit = self._odota_palvelinta(5)
            if mallit is not None:
                return mallit
            komento = etsi_ollama()
            if komento is None and not self._loppu.is_set():
                raise CaveriVirhe("Ollaman asennusta ei löytynyt. Avaa Ollama ja tarkista yhteys uudelleen.")
        if self._loppu.is_set():
            return None

        self._aseta_tila("kaynnistyy", "Käynnistetään Ollamaa.")
        ymp = dict(os.environ, OLLAMA_HOST="127.0.0.1:11434")
        liput = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with self._lukko:
            if self._loppu.is_set():
                return None
            self._palvelin = subprocess.Popen(
                [komento, "serve"], env=ymp, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=liput,
            )
        return self._odota_palvelinta(30)

    def _lataa(self) -> None:
        viesti = "Ladataan Qwen3.5 9B -mallia ensimmäistä käyttöä varten."
        self._aseta_tila("lataa", viesti)
        pyynto = Request(
            self.osoite + "/api/pull",
            data=json.dumps({"model": MALLI, "stream": True}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener.open(pyynto, timeout=180) as vastaus:
                for rivi in vastaus:
                    if self._loppu.is_set():
                        return
                    if not rivi.strip():
                        continue
                    tieto = json.loads(rivi)
                    if tieto.get("error"):
                        raise CaveriVirhe("Mallin lataus epäonnistui. Tarkista yhteys ja levytila tai päivitä Ollama.")
                    koko = tieto.get("total")
                    maara = tieto.get("completed")
                    if isinstance(koko, int) and koko >= 64 * 1024 * 1024 and isinstance(maara, int):
                        prosentti = max(0, min(100, maara * 100 // koko))
                        self._aseta_tila("lataa", viesti, prosentti)
        except (OSError, ValueError, AttributeError) as virhe:
            raise CaveriVirhe("Mallin lataus keskeytyi. Tarkista yhteys ja yritä uudelleen.") from virhe

    def _valmistele(self) -> None:
        try:
            mallit = self._mallit()
            if mallit is None:
                mallit = self._kaynnista()
            if self._loppu.is_set():
                return
            if mallit is None:
                raise CaveriVirhe("Ollama ei vastaa paikallisessa portissa 11434. Tarkista yhteys uudelleen.")
            if MALLI not in mallit:
                self._lataa()
                if self._loppu.is_set():
                    return
                if MALLI not in (self._mallit() or set()):
                    raise CaveriVirhe("Mallin lataus jäi kesken. Yritä uudelleen.")
            self._aseta_tila("valmis", "Qwen3.5 9B · valmis")
        except subprocess.TimeoutExpired:
            self._aseta_tila("virhe", "Ollaman asennus kesti liian kauan. Tarkista asennus ja yritä uudelleen.")
        except OSError:
            self._aseta_tila("virhe", "Ollamaa ei saatu käynnistettyä. Avaa Ollama ja tarkista yhteys uudelleen.")
        except CaveriVirhe as virhe:
            self._aseta_tila("virhe", str(virhe))
