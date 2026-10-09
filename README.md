# PrecutTool

**PrecutTool** je lokálna desktopová aplikácia pre Windows, ktorá zrýchľuje cestu od dlhých herných záznamov cez detekciu udalostí a ručný výber highlightov až po strih v **VEGAS Pro** a kontrolu finálnych renderov.

> **Stav repozitára:** Nový projektový repozitár. Obsahuje produktové zadanie a plán migrácie existujúcej aplikácie; samotný existujúci zdrojový kód zatiaľ nemusí byť v repozitári. Agent má najprv vykonať audit lokálnej aplikácie, až potom začať s migráciou a implementáciou. Toto nie je potvrdenie, že požiadavky už sú naprogramované.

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

## Repozitár

https://github.com/denkz0ne/PrecutTool
