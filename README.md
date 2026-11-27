# PV Meta katalóg: generátor obrázkov a feedu

Každú noc (3:30 UTC) GitHub spustí `generator.py`: prejde katalóg profivzdelavanie.sk, ku každému budúcemu školeniu vyrobí obrázok 1080 × 1080 podľa šablóny a zapíše `feed.csv` pre Meta katalóg. Výsledok je verejne na GitHub Pages:

- feed: `https://<používateľ>.github.io/pv-katalog/feed.csv`
- obrázok: `https://<používateľ>.github.io/pv-katalog/img/<id kurzu>.png`

Návrh a súvislosti: `PV/FB-Profivzdelavanie/navrhy/mp_META-KATALOG-NAVOD.md`.

## Súbory

| Súbor | Čo |
|---|---|
| `generator.py` | stiahne kurzy, vyrenderuje obrázky, zapíše feed |
| `sablona.json` | rozmiestnenie textov a fotky, farby okruhov, vylúčené témy, prepis okruhu |
| `logo.png` | logo Profivzdelávanie (z webu, priehľadné pozadie) |
| `sablony/<okruh>.png` | voliteľné vlastné pozadia 1080 × 1080; kým chýbajú, kreslí sa svetlé pozadie s tyrkysovou žiarou v štýle PV bannerov (farby v `sablona.json`, `farby`) |
| `fonty/` | Montserrat (licencia OFL) |
| `.github/workflows/katalog.yml` | nočné spustenie a zverejnenie na GitHub Pages |

Lokálny test: `python generator.py --limit 10 --nahlad --out out` (obrázky v `out/img`, náhľad `out/nahlad.jpg`).

## Prvé nastavenie na GitHube (len cez web)

1. **Nový repozitár:** github.com, vpravo hore **+**, **New repository**. Názov `pv-katalog`, **Public**, nič nezaškrtávať, **Create repository**.
2. **Nahrať súbory:** na stránke repozitára odkaz **uploading an existing file**. Z priečinka `PV/meta-katalog` pretiahnuť `generator.py`, `sablona.json`, `README.md` a priečinky `fonty` a `sablony`. Dole **Commit changes**.
3. **Workflow:** **Add file**, **Create new file**, do názvu napísať presne `.github/workflows/katalog.yml`, obsah skopírovať z rovnomenného súboru v `PV/meta-katalog/.github/workflows/`. **Commit changes**.
4. **Zapnúť Pages:** **Settings**, vľavo **Pages**, **Build and deployment**, **Source: GitHub Actions**.
5. **Prvé spustenie:** záložka **Actions**, vľavo **PV Meta katalog**, vpravo **Run workflow**. Po 3 až 6 minútach zelená fajka.
6. **Kontrola:** otvoriť `https://<používateľ>.github.io/pv-katalog/feed.csv`.

## Zmena šablóny alebo pravidiel

V repozitári otvoriť súbor (napr. `sablona.json` alebo `sablony/mzdy.png`), ikona ceruzky alebo **Add file, Upload files** s rovnakým názvom (prepíše sa), **Commit changes**. Najbližšie nočné spustenie (alebo **Run workflow**) použije novú verziu.

## Meta

Commerce Manager, Katalógy, nový katalóg (E-commerce), **Zdroje dát**, **Dátový feed**, **Plánovaný feed**, URL `feed.csv`, denne, mena EUR. Skupiny produktov podľa `custom_label_0` (`okruh_hlavny_mzdy` …).

## Zrušené termíny (9. 11. 2026)

Termín s `date.state` 2 (web ho ruší, napríklad kurz 11. 11. Fakturácia podľa zákona o DPH) generátor preskočí. Kurz so zrušeným jediným termínom tak z feedu vypadne. `course.state` ostáva pri zrušení 1, preto by ho pôvodná kontrola nevyhodila. Bežný termín má `date.state` 0.

## Cenový label (27. 11. 2026)

Školenie, ktorého vstupenka má cenu bez DPH uvedenú v `sablona.json` → `cenovy_label.ceny_bez_dph` (dnes `[20]`), dostane vpravo hore label „20 € bez DPH“ vysunutý z pravého okraja (biela prechádza do svetlej tyrkysovej, vľavo tenká tyrkysová linka). Schválil Michal 27. 11. (variant C z `PV/FB-Profivzdelavanie/navrhy/mp_akvizicia20_ramik_27-11/`). Ostatné školenia sa nemenia. Vypnutie: `"ceny_bez_dph": []`. Text je len cena z webu, nikdy „zľava“, kým web neukáže pôvodnú cenu.

