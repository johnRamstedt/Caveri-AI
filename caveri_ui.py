"""Käynnistä Caverin selainkäyttöliittymä omalla koneella."""

import argparse
import base64
import binascii
import json
import re
import tempfile
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from caveri import DEMO_OHJE, DEMO_VARASTO, TES_OLETUS, aja_demo
from malli import kysy_mallilta
from ollama_caveri import CaverinOllama
from tyokalut import CaverinTyokalut, CaveriVirhe


WEB = Path(__file__).with_name("web")
TIEDOSTORAJA = 8 * 1024 * 1024
YHTEISRAJA = 24 * 1024 * 1024
AINEISTOTYYPIT = {"ohje": ".pdf", "varasto": ".xlsx", "tes": ".pdf"}
OLLAMA = CaverinOllama()
KILOMETRIKORVAUS = "kilometrikorvausten"
TES_HAKUSANAT = (
    (re.compile(r"\b(?:kilometri[ -]?korvau\w*|km[ -]?korvau\w*)\b", re.I), KILOMETRIKORVAUS),
    (re.compile(r"\b(?:ylityö\w*|viikkoylityö\w*)\b", re.I), "ylityö"),
)
SIVUT = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/styles.css": ("styles.css", "text/css"),
}


def pura_tiedostot(liitteet: list, kansio: Path) -> dict[str, list[Path]]:
    if not isinstance(liitteet, list) or len(liitteet) > 5:
        raise CaveriVirhe("Valitse enintään yksi ohje, yksi varasto ja kolme TES-PDF:ää.")
    tiedostot = {laji: [] for laji in AINEISTOTYYPIT}
    yhteensa = 0

    for indeksi, liite in enumerate(liitteet):
        if not isinstance(liite, dict):
            raise CaveriVirhe("Liitteen tiedot ovat virheelliset.")
        laji = liite.get("laji")
        nimi = liite.get("nimi")
        data = liite.get("data")
        if not isinstance(laji, str) or laji not in AINEISTOTYYPIT or not isinstance(nimi, str):
            raise CaveriVirhe("Liitteen tyyppi tai tiedostonimi puuttuu.")
        if len(tiedostot[laji]) >= (3 if laji == "tes" else 1):
            raise CaveriVirhe("Valitse enintään yksi ohje, yksi varasto ja kolme TES-PDF:ää.")
        nimi = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nimi[-160:]).strip(" .")
        paate = AINEISTOTYYPIT[laji]
        if not nimi.casefold().endswith(paate):
            raise CaveriVirhe(f"Valitse tähän {paate}-tiedosto.")
        if re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])\.", nimi):
            nimi = "_" + nimi
        if not isinstance(data, str) or len(data) > (TIEDOSTORAJA + 2) // 3 * 4:
            raise CaveriVirhe("Liitetiedosto voi olla enintään 8 Mt.")

        try:
            sisalto = base64.b64decode(data, validate=True)
        except (ValueError, binascii.Error):
            raise CaveriVirhe("Tiedostoa ei saatu luettua. Valitse se uudelleen.") from None
        yhteensa += len(sisalto)
        if len(sisalto) > TIEDOSTORAJA or yhteensa > YHTEISRAJA:
            raise CaveriVirhe("Liitteet voivat olla yhteensä enintään 24 Mt ja kukin enintään 8 Mt.")
        if not sisalto.startswith(b"%PDF-" if paate == ".pdf" else b"PK\x03\x04"):
            raise CaveriVirhe(f"Tiedoston {nimi} muoto vaikuttaa virheelliseltä.")

        polku = kansio / str(indeksi) / nimi
        polku.parent.mkdir()
        polku.write_bytes(sisalto)
        tiedostot[laji].append(polku)

    return tiedostot


def tarkista_historia(historia: list) -> list:
    if not isinstance(historia, list) or len(historia) > 8:
        raise CaveriVirhe("Keskusteluhistoria on liian pitkä.")
    for indeksi, viesti in enumerate(historia):
        rooli = "assistant" if indeksi % 2 else "user"
        if not isinstance(viesti, dict) or viesti.get("role") != rooli:
            raise CaveriVirhe("Keskusteluhistorian muoto on virheellinen.")
        sisalto = viesti.get("content")
        if not isinstance(sisalto, str) or len(sisalto) > 8000:
            raise CaveriVirhe("Keskusteluhistorian viesti on liian pitkä.")
    if len(historia) % 2:
        raise CaveriVirhe("Keskusteluhistoriasta puuttuu vastaus.")
    return [{"role": v["role"], "content": v["content"]} for v in historia]


def tunnista_tes_hakusana(kysymys: str) -> str | None:
    return next((hakusana for tunniste, hakusana in TES_HAKUSANAT if tunniste.search(kysymys)), None)


def paikallinen_haku(kysymys: str, aineistot: CaverinTyokalut) -> tuple[str, list]:
    kohde, erotin, hakusana = kysymys.partition(":")
    toiminnot = {"tes": aineistot.hae_tes, "ohje": aineistot.hae_ohje, "tuote": aineistot.hae_tuote}
    laji = kohde.strip().casefold()

    if not erotin or laji not in toiminnot or not hakusana.strip():
        hakusana = tunnista_tes_hakusana(kysymys)
        if hakusana is None:
            return (
                "Kokeile hakua muodossa TES: ylityö, Ohje: A-104 tai Tuote: KII-080. "
                "Vapaamuotoinen keskustelu toimii, kun Ollama on valmis.",
                [],
            )
        laji = "tes"

    nimi = {"tes": "hae_tes", "ohje": "hae_ohje", "tuote": "hae_tuote"}[laji]
    tulos = toiminnot[laji](hakusana.strip())
    teksti = {
        "loytyi": "Löysin aineistosta osumia. Voit avata lähteet alta.",
        "tes_puuttuu": "Lisää TES-PDF Aineistot-kohdasta ja tee haku uudelleen.",
        "nimike_puuttuu": "Tällä mallikoodilla ei löytynyt nimikettä valitusta varastosta.",
        "ei_osumia": "Hakusanalla ei löytynyt osumia. Kokeile lyhyempää hakusanaa.",
    }[tulos["tila"]]
    if laji == "tes" and tulos["tila"] == "loytyi" and tunnista_tes_hakusana(kysymys) == KILOMETRIKORVAUS:
        teksti = "TES-aineistosta löytyi kilometrikorvausta koskevia kohtia. Tarkista euromäärä matkan vuoden mukaisesta lähteestä."
    return teksti, [(nimi, tulos)]


def vastaa(data: dict) -> dict:
    if not isinstance(data, dict):
        raise CaveriVirhe("Pyynnön muoto on virheellinen.")
    kysymys = data.get("kysymys", "")
    if not isinstance(kysymys, str) or not kysymys.strip() or len(kysymys) > 4000:
        raise CaveriVirhe("Kirjoita kysymys, jossa on enintään 4 000 merkkiä.")
    if data.get("demo") is True:
        demo = CaverinTyokalut(DEMO_OHJE, DEMO_VARASTO, [])
        teksti, tulokset = aja_demo(demo.rekisteri())
        return {"teksti": teksti, "tulokset": tulokset, "tapa": "demo"}

    with tempfile.TemporaryDirectory(prefix="caveri-") as kansio:
        tiedostot = pura_tiedostot(data.get("liitteet", []), Path(kansio))
        ohje = tiedostot["ohje"][0] if tiedostot["ohje"] else DEMO_OHJE
        varasto = tiedostot["varasto"][0] if tiedostot["varasto"] else DEMO_VARASTO
        tes = tiedostot["tes"] or ([TES_OLETUS] if TES_OLETUS.is_file() else [])
        aineistot = CaverinTyokalut(ohje, varasto, tes)

        malli = OLLAMA.kielimalli()
        if malli is None:
            teksti, tulokset = paikallinen_haku(kysymys, aineistot)
            return {"teksti": teksti, "tulokset": tulokset, "tapa": "haku"}

        historia = tarkista_historia(data.get("historia", []))
        tes_kysymys = bool(tunnista_tes_hakusana(kysymys) or re.search(r"\b(tes|työehtosopim\w*)\b", kysymys, re.I))
        if tes_kysymys and not tes:
            return {
                "teksti": "Lisää sovellettava TES-PDF Aineistot-kohdasta. Sen jälkeen voin hakea kohdat.",
                "tulokset": [], "tapa": "haku",
            }
        try:
            teksti, tulokset = kysy_mallilta(
                malli, kysymys.strip(), aineistot.rekisteri(),
                historia=historia, tes_lahde_vaaditaan=tes_kysymys,
            )
        except CaveriVirhe:
            OLLAMA.alusta()
            raise

    return {"teksti": teksti, "tulokset": tulokset, "tapa": "malli"}


class Kayttoliittyma(BaseHTTPRequestHandler):
    def log_message(self, *_):
        # Konsoliin riittää käynnistysosoite. Kysymykset ja tiedostonimet eivät päädy lokiin.
        pass

    def laheta(self, tila: int, data: bytes, tyyppi: str) -> None:
        self.send_response(tila)
        self.send_header("Content-Type", tyyppi + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def json(self, tila: int, data: dict) -> None:
        self.laheta(tila, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def sallittu_isanta(self) -> bool:
        portti = self.server.server_port
        return self.headers.get("Host") in (f"127.0.0.1:{portti}", f"localhost:{portti}")

    def do_GET(self):
        if not self.sallittu_isanta():
            self.json(403, {"virhe": "Avaa Caveri sen käynnistysosoitteessa."})
            return
        if self.path == "/api/status":
            self.json(200, {"tes_oletus": TES_OLETUS.is_file(), "ollama": OLLAMA.tila()})
            return
        if self.path not in SIVUT:
            self.json(404, {"virhe": "Sivua ei löydy."})
            return
        nimi, tyyppi = SIVUT[self.path]
        self.laheta(200, (WEB / nimi).read_bytes(), tyyppi)

    def do_POST(self):
        alkupera = self.headers.get("Origin")
        if (
            not self.sallittu_isanta()
            or (alkupera and alkupera != f"http://{self.headers.get('Host')}")
            or self.headers.get("X-Caveri-Client") != "ui"
        ):
            self.json(403, {"virhe": "Avaa chat Caverin omalla paikallisella sivulla."})
            return
        if self.path == "/api/ollama/uudelleen":
            OLLAMA.alusta()
            self.json(202, {"ollama": OLLAMA.tila()})
            return
        if self.path != "/api/chat":
            self.json(404, {"virhe": "Toimintoa ei löydy."})
            return
        try:
            pituus = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            pituus = 0
        if not 0 < pituus <= YHTEISRAJA * 4 // 3 + 1024 * 1024:
            self.json(413, {"virhe": "Pyyntö puuttuu tai liitteet ovat liian suuria."})
            return
        if self.headers.get_content_type() != "application/json":
            self.json(415, {"virhe": "Pyyntö pitää lähettää JSON-muodossa."})
            return
        try:
            data = json.loads(self.rfile.read(pituus))
            tulos = vastaa(data)
        except CaveriVirhe as virhe:
            self.json(400, {"virhe": str(virhe)})
            return
        except ValueError:
            self.json(400, {"virhe": "Pyyntö tai tiedoston sisältö on virheellinen."})
            return
        except (OSError, RuntimeError):
            self.json(500, {"virhe": "Caveri ei saanut aineistoa käsiteltyä."})
            return
        self.json(200, tulos)


def main():
    parser = argparse.ArgumentParser(description="Caverin paikallinen selainkäyttöliittymä.")
    parser.add_argument("--port", type=int, default=8765, help="Paikallinen portti (oletus 8765).")
    parser.add_argument("--no-browser", action="store_true", help="Tulosta osoite avaamatta selainta.")
    args = parser.parse_args()
    try:
        try:
            palvelin = ThreadingHTTPServer(("127.0.0.1", args.port), Kayttoliittyma)
        except OSError:
            if args.port != 8765:
                raise
            palvelin = ThreadingHTTPServer(("127.0.0.1", 0), Kayttoliittyma)
    except (OSError, OverflowError) as virhe:
        parser.exit(1, f"Caverin käynnistys epäonnistui: {virhe}\n")

    with palvelin:
        OLLAMA.alusta()
        osoite = f"http://127.0.0.1:{palvelin.server_port}/"
        print(f"Caveri on valmis: {osoite}\nSulje tämä ikkuna, kun lopetat.", flush=True)
        if not args.no_browser:
            threading.Thread(target=webbrowser.open, args=(osoite,), daemon=True).start()
        try:
            palvelin.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            OLLAMA.sulje()


if __name__ == "__main__":
    main()
