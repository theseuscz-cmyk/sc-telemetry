# ToDo

## Další verze
- [ ] **Issue Reporter** (nápad 18. 12. 2026, z Karlova návrhu s GPT; na 5.0 nečeká): podklady pro Issue Council
      bez přerušení hraní. Aplikace jen připraví, hráč vyplní a odešle sám (žádná AI, nic se neodesílá).
      - Zachycení: globální zkratka (RegisterHotKey vedle tray ikony, nastavitelná, ne kolize s bindy SC – hra ji
        pak nedostane) + položka v menu ikony; krátké pípnutí. Uloží čas a prostředí (LIVE/PTU) do DB.
      - Výřez Game.log uložit hned po zachycení (výchozí −5 min / +30 s), ne až při otevření (logy se ztrácí).
        Dvě vrstvy: shrnutí (notifikace kontraktů, chyby, SystemQuit + kód příčiny, build, větev, shard)
        a surový výřez. Jméno hráče / GEID / ID maskovat vždy automaticky.
      - Snímky: screenshot monitoru se hrou při stisku (Pillow ImageGrab, JPG; ověřit, že není černý ve
        fullscreenu) + snímky hry z `LIVE\screenshots` v časovém okně (čas je v názvu souboru). Náhled se
        zaškrtávátkem „přiložit“, výchozí nezaškrtnuto (obrázek zamaskovat nejde – jména v mobiGlasu / chatu).
      - Stránka: seznam rozpracovaných reportů (přežijí restart), formulář podle skutečných polí IC s počítadly
        (Title 60, Step 150 × max 10, What happened 520, Expected 320, Workaround 320), kopírování polí,
        export složky (txt + obrázky) do Dokumentů, odkaz na Issue Council. Lze i ručně z časového rozsahu.
      - Formulář srozumitelnější než u CIG: pod každým polem krátká nápověda + příklad; kroky jako řádky
        (Enter = další krok, přesun, smazání); počítadlo zezelená / zoranžoví / zčervená, nic se neořezává
        potichu; build, prostředí a čas UTC vyplněné samy (ukázat, co vybrat v IC); průvodce severity
        s příklady (Playable … Unplayable / blokátor vydání); připomínka „nejdřív vyhledej existující issue
        a raději přidej Contribute“ + klíčová slova ke kopírování; „Kopírovat postupně“ – jedno tlačítko
        kopíruje pole v pořadí formuláře IC (Title -> Steps -> …), ukazuje, které je na řadě.
      - Až poběží API 5.0 (viz docs/telemetry-api-5.0.md): kruhový buffer ~1× za s, 5 min, jen změny ->
        časová osa ke zprávě: stav hry (menu / načítání / pauza), lokace (hierarchie + jurisdikce + armistice),
        loď (název, třída, přistáno, podvozek, zdraví, štíty, QT stav + cíl), pěšky / EVA / sedadlo + režim,
        **sledovaný kontrakt** (název, text cíle, splněno / celkem, revize – u chyb jako 17. 12. ukáže zaseknuté
        cíle a smyčku „Return to…“), události (sedadlo, downed, smrt, respawn), a shard / ping / ztráta paketů /
        FPS a hitche serveru, pokud má hráč zapnuté Debug Info (nabídnout v návodu). Bez player_name.
        Souřadnice X/Y/Z API nedává.
- [ ] **Přístup z mobilu přes domácí síť** (nápad 17. 12. 2026, zatím nestavět): pro hráče s jedním monitorem –
      mobil vedle klávesnice jako druhý displej. Vypínač v menu ikony (výchozí vypnuto) -> server i na 0.0.0.0 (firewall
      se zeptá), náhodný klíč v adrese (bez něj z jiného zařízení nic; PC ho nepotřebuje – aplikace nemá přihlášení
      a POST mění data), QR kód s adresou v menu ikony. Největší práce: projít stránky pro úzký displej.
- [ ] Další úpravy rozvržení podle Karlova návrhu (tři čísla nahoru? záložky?).
- [ ] Zakázka rafinace bez otevření obchodu rafinérie se v logu neliší od terminálu ASOP (oba jen
      `OnRequestFetchVehicles`) -> 14. 12. se zařadila jako ASOP. Při příští rafinaci najít rozlišující řádek.
- [ ] Nápad (19. 12., zatím ne – pády řeší crash report CIG): záznam pádu v reportech. Crash Handler ukládá do
      `%LOCALAPPDATA%\Star Citizen\Crashes` (build.info, game.log s crash blokem: „Fatal Error Thrown: …“, Exception
      + digest, Is GPU crash / Timeout / out of memory, paměť), screenshot.jpg, error.dmp (~300 MB). Lehká varianta:
      automatický záznam (čas, hláška, paměť, kontext), „Hledat v IC“, počítadlo opakování stejného pádu, převod na report.
- [ ] Plán výroby uložit do data/ (teď jen prohlížeč) + napojení na Suroviny (kde co těžit).

## 0.17.1 (vydáno 29. 12. 2026)
- [x] **Issue #1 (29. 12. 2026)**: nákup komodity s auto-loadem do lodi stojí ~0,33 % víc než cena v logu
      (log 1 243 091, strženo 1 247 231) -> u TDD nákupů tolerance jen nahoru do 1 %, náklad obchodu = skutečně
      stržená částka. Claim v 5.0 má nový řádek `<Claim request sent> … Expedited: 0/1` -> parser. Testy v
      `tests/test_issue1.py`. Starší nespárované nákupy (už zařazené jinam, např. ASOP) se samy nepřepárují.

## 0.17.0 (vydáno 21. 12. 2026)
- [x] **Issue Reporter – 2. část: screenshoty** (20. 12.): snímek monitoru se hrou při stisku zkratky (Pillow ImageGrab)
      + herní screenshoty z `LIVE\screenshots` v okně −10 / +15 min (čas z názvu souboru); zaškrtnuté se kopírují do
      `prilohy` (ty se přetáhnou do IC), tlačítko „Otevřít složku příloh“, export je přibalí.
- [x] Krokový formulář pro IC je v základu zabalený (21. 12., Karel: nejčastěji Contribute k existujícímu issue – stačí
      log + snímky + build/shard); rozepsaný draft se otevře sám. Uložit / Odesláno / Smazat zůstávají vidět.
- [x] Reporty: závažnost podle IC (Critical / Hardly Playable / Playable / Polish) s průvodcem.
- [x] Reporty: kategorie Exploit / Account Issue = soukromá (vidí jen autor a CIG) – nápověda u kategorií + závorka u čipu.
- [x] Kontrola verze: „✓ máš nejnovější (kontrolováno 19. 12.)“ – datum poslední kontroly místo čísla verze
      (výsledek si pamatuje aplikace, vydrží F5; dřív svítil, dokud se stránka nenačetla znovu – i dny).

## 0.16.0 (vydáno 19. 12. 2026)
- [x] **Kontrola aktualizace – jen na kliknutí** (19. 12., Karel: repost na DC nestačí; slib „nic neposílá ven“):
      tlačítko „⟳ Kontrola verze“ vpravo nahoře vedle stavu hry (Karel: v patičce si ho nikdo nevšimne; ne
      „Aktualizace“ – působilo jako výzva) a v menu ikony -> dotaz na GitHub API releases/latest, nic dalšího.
      Novější verze -> pruh „Stáhnout →“ (releases/latest), řádek v tooltipu, položka „Stáhnout novou verzi“ v menu.
      Připomínka bez internetu: apka si pamatuje verzi hry (`data/posledni_hra.json`); po patchi pruh „Hra se
      aktualizovala (from → to) – zkontroluj“ (`data/aktualizace_hry.json`, Skrýt / zmizí po kontrole). Podle stáří
      verze ne (Karel: časem nebude co měnit). README: věta o jediném připojení.
- [x] Kontrakty: MissionId jen ve tvaru UUID (mock psal `[1]` -> dedupe slil kontrakty, diag 1/16); dedupe se v
      diagnostice počítá jako přečtený řádek (jinak by hra s oběma řádky hlásila „partial“).

## 0.15.1 (vydáno 19. 12. 2026)
- [x] **Kontrakty v 5.0 se nezařazovaly**: 5.0 už nepíše notifikaci „KONTRAKT DOKONČEN: …“ (jen název kontraktu).
      Konec mise z jazykově nezávislého řádku `<EndMission> … MissionId[…] CompletionType[Complete|Fail|Abandon]`
      (Deactivate = bez výplaty), název z „KONTRAKT PŘIJAT“ podle MissionId. 4.x logy mají oba záznamy (400 EndMission /
      333 notifikací) -> dedupe podle MissionId. Ověřeno ve hře: Red Level Contract +73 500 -> Kontrakty.
      Odměny za Volání do zbraně (500 aUEC) v 5.0 dál chodí jako notifikace s částkou. Abandon v 5.0 LIVE funguje.
- [x] **Servis na plošině po částech**: platby po ~6 s (oprava, munice, palivo), signál z telemetrie jeden -> další platby
      padaly do „Terminál ASOP“ / nezařazené. Platba do ±60 s od signálu servisu (i použitého) = Servis lodi.
- [x] **Oprava lodi je v 5.0 placená** (dřív jen ukázaná cena): signál `repair_up` z `vehicle.state.health` (nárůst na
      plošině), popisek „Servis lodi (palivo / munice / oprava)“. Neověřeno ve hře (Karel neměl poškození).

## 0.15.0 (vydáno 19. 12. 2026)
- [x] **Recepty blueprintů + plán výroby** (19. 12. 2026, Karlův nápad): `item_types.py` čte i recept
      (CraftingBlueprintRecord -> tiers[0].recipe.costs: čas, sloty, suroviny v SCU / předměty v kusech, min. kvalita,
      vliv kvality na vlastnosti) -> `recipes.json`. Stránka Blueprinty: karta Výroba (recept, klik na název / ✓ zbroje,
      `?rc=`), plán výroby se součtem surovin (localStorage). `gamedata.py`: po patchi (změna Data.p4k, ustálená 2 min,
      hra neběží) přečte katalog + recepty z hráčova Data.p4k do `data/hra_data/` (~15–55 s), tlačítko „Načíst ze hry
      znovu“; ruční úpravy receptu (`data/recepty_upravy.json`, značka „upraveno ručně“, „hra recept změnila“, vrátit
      podle hry). `zstandard` v requirements. Katalog z 5.0: 1706 blueprintů (+87), 1709 receptů.
      Zbývá: plán do data/ (teď jen prohlížeč), napojení na Suroviny (kde těžit), výzkum je v datech 5.0 prázdný.
- [x] **Issue Reporter – 1. část** (19. 12.) (`reporter.py`, `hotkey.py`, `web/reports.html`, `/reporty`):
      zkratka Ctrl+Shift+F11 (Shift+F12 u Karla drží jiný program – chyba 1409) + přebindování na stránce
      (`data/zkratka.json`, změna za běhu přes PostThreadMessage), položky v menu ikony, pípnutí. Report = složka
      `data/reports/<id>/` (report.json, log.txt, summary.json, timeline.json); výřez −5 min / +30 s se uloží 30 s po
      stisku (po restartu apky se dokončí). Anonymizace: jméno / GEID / accountId z řádku postavy a `nickname=`
      v logu + player_name z API (jen v paměti); test na LIVE logu 0 úniků. Shrnutí: build, větev, CL, shard, server,
      notifikace, chyby (seskupené), odpojení. Časová osa z API (1×/s, jen změny, 30 min). Formulář s počítadly
      (nic se neořezává), kroky po řádcích, závažnost s příklady, „Kopírovat postupně“, export do Dokumentů,
      „Z času“ pro zapomenutou zkratku. Zbývá: screenshoty, ověřit časovou osu a zkratku na živé hře.
- [x] Zkratka reportu: RegisterHotKey ve hře nefunguje (hra čte klávesnici přes Raw Input a globální zkratky
      v popředí blokuje) -> `hotkey.py` čte stav kláves GetAsyncKeyState ~30×/s (bez háčku). Hra klávesu dostane taky
      -> výchozí **Pause** (Ctrl+Shift+F11 = podřep + mobiGlas). Ověřeno ve hře 19. 12. Snímek „v okamžiku stisku“:
      místo (bez duplicit „Stanton > Stanton“), jurisdikce, loď, shard z API, ping / FPS klienta i serveru (Debug Info;
      server ~14 FPS na 5.0). Paměť poslední složky hry (`data/posledni_hra.json`) – report i po pádu hry / restartu.

## 0.14.0 (vydáno 19. 12. 2026)
- [x] **Heslo pro oficiální Telemetry API (5.0)** (19. 12. 2026, 5.0 nečekaně na LIVE, build 13468618, 5.0.205):
      `proto/` + `gen/` = SDK sc-5.0.4 (bit po bitu shodné s descriptorem v LIVE exe, schema_check vše ok), licence RSI
      v `proto/LICENSE-RSI.txt` + `NOTICE-RSI.txt` (i do balíčku přes build.ps1). Hlavička `authorization: Bearer`,
      kandidáti: heslo z apky (`data/telemetrie.json`, nikdy se nevrací v API) -> `user.cfg` -> `attributes.xml` profilu;
      jeden pokus za cyklus (žádná dávka špatných -> RESOURCE_EXHAUSTED). Stavy missing / wrong / no_pass / throttled
      (no_pass podle textu „has no passphrase yet“). Žlutý pruh s polem na heslo (nepřestaví se při refreshi), POST
      `/api/telemetry-passphrase` jen s JSON (CORS preflight brání cizím stránkám). Mock: `MOCK_PASSPHRASE`.
      README cs/en (krok 4 instalace), `zapnout-telemetrii.ps1` označen jako zastaralý. Otestováno na mocku.
      **Ověřit na živé hře 5.0:**
      - [ ] formáty Game.logu na 5.0 (kontrakty, smrti, TDD, nákupy…; zatím viděno jen ASOP 14/14)
      - [x] připojeno 19. 12. 11:19 (LIVE 5.0, ještě v loading screenu), heslo apka načetla sama z `attributes.xml`
            (`GameTelemetryPassphrase`, profil default); `user.cfg` v LIVE není. Zůstatek navázal na 18. 12. (bez wipu).
      - [ ] co dnes dělá proměnná `GRPC_CLIENT_SERVER_ENABLED` (v exe 5.0 pořád 1×): pokud nic, z instalátoru
            úlohu odebrat úplně (v 0.14.0 jen přejmenovaná na „pro starší verze hry 4.x“; FinishedLabel už
            radí zapnout Game Telemetry ve hře místo restartu launcheru)
      - [ ] DEAD / RESPAWN události (počítadlo smrtí jako druhý zdroj)
- [x] **Wipe = epocha, ne mazání** (17. 12. 2026, připraveno předem): „Ano, wipe“ -> druhý krok „Co wipe smazal?“
      (blueprinty / náklad ve skladech, tabulka `wipe_scope`; wipe bez řádku nemá vliv). Blueprinty: od wipu jen získané
      (i znovu, sloupec `ts_last`), „Před wipem“ = starší stav jen k prohlížení; ruční přidání starého ho přesune do nové
      epochy, smazání vrátí. TDD: wipe skladů zahodí otevřené loty (nevyprodaný náklad, FIFO). Pronájmy a rafinérie
      z doby před jakýmkoli wipem se skryjí. „Zrušit wipe“ na stránce blueprintů (wipe -> sync, rozsah smazán).
      Nevyřešeno: čára „wipe“ v grafu zůstatku (sezení už má štítek wipe).
- [x] **Náhodné chyby updateru** („NoneType not subscriptable“, „not enough values to unpack“, „sqlite3 InterfaceError:
      bad parameter or API misuse“, `since = None` v mode_spans; 17.–19. 12.): čtení z jednoho sqlite spojení z víc vláken
      bez zámku. Čtecí metody Store/Ledger teď pod `@locked` (RLock). Zátěž 6 vláken × 150 build_state na mocku: 0 chyb.
      Log „heslo chybí“ jen při změně stavu (ne každých 5 s); složka hry se zjistí hned při startu (heslo z profilu).

## 0.13.2 (vydáno 17. 12. 2026)
- [x] Blueprinty: název „@item_Name…“ (hra neměla text předmětu, 13. 11. u testera) se přeloží přes klíče
      v `item_types.json` („keys“); předpona třídy komponenty z komunitního překladu („Civ/1/A Gelid“) zůstane
      v názvu, typ se hledá bez ní.
- [x] Blueprinty: ruční přidání (+ Přidat, našeptávání ~2300 názvů ze hry, `/api/blueprints/names`). Výchozí blueprinty
      (T1 komponenty, NDB-30, FR-66… u testera ve fabrikátoru „Owned“) hra do logu nezapíše. Sloupec `blueprints.manual`;
      smazat jde jen ruční, příchod z logu ruční značku zruší.
- [x] Blueprinty: katalog „Doplnit z katalogu“ – všech ~1620 vyrobitelných blueprintů z Game2.dcb (CraftingBlueprintRecord
      -> entityClass -> Localization.Name/Description -> global.ini), kategorie jako fabrikátor (zbroj, ruční zbraně,
      lodní komponenty / zbraně S0–S6), ukazuje jen nevlastněné, zaškrtnout -> „Přidat vybrané“ (POST add_many).
      Podnět: tester přišel o logy přejmenováním PTU -> LIVE (360 BP ve fabrikátoru, 155 v logu).
      `dcb.py` = čtečka DataCore; `item_types.py` čte global.ini i Game2.dcb přímo z Data.p4k (~16 s).
      Typy nově i pro názvy s klíčem `_SCItem` (elektrárny) a z popisu předmětu v DCB (2911 typů).
      Známé: zásobníky s českým názvem z komunitního překladu se s katalogem nespárují (ukážou se jako nevlastněné).

## 0.13.1 (vydáno 17. 12. 2026)
- [x] Blueprinty: kategorie podle typu předmětu ze hry („Item Type:“ v popisu v global.ini) -> `assets/item_types.json`
      (2267 názvů, `item_types.py`, po patchi přegenerovat). Lodní zbraně, součástky, těžba a nástroje, výstroj;
      typ jako mezititulek. Podnět: hráč s 25 stranami ve fabrikátoru (NDB, Deadbolt, hlavy, štíty…) měl vše v Ostatní.

## 0.13.0 (vydáno 17. 12. 2026)
- [x] Karta Rafinérie: odpočet zakázek rafinace. Hra dobu zakázky nezapisuje -> zaplacená zakázka se nabídne
      („zadat dobu“, opsat z terminálu), odpočty v tabulce `refinery_jobs`, upozornění prohlížeče po dokončení.
- [x] Karta Expedice: stopky s pojmenovanými fázemi (Start / Další fáze / Konec + SCU -> SCU/h), historie
  posledních 6 expedic. Zaplacené zakázky rafinace se do tabulky fází vkládají samy jako značky (z ledgeru).
  Start: hned / po povolení k odletu (HUD „Hangar Request Completed“, CZ+EN, logwatch.EXP_TRIGGER). Zóna příměří
  zamítnuta – opouští se už výstupem z výtahu do hangáru.
- [x] Přehlednost: „Podle sekcí“ je 4. pohled u hlavního grafu (+ řádek Celkem); Cíl/Pronájmy/Rafinérie/Expedice
  se sbalí do tlačítek, když nic neběží (rozbalení se pamatuje v localStorage `foldOpen`).
- [x] TDD: stránkování Suroviny (10), Trasy (5), Nevyprodaný náklad (5).
- [x] Stránka Blueprinty (`/blueprinty`): HUD „Received Blueprint: …“ (anglicky i v CZ hře), za běhu z Game.log,
      starší jednou z logbackups (tabulka `scanned_logs`, první průchod ~4 s). Zbroj jako mřížka sada × díl,
      zbytek podle kategorií (odhad podle názvu). 16. 12. 2026: 54 blueprintů od 4/2026.
      Sekce sbalitelné (localStorage `bpOpen`), editovatelné poznámky (tabulka `bp_notes`; u zbroje na řádek sada+varianta).
      Recepty (suroviny na výrobu) v logu nejsou – případně z Game2.dcb; Karel zatím nechce.

## Čeká na PTU 5.0 (až bude hratelné)
- [~] **Oficiální Telemetry API + heslo** (19. 12.: povinná část hotová, viz Další verze; zbytek = nápady níže) (podrobně: `docs/telemetry-api-5.0.md`; oznámeno 18. 12. 2026, comm-link 21500 „Introducing Telemetry & StarDeck“,
      docs developers.robertsspaceindustries.com/sc/sdk/5.0.0/telemetry/, SDK 5.0.4 na github.com/cig-oss/starcitizen-sdk).
      Stejný gRPC 127.0.0.1:2942, balíček sc.game.telemetry.v1, `uec_balance` dál pole 4 -> kompatibilní.
      Zapnutí ve hře: Options -> Comms, FOIP, VR & Head Tracking -> Game Telemetry = Yes (výchozí vypnuto).
      **Každé volání musí poslat metadata `authorization: Bearer <heslo>`**, jinak UNAUTHENTICATED (UNAVAILABLE = hra
      heslo ještě nemá, RESOURCE_EXHAUSTED = moc špatných pokusů). Heslo: v nastavení hry, nebo `user.cfg`
      `server.game.telemetry.passphrase = …` (prázdné -> hra vygeneruje a uloží „do profilu“ – kam, zjistit).
      Plán (Karel 18. 12.: počkat na PTU build s tímto nastavením, dnes LIVE nebude): poslat hlavičku, políčko pro
      vložení hesla (uložit v data/, nevracet v API), číst heslo z `user.cfg`, banner při UNAUTHENTICATED s návodem,
      proto nahradit oficiálními ze SDK, README + označit `zapnout-telemetrii.ps1` za zastaralý. Na PTU ověřit:
      kde je volba, kam se ukládá vygenerované heslo (složka USER?), jestli LIVE 4.x hlavičku ignoruje.
      Do `user.cfg` sami nezapisovat (slib „do hry nezasahujeme“). Nová pole: tracked_contract, crime_stat,
      player_name (neukládat), game state. TriggerGameAction je teď oficiální s vypínačem – dál nestavět.
      Celé API 5.0.4 prošlé 18. 12. – co dává našim bodům:
      - `game.state` (menu / načítání / ve hře) + `game_mode` („SC_Default“) + `menu_open` -> pauza sezení bez Game.logu.
      - `actor.state.location`: hierarchie (systém -> planeta -> měsíc -> místo, id + název) + jurisdikce + armistice
        -> cestovní deník, názvy TDD terminálů. **Souřadnice X/Y/Z v API nejsou** (ani vektor rychlosti).
      - `vehicle.quantum_travel`: stav, cíl, `eta_seconds`, `remaining_distance_m` -> délka skoků.
      - `vehicle.state.name` / `class_name` -> jakou lodí letím (expedice, refuel, cestovní deník).
      - `operator_mode` (MINING / SALVAGE / SCANNING / QUANTUM…) -> čas reálně strávený těžbou v expedici.
      - `tracked_contract`: id, název, zadavatel, splněné / celkem cílů, `ends_at` – jen SLEDOVANÝ kontrakt
        a **bez odměny** -> pomůže párování, výplatu dál z logu.
      - `crime_stat`, `vitals`, palivo (H 0–1, QT volitelné), štíty, zdraví lodi.
      - `game.debug` (jen se zapnutým Debug Info): shard id / název, ping, FPS serveru -> Issue Reporter.
      - Události pořád jen spawn / smrt / sedadlo / downed / respawn – **žádné kills**, NPC dál z logu.
      - **Počítadlo smrtí (Karlův nápad 18. 12.):** DEAD + RESPAWN z API jako druhý zdroj vedle Game.logu
        (`Class(body_`, 68/68). Na LIVE 4.x DEAD 27. 11. nepřišel -> na 5.0 ověřit, jestli chodí. Smrt = DEAD, nebo
        RESPAWN bez předchozího DEAD (záloha); duplicity s logem hlídá stávající 60 s okno. Log zůstává hlavní,
        API drží počítadlo, kdyby 5.0 změnila formát logu. Bonus: čas od smrti do respawnu.
- [ ] **Telemetrie na PTU nenaběhla** (2026-11-26): `PTU\user.cfg` má `server.game.telemetry.enabled = 1`, log ukazuje
      `[User CFG] server.game.telemetry.enabled=true` i `GRPC_CLIENT_SERVER_ENABLED=true`, ale `No Star Engine services started`
      a port 2942 neposlouchal (zatím jen menu/tvorba postavy). Ověřit po spawnu; v logu hledat registraci služby a 127.0.0.1:2942.
      Další pokus: proměnná `SERVER_GAME_TELEMETRY_ENABLED=true` (název nalezen v exe).
      Podle komunity (Reddit, zprostředkovaně přes ChatGPT, neověřeno) služba na PTU přestala fungovat ~24. 11. a hráči
      čekají na opětovné zapnutí -> nejspíš vypnuto ze strany CIG, ne chyba u nás. Zkusit znovu s dalším PTU buildem
      (aktuální 13284307).
      2026-11-27 ověřeno: LIVE registruje službu už v menu (~8 s po startu, `Services configured: 1`), PTU na stejném
      místě `No services configured` -> pokus jen do menu stačí. Seznam služeb přichází z ConfigService od CIG;
      `grpc.server.enabled.services` v user.cfg hra nebere (není mezi Startup Settings), `grpc.client.server.enabled`
      a `server.game.telemetry.enabled` přijme, ale nepomůže. `SERVER_GAME_TELEMETRY_ENABLED` = totéž co cvar.
      Jiný port/výstup to není. Dál nezkoušet, jen čekat na nový build / zapnutí od CIG.
- [ ] Projet PTU Game.log – mají řádky nákupů, prodejů, TDD a kontraktů stejný formát jako v 4.10?
- [ ] Ověřit skutečné hodnoty telemetrie 5.0: jednotky rychlosti, chování rychlosti během kvantového skoku, podrobnost názvů míst.
- [ ] **Cestovní deník:** navštívená místa (hierarchie polohy), kvantové skoky (cíl + délka z `remaining_distance_m`),
      podsvětelný let (součet rychlost × čas, mimo kvantový skok), souhrny za sezení, propojení s TDD (trasa, zisk/km).
      Měření na LIVE 4.10 (2026-11-28, Andromeda Area18 -> Lyria): rychlost je v m/s a sedí (SCM 190, zrychlení
      ~50 m/s²); při změně referenčního rámce (výstup z atmosféry, začátek úseku skoku) skočí na 0. **Během kvantového
      skoku je oříznutá na 1000 m/s** a vodík neubývá -> vzdálenost skoku z LIVE nejde. `quantum_fuel` je vždy 0,
      `hydrogen_fuel` = podíl nádrže 0–1 (objem neznámý). Skoky v Game.log: `Local Route Guard - Server Rerouted
      ... FinalStop=N` (úseky) a `Quantum Drive Arrived - Arrived at Final Destination`.
      -> Rozhodnuto: vzdálenost / skoky / spotřebu řešit až s funkčním API 5.0, ne z polovičních dat na LIVE.
      Navíc pak: čas v lodi / pěšky / v EVA (`actor.state.locomotion`), spotřeba vodíku v % nádrže.
      Nápad 18. 12. (Karel): výběr cíle QT z deníku / oblíbených bez mobiGlasu a mapy – API 5.0.4 to neumí (akce
      bez parametrů). Kdyby CIG přidal akci typu „nastav cíl QT“ (místa mají stálé `LocationName.id`) nebo oblíbené
      v mobiGlasu, deník by sloužil jako seznam oblíbených. Volba hráče, ne automatizace. Zatím čekat, co přijde
      od komunity (StarDeck), případně podpořit návrh na Spectru.
- [ ] Automatické pojmenování TDD terminálů podle polohy.
- [ ] Ceník lodí / součástek pro cíle: Game.log nabídku obchodu nezapisuje (ověřeno v Astro Armada 28. 11. 2026,
      jen „OnGainedAuthority“), ceny jen u nákupu / pronájmu. Externí služby (UEX) zatím ne – podívat se, co přinese 5.0.
- [ ] Případně: sledovaný kontrakt z telemetrie (přesnější než párování z logu), stav hry (menu/načítání/ve hře).
- [ ] **Kalkulačka těžby (Prospector)** – hlavy + moduly + vhodné horniny, data z `Data.p4k` (`Game2.dcb`, parser
      ověřen sondou 13. 12. 2026). Stavět až po vydání 5.0 LIVE (těžba se může přebalancovat). Ukazovat i rozsah
      výkonu hlavy (min. throttle: Helix S1 20 % = 780, Hofstede / Arbor 5 %). Nejen Prospector – i MOLE (Karel
      od 17. 12. těží s MOLE, ~1,5× výkonnější než Prospector) a další těžební lodě.
- [ ] **Kalkulačka zbraní lodí (zjednodušená, nápad 18. 12. 2026)**: loď -> hardpointy (velikost) -> zbraně, které
      pasují -> DPS, alfa, dostřel, rychlost střely; součet za loď (např. Taurus + Atrion). Data z `Game2.dcb` přes
      `dcb.py` (jako katalog blueprintů), nic externího. Bez napájení / tepla à la Erkul (CIG mění každý patch,
      údržba se nevyplatí). Samostatná stránka „Vybavení“ (spolu s těžební kalkulačkou), ne přestavba aplikace.
      Až po vydání 5.0 LIVE.
      Načtení z lodi (Karlův nápad 18. 12.): API 5.0 dává `vehicle.state.class_name` (která loď) a `weapons.weapons[]`
      s `name` (zobrazovaný název zbraně, napájení, připravenost, skupina) -> tlačítko „Načíst z lodi“ předvyplní
      loď + zbraně (název -> záznam v Game2.dcb přes klíče z global.ini), ruční úprava zůstane. Jen zbraně sedadla,
      ve kterém sedíš (věže zvlášť). Komponenty (štíty, chladiče, elektrárna, QT) ani těžební hlavy / moduly API
      nedává – na 5.0 ověřit, jestli se těžební laser v režimu MINING neobjeví ve `weapons`.
- [ ] **Výnos expedice (aUEC/h)**: prodej rafinované rudy přichází hodiny po expedici a přímá vazba v logu není
      (jen nepřímá: surovina + čas po dokončení zakázky). Podívat se, jestli 5.0 nepřinese něco pro párování;
      jinak ruční přiřazení prodeje k expedici. Měřítkem pak aUEC/h po odečtení poplatků a claimů, ne SCU/h.
- Pozn.: telemetrie 5.0 posílá i jméno hráče – neukládat.

## Sdílení s ostatními (2026-11-28: zájem z Discordu → instalátor + GitHub)
- [x] Rozdělit cesty: soubory aplikace (web, gen, výchozí commodities.json) jen pro čtení vs. uživatelská data
      (DB, edge-profile, tray.log, cache) v `%LOCALAPPDATA%\SC Telemetry\`; při běhu ze zdrojáků nechat `data/` vedle kódu.
      Pod PyInstallerem brát prostředky ze `sys._MEIPASS`. Týká se: app.py (ROOT, --db), tray.py (LOG, edge-profile), ledger.py (commodities.json).
- [x] Záložní otevření ve výchozím prohlížeči, když se Edge nenajde.
- [x] `requirements.txt` + skript, který sestaví ZIP bez složky `data/` (žádná osobní data v balíčku).
- [ ] ZIP verze: `nainstalovat.ps1` (venv, knihovny, telemetrie, autostart); vyžaduje Python 3.12+.
- [x] Instalátor: PyInstaller + Inno Setup (autostart, env proměnná `GRPC_CLIENT_SERVER_ENABLED`, zástupce, odinstalace).
      Počítat s varováním SmartScreen (nepodepsané) a možnými falešnými poplachy antiviru.
- [x] Přepínání jazyka UI (CZ/EN, 0.10.0). Anglická hlášení: Contract Accepted / Complete a „A Call to Arms“ ověřené.
- [ ] Ověřit anglický tvar odměny za kill (Call to Arms) a selhání / zrušení kontraktu – zatím obecné „N aUEC“.
- [ ] Aktualizace z aplikace (až bude víc instalací – zatím nehrotit):
      kontrola GitHub Releases (i prerelease) při startu + 1× denně -> pruh na stránce + položka v menu ikony;
      na klik stáhnout instalátor, ověřit SHA-256 (asset `digest` z API), spustit `/SILENT /SUPPRESSMSGBOXES`
      (CloseApplications=force, UsePreviousTasks, [Run] znovu spustí aplikaci). Jen v nainstalované verzi (FROZEN).
      Přepínač „Kontrolovat aktualizace“ (výchozí zapnuto) + v README poctivě: jediné spojení ven, GitHub vidí IP.
      Test: zastavit dev aplikaci (port 8765), nainstalovat starší verzi, vydat novější, aktualizovat, uklidit.
- [x] Licence MIT a upozornění „fanouškovský projekt, bez vazby na CIG“.
- [x] Publikováno na GitHub (theseuscz-cmyk/sc-telemetry – zdrojáky + instalátor ke stažení).

## Odloženo na neurčito
- Sestřely lodí z Game.log: `<Vehicle Destroyed> ... level [0] -> [2] ... killer '<hráč>'` (1 řádek na loď,
  stále v logu 11/2026). Připisuje se jen poslední zásah (z věže cizí lodi se dorazem počítá střelci), asistence
  v logu nejsou. Log obsahuje i cizí sestřely v okolí (parta, náhodní hráči, NPC) -> brát jen vlastní jméno.
- Tlačítka pro ovládání dveří / skupin zbraní přes TriggerGameAction (5.0).
