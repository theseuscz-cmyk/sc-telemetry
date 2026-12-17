# ToDo

## Další verze
- [ ] Další úpravy rozvržení podle Karlova návrhu (tři čísla nahoru? záložky?).
- [ ] Zakázka rafinace bez otevření obchodu rafinérie se v logu neliší od terminálu ASOP (oba jen
      `OnRequestFetchVehicles`) -> 14. 12. se zařadila jako ASOP. Při příští rafinaci najít rozlišující řádek.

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
- [ ] Automatické pojmenování TDD terminálů podle polohy.
- [ ] Ceník lodí / součástek pro cíle: Game.log nabídku obchodu nezapisuje (ověřeno v Astro Armada 28. 11. 2026,
      jen „OnGainedAuthority“), ceny jen u nákupu / pronájmu. Externí služby (UEX) zatím ne – podívat se, co přinese 5.0.
- [ ] Případně: sledovaný kontrakt z telemetrie (přesnější než párování z logu), stav hry (menu/načítání/ve hře).
- [ ] **Kalkulačka těžby (Prospector)** – hlavy + moduly + vhodné horniny, data z `Data.p4k` (`Game2.dcb`, parser
      ověřen sondou 13. 12. 2026). Stavět až po vydání 5.0 LIVE (těžba se může přebalancovat). Ukazovat i rozsah
      výkonu hlavy (min. throttle: Helix S1 20 % = 780, Hofstede / Arbor 5 %).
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
