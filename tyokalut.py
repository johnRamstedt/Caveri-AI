"""Caverin työkalut: PDF-haku, tuotehaku ja puutelaskenta."""

import re
from collections import Counter
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Callable
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pypdf import PdfReader
from pypdf.errors import PdfReadError


class CaveriVirhe(Exception):
    """Virhe, jonka voimme näyttää käyttäjälle tai palauttaa mallille."""


@dataclass(frozen=True)
class Tyokalu:
    kuvaus: str
    syotteet: dict
    toiminto: Callable[..., dict]

    def maarittely(self, nimi: str) -> dict:
        return {
            "type": "function",
            "function": {
                "name": nimi,
                "description": self.kuvaus,
                "parameters": objektin_rakenne(self.syotteet),
            },
        }


def objektin_rakenne(kentat: dict) -> dict:
    return {
        "type": "object",
        "properties": kentat,
        "required": list(kentat),
        "additionalProperties": False,
    }


def tekstisyote(arvo: str, nimi: str) -> str:
    if not isinstance(arvo, str) or not arvo.strip() or len(arvo) > 250:
        raise CaveriVirhe(f"{nimi} pitää antaa tekstinä, 1–250 merkkiä.")
    return arvo.strip()


def hakusanat(teksti: str) -> set[str]:
    return set(re.findall(r"[^\W_]+(?:[-–][^\W_]+)*", teksti.casefold()))


def lue_pdf(polku: Path) -> list[tuple[int, list[str]]]:
    try:
        # Tiedosto suljetaan myös, jos tekstiä ei saada irti.
        with polku.open("rb") as tiedosto:
            pdf = PdfReader(tiedosto)
            sivut = []
            for numero, sivu in enumerate(pdf.pages, start=1):
                rivit = [rivi.strip() for rivi in sivu.extract_text().splitlines() if rivi.strip()]
                if rivit:
                    sivut.append((numero, rivit))
    except (OSError, PdfReadError) as virhe:
        raise CaveriVirhe(f"PDF:n {polku.name} lukeminen epäonnistui.") from virhe

    if not sivut:
        raise CaveriVirhe(f"PDF:stä {polku.name} ei saatu tekstiä. Käytä tekstillistä PDF:ää.")
    return sivut


def hae_sivuilta(hakusana: str, aineistot: dict[Path, list[tuple[int, list[str]]]]) -> dict:
    haku = tekstisyote(hakusana, "Hakusana").casefold()
    sanat = hakusanat(haku)
    if not sanat:
        raise CaveriVirhe("Kirjoita hakusana tai pykälän tunnus.")

    ehdokkaat = []
    for polku, sivut in aineistot.items():
        for numero, rivit in sivut:
            pisteet = []
            for rivi in rivit:
                rivisanat = hakusanat(rivi)
                piste = sum(
                    2 if sana in rivisanat else
                    int(len(sana) >= 6 and any(termi.startswith(sana[:6]) for termi in rivisanat))
                    for sana in sanat
                )
                if haku in rivi.casefold():
                    piste += 3
                if piste and re.search(r"\.{5,}\s*\d", rivi):
                    piste = 1  # Varsinainen teksti menee sisällysluettelon edelle.
                pisteet.append(piste)
            paras = max(pisteet)
            if paras == 0:
                continue
            # Poimi lähiympäristö siitä kohdasta, jossa hakusanat osuvat parhaiten.
            rivi = pisteet.index(paras)
            katkelma = "\n".join(rivit[max(0, rivi - 3):rivi + 9])[:1800]
            osuma = {"tiedosto": polku.name, "pdf_sivu": numero, "katkelma": katkelma}
            ehdokkaat.append(((paras, sum(pisteet)), osuma))

    parhaat = sorted(ehdokkaat, key=lambda tulos: tulos[0], reverse=True)[:3]
    osumat = [osuma for _, osuma in parhaat]
    if not osumat:
        return {"tila": "ei_osumia", "osumat": [], "lahteet": []}
    return {
        "tila": "loytyi",
        "osumat": osumat,
        "lahteet": [f"{osuma['tiedosto']}, PDF-sivu {osuma['pdf_sivu']}" for osuma in osumat],
    }


def excel_teksti(arvo: object) -> str:
    return "" if arvo is None else str(arvo).strip()


def lue_varasto(polku: Path) -> tuple[str, dict[str, dict]]:
    try:
        kirja = load_workbook(polku, read_only=True, data_only=True)
    except (OSError, ValueError, BadZipFile, InvalidFileException) as virhe:
        raise CaveriVirhe(f"Excel-tiedoston {polku.name} lukeminen epäonnistui.") from virhe

    try:
        lehti = kirja["Varasto"] if "Varasto" in kirja.sheetnames else kirja.active
        if lehti is None:
            raise CaveriVirhe("Excelissä pitää olla yksi varastotaulukko.")
        rivit = lehti.values
        otsikot = {excel_teksti(nimi).casefold(): i for i, nimi in enumerate(next(rivit, ()))}
        pakolliset = {"mallikoodi", "tuote", "saldo"}
        puuttuvat = pakolliset - otsikot.keys()
        if puuttuvat:
            raise CaveriVirhe(f"Excelin otsikkoriviltä puuttuu: {', '.join(sorted(puuttuvat))}.")

        sahkonumero_avain = next((nimi for nimi in ("sähkönumero", "sahkonumero") if nimi in otsikot), None)
        tuotteet = {}
        for numero, rivi in enumerate(rivit, start=2):
            if all(arvo in (None, "") for arvo in rivi):
                continue
            koodi = excel_teksti(rivi[otsikot["mallikoodi"]])
            if not koodi:
                raise CaveriVirhe(f"Excel-riviltä {numero} puuttuu mallikoodi.")
            avain = koodi.casefold()
            if avain in tuotteet:
                raise CaveriVirhe(f"Excelissä on useampi rivi koodille {koodi}. Yhdistä irtokamasaldot yhdelle riville.")

            saldo = rivi[otsikot["saldo"]]
            if isinstance(saldo, float) and saldo.is_integer():
                saldo = int(saldo)
            if saldo == "":
                saldo = None
            if saldo is not None and (type(saldo) is not int or saldo < 0):
                raise CaveriVirhe(f"Excel-rivin {numero} saldon pitää olla tyhjä tai kokonaisluku vähintään 0.")

            sahkonumero = excel_teksti(rivi[otsikot[sahkonumero_avain]]) if sahkonumero_avain else ""
            tuotteet[avain] = {
                "mallikoodi": koodi,
                "tuote": excel_teksti(rivi[otsikot["tuote"]]),
                "saldo": saldo,
                "sahkonumero": sahkonumero or None,
                "rivi": numero,
            }
        return f"{polku.name}, välilehti {lehti.title}", tuotteet
    finally:
        kirja.close()


class CaverinTyokalut:
    """Lähteet määrätään käynnistyksessä. Malli saa valita vain hakuehdot."""

    def __init__(self, ohje: Path, varasto: Path, tes: list[Path]):
        self.ohje = ohje
        self.varasto = varasto
        self.tes = tes

    @cached_property
    def ohjesivut(self) -> dict:
        return {self.ohje: lue_pdf(self.ohje)}

    @cached_property
    def tessivut(self) -> dict:
        return {polku: lue_pdf(polku) for polku in self.tes}

    @cached_property
    def varastodata(self) -> tuple[str, dict]:
        return lue_varasto(self.varasto)

    def hae_ohje(self, hakusana: str) -> dict:
        return hae_sivuilta(hakusana, self.ohjesivut)

    def hae_tes(self, hakusana: str) -> dict:
        if not self.tes:
            return {
                "tila": "tes_puuttuu",
                "viesti": "Lisää aineisto/tes.pdf tai käynnistä Caveri valinnalla --tes tiedosto.pdf.",
                "lahteet": [],
            }
        return hae_sivuilta(hakusana, self.tessivut)

    def hae_tuote(self, mallikoodi: str) -> dict:
        tunnus = tekstisyote(mallikoodi, "Mallikoodi")
        lahde, tuotteet = self.varastodata
        tuote = tuotteet.get(tunnus.casefold())
        if tuote is None:
            return {"tila": "nimike_puuttuu", "mallikoodi": tunnus, "lahteet": [lahde]}
        return {"tila": "loytyi", "tuote": tuote, "lahteet": [f"{lahde}, rivi {tuote['rivi']}"]}

    def tee_puutelista(self, osat: list[dict]) -> dict:
        if not isinstance(osat, list) or not 1 <= len(osat) <= 30:
            raise CaveriVirhe("Anna 1–30 osaa puutelistalle.")

        # Samaa osaa voi kulua useassa työvaiheessa. Tarkista kokonaistarve.
        maarat = Counter()
        koodit = {}
        for osa in osat:
            if not isinstance(osa, dict) or set(osa) != {"mallikoodi", "tarvitaan"}:
                raise CaveriVirhe("Osalle tarvitaan mallikoodi ja kappalemäärä (tarvitaan).")
            koodi = tekstisyote(osa["mallikoodi"], "Mallikoodi")
            maara = osa["tarvitaan"]
            if type(maara) is not int or maara < 1:
                raise CaveriVirhe("Tarvittavan kappalemäärän pitää olla positiivinen kokonaisluku.")
            maarat[koodi.casefold()] += maara
            koodit.setdefault(koodi.casefold(), koodi)

        lahde, tuotteet = self.varastodata
        rivit = []
        for avain, tarve in maarat.items():
            rivi = {"mallikoodi": koodit[avain], "tarvitaan": tarve}
            tuote = tuotteet.get(avain)
            if tuote is None:
                rivit.append({**rivi, "tila": "nimike_puuttuu"})
                continue

            saldo = tuote["saldo"]
            rivi.update(mallikoodi=tuote["mallikoodi"], tuote=tuote["tuote"], saldo=saldo)
            if saldo is None:
                rivit.append({**rivi, "tila": "saldo_puuttuu"})
                continue

            puuttuu = max(0, tarve - saldo)
            rivit.append({**rivi, "puuttuu": puuttuu, "tila": "vajaus" if puuttuu else "riittaa"})
        return {"tila": "laskettu", "rivit": rivit, "lahteet": [lahde]}

    def rekisteri(self) -> dict[str, Tyokalu]:
        hakusana = {"type": "string", "description": "Lyhyt hakusana tai tarkka tunnus."}
        mallikoodi = {"type": "string", "description": "Tuotteen tarkka mallikoodi."}
        osa = objektin_rakenne({
            "mallikoodi": mallikoodi,
            "tarvitaan": {"type": "integer", "minimum": 1, "description": "Tarve kappaleina."},
        })
        return {
            "hae_ohje": Tyokalu("Etsi työohjeen PDF:stä katkelmia ja sivut.",
                                 {"hakusana": hakusana}, self.hae_ohje),
            "hae_tes": Tyokalu("Etsi käyttäjän lisäämistä työehtosopimus-PDF:istä. Käytä lyhyttä hakusanaa tai pykälää.",
                                {"hakusana": hakusana}, self.hae_tes),
            "hae_tuote": Tyokalu("Hae Excelistä täsmällinen mallikoodi, tuotenimi, saldo ja mahdollinen sähkönumero.",
                                  {"mallikoodi": mallikoodi}, self.hae_tuote),
            "tee_puutelista": Tyokalu("Vertaa mallikoodien tunnettuja tarvittavia kappalemääriä Excelin irtokamasaldoihin.",
                                       {"osat": {"type": "array", "items": osa, "minItems": 1, "maxItems": 30}},
                                       self.tee_puutelista),
        }
