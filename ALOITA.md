# Caveri

Caveri on työnjohdon hakuavustaja, jota voi käyttää selaimessa ja komentorivillä. Se hakee PDF-työohjeesta, työehtosopimuksesta ja Excel-varastosta. Puutelistan kappalemäärät laskee Python, ja valmis kielimalli valitsee työkalut.

## Avaa selainkäyttöliittymä Windowsissa

1. Pura päivitys nykyiseen Caveri-kansioon ja avaa `KAYNNISTA_CAVERI.cmd`. Uudessa asennuksessa käynnistin luo Python-ympäristön ja asentaa tarvittavat Python-paketit.
2. Caveri avaa selaimen ja käynnistää Ollaman tarvittaessa. Jos Ollama puuttuu, Caveri yrittää asentaa sen Windowsin WinGetillä. Vastaa mahdollisiin asennuskysymyksiin käynnistysikkunassa. Jätä ikkuna auki käytön ajaksi.
3. Ensimmäisellä kerralla Caveri lataa automaattisesti noin 7–8 Gt:n `qwen3.5:9b`-mallin. Kun yläreunassa näkyy **Qwen3.5 9B · valmis**, kirjoita kysymys ja paina **Lähetä**. Seuraavilla kerroilla Caveri käyttää jo ladattua mallia.

Jos WinGet tai asennus ei toimi, asenna Ollama lataussivulta ja paina Caverissa **Tarkista yhteys uudelleen**. [Ollaman Windows-lataus](https://ollama.com/download/windows)

**Puutelistademo** käyttää mukana tulevia harjoitustietoja. Aineistohaku toimii myös mallin valmistelun aikana. Kokeile esimerkiksi `TES: ylityö`, `Tuote: KII-080` tai `Ohje: A-104`.

Lisää sovellettava TES kohdasta **Aineistot** ja kysy esimerkiksi ”Mitä eroa on vuorokautisella ja viikoittaisella ylityöllä?”. Caveri ajaa selainversion kielimallin omalla koneellasi ja näyttää käyttämänsä katkelmat **Lähteet**-kohdassa. Malli saa keskustelun enintään neljä viimeisintä kysymys-vastausparia. **Uusi keskustelu** tyhjentää viestit ja pitää tiedostovalinnat. Sivun päivitys tyhjentää myös tiedostovalinnat.

## Kokeile komentoriviltä Windowsissa

Pura ZIP-tiedosto. Avaa kansio VS Codessa ja avaa PowerShell-terminaali siinä kansiossa, jossa näkyy caveri.py. Käytä Pythonia 3.11 tai uudempaa. Aja nämä komennot järjestyksessä.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe caveri.py --demo
```

Asennus ja ajo käyttävät samaa Python-ympäristöä. Demo käyttää mukana tulevaa kuvitteellista PDF-ohjetta ja Exceliä. Esimerkkityössä KII-080-osia puuttuu 4, KAI-310-osia puuttuu 1 ja ANT-041:n saldo jää tuntemattomaksi, koska nimike puuttuu. Demo toimii ilman yhteyttä mallipalveluun.

## Lisää sähköalan TES

1. Varmista, mikä TES koskee asiaa ja henkilöstöryhmää. Jos käytössä on **Sähköistys- ja sähköasennusalan työehtosopimus 2025–2028**, lataa se virallisesta lähteestä. [Sähköliiton TES-PDF](https://sahkoliitto.fi/wp-content/uploads/2025/11/Sahkoistysalan-TES-2025-2028-Final-11.11.2025.pdf)
2. Tallenna PDF nimellä `tes.pdf` kansioon `aineisto`. Caveri löytää tiedoston sieltä käynnistyksen yhteydessä. Valitse tarvittaessa muu tiedosto parametrilla `--tes`.
3. Kokeile hakua ensin ilman kielimallia. Alla oleva komento näyttää osumat, tiedoston nimet ja PDF-sivut.

```powershell
.\.venv\Scripts\python.exe caveri.py --hae-tes "ylityö"
```

Haku käyttää PDF:stä kopioitavaa tekstiä. Skannattu PDF tarvitsee ensin tekstintunnistuksen. Jos käytät liitettä, anna molemmat tiedostot. Kun annat --tes-valintoja, Caveri käyttää komentoon annettuja PDF:iä.

```powershell
.\.venv\Scripts\python.exe caveri.py --tes ".\aineisto\tes.pdf" --tes ".\aineisto\taulukot-ja-lisat.pdf" --hae-tes "palkkataulukko"
```

TES-haku auttaa paikantamaan sopimuskohdan. Tarkista sovellettava sopimus, versio, liitteet ja tapauskohtainen tulkinta työpaikalla. PDF-sivu lasketaan tiedoston ensimmäisestä sivusta.

## Käytä vaihtoehtoista mallia komentoriviltä

### OpenAI API

Oletusmalli on `gpt-4.1-mini`. Tarvitset API-avaimen ja tilin, jolla kyseistä mallia voi käyttää. Aseta avain nykyiseen PowerShell-istuntoon ja kokeile kysymystä kuvitteellisella aineistolla. [OpenAI API:n pikaohje](https://developers.openai.com/api/docs/quickstart)

```powershell
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host "OpenAI API-avain" -AsSecureString)).Password
.\.venv\Scripts\python.exe caveri.py "Hae työn A-104 osat ja tee puutelista."
```

Kun TES on lisätty, voit kysyä vapaamuotoisesti.

```powershell
.\.venv\Scripts\python.exe caveri.py "Mistä kohdasta lisä- ja ylityötä käsitellään? Näytä lähdesivu."
```

Pilvimallille välitetään kysymys ja haettujen työkalujen tulokset, kuten PDF-katkelmat ja Excel-rivit. Käytä työaineistoa vain yrityksen hyväksymässä ympäristössä.

### Paikallinen Ollama

Valmis Qwen3-malli käy myös. Asenna ja käynnistä Ollama. Lataa malli kerran ja käytä sen jälkeen alla olevaa komentoa. [Ollaman Windows-lataus](https://ollama.com/download/windows)

```powershell
ollama pull qwen3:8b
.\.venv\Scripts\python.exe caveri.py --ollama "Hae työn A-104 osat ja tee puutelista."
```

Toisen Chat Completions -palvelun saat käyttöön valinnoilla `--base-url` ja `--malli`. Anna tarvittaessa sen oma avain ympäristömuuttujassa `CAVERI_API_KEY`. Mallin ja palvelun pitää tukea työkalukutsuja.

## Lisää oma PDF ja Excel

```powershell
.\.venv\Scripts\python.exe caveri.py --ohje ".\aineisto\tyoohje.pdf" --varasto ".\aineisto\varasto.xlsx" "Tee työohjeen osista puutelista."
```

Varaston Excelissä ensimmäisen rivin otsikot ovat `mallikoodi`, `tuote` ja `saldo`. Lisäksi voit käyttää saraketta `sähkönumero`. Caveri valitsee Varasto-välilehden tai Excelin aktiivisen lehden. Pidä irtokamoissa yksi rivi mallikoodia kohti ja tallenna mallikoodit ja sähkönumerot tekstinä, jos niissä on etunollia. Tyhjä saldo tarkoittaa tuntematonta määrää ja 0 on tiedossa oleva nollasaldo. Sähkönumero luetaan Excelistä.

## Laajenna Caveria

- `caveri.py` käynnistää ohjelman, valitsee tiedostot ja tulostaa vastauksen.
- `malli.py` kysyy valmiilta mallilta, mitä työkalua käytetään. Se tarkistaa työkalupyynnön ja palauttaa työkalun tuloksen mallille.
- `tyokalut.py` sisältää haut ja laskennan. Voit lisätä uuden Python-funktion ja rekisteröidä sen `rekisteri()`-metodissa. Määrittele työkalun kuvaus ja syötteet sekä tarkista niiden arvot funktion alussa.
