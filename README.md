# PrecutTool

**PrecutTool** je lokálna desktopová aplikácia pre Windows, ktorá zrýchľuje cestu od dlhých herných záznamov cez detekciu udalostí a ručný výber highlightov až po strih v **VEGAS Pro** a kontrolu finálnych renderov.

> **Stav repozitára (2026-10-10):** Repozitár je súkromný a aplikácia je určená len na osobné použitie; PrecutTool nemá produktovú licenciu a distribúcia aplikácie nie je plánovaná. Lokálne projekty, databázy, nahrávky a exporty zostávajú mimo Git. Schválený desktopový redizajn pracovných plôch je implementovaný vo verzii 0.6.0; vizuálne a workflow overenie je v [issue #4](https://github.com/denkz0ne/PrecutTool/issues/4).

## Spustenie vo Windows

Od verzie 0.12.2 sa FFmpeg a FFprobe používajú zo zvoleného priečinka alebo zo systémovej cesty. Ak chýbajú, PrecutTool ponúkne odkaz na stiahnutie Windows zostavy a výber jej priečinka `bin`. Potrebuje ich na skenovanie, náhľady a detekciu. Pokročilý SAM2 sa inštaluje samostatne v **Settings → Combat analysis**.

## Cieľový workflow

```text
Nový projekt → názov + priečinky → ručný Scan folders
                    ↓
           nové video → automatická detekcia
                    ↓
    Review: udalosti, časovanie, názov, tagy
                    ↓
            Candidate / Selected
                    ↓
                Video DONE
                    ↓
       Export: vybrať klipy → VEGAS Pro
                    ↓
                 Used
                    ↓
     Hotové VEGAS rendery: prehratie a zdieľanie
```

- **BlockFront** je prvý detekčný profil, nie názov aplikácie. Aplikácia a repozitár sa volajú výhradne **PrecutTool**.
- Základná filozofia: **automatika navrhuje, používateľ rozhoduje**. Ručne upravené klipy, existujúce projekty a doterajšia funkčnosť sa nesmú stratiť.
- Detektor ignoruje samotné `bot kill` a `assist`; rešpektuje súbežné skutočné killy; prekrývajúce sa eventové okná spája do jedného klipu, ale zachováva časové značky každej udalosti.
- Nové videá sa detegujú pri ručnom skene automaticky; staršie/ručné dáta ostávajú zachované.

Exportná história ukladá každý pokus o export do VEGAS spolu so snapshotom vybraných klipov, cieľom a výsledkom. Status `Used` sa zmení až po potvrdenom uložení projektu; jeho neskoršia ručná zmena nemení históriu. Export vytvára jedinečný názov projektu a existujúci `.veg` nikdy neprepíše.

Pri zapnutom nastavení slow motion sa všetky snímky zdroja s vyššou snímkovou frekvenciou zachovajú v projekte VEGAS: napríklad 120 FPS zdroj hrá pri projekte 30 FPS rýchlosťou 0,25× a pri projekte 60 FPS rýchlosťou 0,5×. VEGAS projekt po exporte znovu otvorí a overí rýchlosť i dĺžku klipu.

Pri nastavenom BlockFront UUID aplikácia synchronizuje zápasy z Blocklytics API (`GET /v1/players/{uuid}/matches`) po stránkach a podľa dôveryhodného UTC času nahrávky navrhne zápas pre video. Nastavenia obsahujú základnú API URL a API kľúč; kľúč sa posiela v hlavičke `Authorization: Bearer`, ukladá sa lokálne a API ho po uložení nikdy nevracia. Zápasy bez času alebo dĺžky zostanú v archíve na ručné priradenie, ale nevytvárajú časovú zhodu. Používateľ môže priradenie zmeniť alebo vymazať; neúspešná synchronizácia nemaže predtým uloženú históriu ani potvrdené snapshoty priradení. Potvrdená mapa je dostupná v šablóne názvu nových detegovaných klipov: predvolene `{map} - {event_type} - {date} {time}`. Šablóna podporuje aj `{game}`, `{event_tags}`, `{result}`, `{video}` a `{clip_number}`. Neisté alebo viaceré zhody sa vyberajú ručne.

## Dokumentácia pre agenta

- [Kompletné produktové a technické zadanie](docs/PRECUTTOOL_SPEC.md)
- [Etapy implementácie a testovacie kritériá](docs/IMPLEMENTATION_PLAN.md)
- [Pokyny pre kódovacieho agenta](AGENTS.md)
- [Otvorené rozhodnutia](docs/OPEN_DECISIONS.md)
- [Priebežný stav implementácie](docs/PROGRESS.md)
- [GitHub Issues – úlohy P0 až P8](https://github.com/denkz0ne/PrecutTool/issues)

## Plánované funkčné časti

**Projects · Review · Export · Final renders · Settings**

Cieľová distribúcia je **samostatná Windows EXE desktopová aplikácia** (inštalátor + podľa možností portable verzia), bez potreby manuálne spúšťať prehliadač alebo backend.

### Poznámka k aktuálnej fáze

Dokumenty sú schválením smeru vývoja, **nie dôkazom aktuálneho správania kódu**. Všetky technológie, existujúce formáty exportu a migračné možnosti sa musia overiť auditom aktuálnej lokálnej aplikácie. Nevykonávať deštruktívne migrácie, neprepisovať existujúce používateľské projekty.

### Windows desktop build (vývojový)

Build potrebuje Node.js/npm a Python 3.12. Príkaz vytvorí inštalátor NSIS aj portable EXE:

```powershell
npm ci
npm run build:win
```

Výstupy sú v `dist/`. Aplikácia ukladá nastavenia a SQLite databázu do vlastného priečinka v `%APPDATA%\PrecutTool`. Pri prvom spustení ponúkne výber starého `pipeline.yaml` alebo SQLite databázy. Databázu skopíruje read-only snapshotom, overí a migruje iba kópiu; originál necháva na mieste. Ak sa vyberie YAML, aplikácia zachová staré nastavenia a priečinky. Voľba prázdneho profilu túto jednorazovú ponuku preskočí.

Build Windows aplikácie automaticky stiahne pripnutý LGPL variant FFmpeg/ffprobe, overí SHA-256 a zabalí len nástroje a ich licenčné upozornenie. Detaily a otvorený release checklist sú v [zázname distribúcie FFmpeg](docs/THIRD_PARTY_FFMPEG.md). Aktuálny detektor používa RapidOCR z Python runtime. VEGAS Pro je potrebný pre roundtrip exportu.

V **Settings → Diagnostics & data safety** možno stiahnuť konzistentnú SQLite zálohu; aplikácia ponechá originálnu databázu nedotknutú. Projektová obrazovka zobrazuje súhrn videí, udalostí, klipov, VEGAS exportov a potvrdených renderov.

### Spustenie migrovaného baseline na vývoj

Toto je dočasný Python/browser baseline, nie finálna EXE aplikácia. Vo Windows PowerShelli:

```powershell
py -3.12 -m pip install -e ".[dev,ocr,watch,analysis]"
Copy-Item config\pipeline.example.yaml config\pipeline.yaml
# Doplň lokálne cesty k FFmpeg/ffprobe a zdrojovým priečinkom do pipeline.yaml.
.\start_blockfront_review.cmd --no-browser
```

Audit, obmedzenia migrácie a rollback sú v [docs/BASELINE_AUDIT.md](docs/BASELINE_AUDIT.md). Historické poznámky pôvodnej aplikácie sú v `docs/legacy/`.

## Repozitár

https://github.com/denkz0ne/PrecutTool

### Desktop UI acceptance (synthetic profile only)

Generate an isolated profile with `py -3.12 scripts/create_ui_fixture.py --root work/ui-profile --ffmpeg dist/ffmpeg/ffmpeg.exe`, start the review service from its generated YAML, and run `npm run test:ui`. The test requires Chrome (or Playwright Chromium with `PRECUTTOOL_TEST_BROWSER=chromium`). For the packaged app run `node tests/ui_redesign.cjs --exe dist/win-unpacked/PrecutTool.exe --profile work/ui-profile`; it controls and restarts only that explicit synthetic profile. Screenshots go to ignored `work/ui-acceptance/`. The test covers real clip/match editing and preflight cancellation, timeline drag, three-video resume, settings, responsive scale/ratios, compact panes, empty/error states and virtualization.

### Nastavenia a príprava renderov (0.7.0)

Settings → Detector profile nastavuje podporované parametre OCR/ROI, triedy udalostí a časovanie nových návrhov; globálne hodnoty možno prepísať pre aktuálny projekt. Settings → Export profiles obsahuje šablónu názvu VEGAS projektu, vlastné názvy markerov, voliteľnú cestu k VEGAS a uložené canvas/FPS presety. Export zobrazuje náhľady a tagy.

Na stránke projektu pri potvrdenom finálnom renderi je Prepare publication: uloženie názvu/popisu/hashtagov, plánovaných variantov a cover frame, kopírovanie popisu, stiahnutie JSON podkladov a JPEG coveru. Skutočné publikovanie do účtov ostáva samostatnou integráciou.
