"""Caveri, laajennettava työnjohdon hakuavustaja."""

import argparse
import os
import re
import sys
from pathlib import Path

from malli import ChatMalli, kysy_mallilta
from tyokalut import CaverinTyokalut, CaveriVirhe


AINEISTO = Path(__file__).resolve().with_name("aineisto")
DEMO_OHJE = AINEISTO / "demo_tyoohje.pdf"
DEMO_VARASTO = AINEISTO / "demo_varasto.xlsx"
TES_OLETUS = AINEISTO / "tes.pdf"


def tee_malli(args: argparse.Namespace) -> ChatMalli:
    if args.ollama:
        return ChatMalli(args.malli or "qwen3:8b", "http://127.0.0.1:11434/v1")
    if args.base_url:
        if not args.malli:
            raise CaveriVirhe("Anna omalle rajapinnalle mallin nimi valinnalla --malli.")
        return ChatMalli(args.malli, args.base_url, os.environ.get("CAVERI_API_KEY"))

    avain = os.environ.get("OPENAI_API_KEY", "").strip()
    if not avain:
        raise CaveriVirhe("Aseta OPENAI_API_KEY tai kokeile Caveria valinnalla --demo. Paikallinen vaihtoehto on --ollama.")
    return ChatMalli(args.malli or "gpt-4.1-mini", "https://api.openai.com/v1", avain)


def aja_demo(tyokalut: dict) -> tuple[str, list]:
    """Vakiokysymys havainnollistaa työnkulun ilman mallipalvelua."""
    ohje = tyokalut["hae_ohje"].toiminto(hakusana="A-104")
    if not ohje["osumat"]:
        raise CaveriVirhe("Demon mukana tullutta työohjetta ei löytynyt haulla.")
    osat = []
    for koodi, maara in re.findall(r"^([A-Z]+-\d+) (\d+) kpl$", ohje["osumat"][0]["katkelma"], re.M):
        osat.append({"mallikoodi": koodi, "tarvitaan": int(maara)})
    lista = tyokalut["tee_puutelista"].toiminto(osat=osat)
    return (
        "Demo: Mitä työkeikalle A-104 pitää hankkia?\n"
        "Caveri haki tarpeet työohjeesta ja vertasi niitä irtokamojen saldoihin.",
        [("hae_ohje", ohje), ("tee_puutelista", lista)],
    )


def tulosta(teksti: str, tulokset: list[tuple[str, dict]]) -> None:
    print(f"\nCaveri\n{teksti}")
    for nimi, tulos in tulokset:
        if "virhe" in tulos:
            print(f"\nTyökalun {nimi} ilmoitus: {tulos['virhe']}")
        if tulos.get("tila") == "tes_puuttuu":
            print(f"\n{tulos['viesti']}")
        if nimi == "hae_tuote" and tulos.get("tila") == "loytyi":
            tuote = tulos["tuote"]
            saldo = "tuntematon" if tuote["saldo"] is None else f"{tuote['saldo']} kpl"
            sahkonumero = tuote["sahkonumero"] or "puuttuu"
            print(f"\nTuotetieto: {tuote['mallikoodi']} {tuote['tuote']} · saldo {saldo} · sähkönumero {sahkonumero}")
        if nimi == "tee_puutelista" and tulos.get("tila") == "laskettu":
            print("\nPuutelista")
            for rivi in tulos["rivit"]:
                alku = f"  {rivi['mallikoodi']} · tarve {rivi['tarvitaan']} kpl"
                if rivi["tila"] == "nimike_puuttuu":
                    print(f"{alku} · nimikettä ei löytynyt")
                elif rivi["tila"] == "saldo_puuttuu":
                    print(f"{alku} · saldo puuttuu")
                else:
                    print(f"{alku} · varastossa {rivi['saldo']} kpl · puuttuu {rivi['puuttuu']} kpl")

    lahteet = dict.fromkeys(lahde for _, tulos in tulokset for lahde in tulos.get("lahteet", []))
    if lahteet:
        print("\nHaetut lähteet")
        for lahde in lahteet:
            print(f"  {lahde}")
    else:
        print("\nAineistosta ei saatu tarkistettavia lähdeviitteitä.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Caveri hakee työohjeita, TES-kohtia ja varastotietoja.")
    parser.add_argument("kysymys", nargs="?", help="Kysymys lainausmerkeissä.")
    toiminto = parser.add_mutually_exclusive_group()
    toiminto.add_argument("--demo", action="store_true", help="Aja mukana tuleva harjoitustyö ilman kielimallia.")
    toiminto.add_argument("--hae-tes", metavar="HAKUSANA", help="Hae TES-PDF:stä ilman kielimallia.")
    parser.add_argument("--ohje", type=Path, help="Oma tekstillinen työohje PDF:nä.")
    parser.add_argument("--varasto", type=Path, help="Oma irtokamojen XLSX-taulukko.")
    parser.add_argument("--tes", type=Path, action="append", help="TES-PDF. Toista valinta tarvittaessa liitteille.")
    parser.add_argument("--malli", help="Palvelussa käytettävän kielimallin nimi.")
    yhteys = parser.add_mutually_exclusive_group()
    yhteys.add_argument("--ollama", action="store_true", help="Käytä paikallista Ollamaa.")
    yhteys.add_argument("--base-url", help="Muun Chat Completions -palvelun osoite, esim. https://palvelu.example/v1.")
    args = parser.parse_args()
    if args.hae_tes is not None and args.kysymys is not None:
        parser.error("--hae-tes ottaa hakusanan. Vapaa kysymys on oma ajotapansa.")
    if args.demo and (args.kysymys or args.ohje or args.varasto or args.tes):
        parser.error("--demo käyttää vakiokysymystä ja mukana tulevaa aineistoa.")

    try:
        tes = args.tes or ([TES_OLETUS] if TES_OLETUS.is_file() else [])
        tyokalut = CaverinTyokalut(args.ohje or DEMO_OHJE, args.varasto or DEMO_VARASTO, tes).rekisteri()
        if args.hae_tes is not None:
            tulos = tyokalut["hae_tes"].toiminto(hakusana=args.hae_tes)
            if tulos["tila"] == "tes_puuttuu":
                raise CaveriVirhe(tulos["viesti"])
            print("Caveri · TES-haku")
            for osuma in tulos["osumat"]:
                print(f"\n{osuma['tiedosto']} · PDF-sivu {osuma['pdf_sivu']}\n{osuma['katkelma']}")
            if not tulos["osumat"]:
                print("Hakusanalla ei löytynyt osumia.")
            return 0
        if args.demo:
            teksti, tulokset = aja_demo(tyokalut)
        else:
            malli = tee_malli(args)
            kysymys = args.kysymys or input("Kysy Caverilta: ")
            if not kysymys.strip():
                raise CaveriVirhe("Kirjoita kysymys.")
            teksti, tulokset = kysy_mallilta(malli, kysymys.strip(), tyokalut)
        tulosta(teksti, tulokset)
        return 0
    except (CaveriVirhe, EOFError) as virhe:
        print(f"Caveri: {str(virhe) or 'Kysymystä ei saatu luettua.'}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
