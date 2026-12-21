# SC Telemetry – aUEC bilance

🇬🇧 [English](README.md) · 🇨🇿 Česky

> Fanouškovský projekt, bez vazby na Cloud Imperium Games. Star Citizen® je ochranná známka Cloud Imperium
> Rights LLC. Aplikace jen čte data, která hra sama nabízí na tvém počítači – nic neposílá ven a do hry nezasahuje.
> Na internet se připojí jen na tvoje kliknutí „Zkontrolovat aktualizace“ (dotaz na GitHub, jestli je nová verze).

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/dashboard-light.jpg">
  <img alt="SC Telemetry – přehled zůstatku, sekcí, sezení, cíle a pronájmů lodí" src="docs/live.gif">
</picture>

## Instalace

1. Stáhni `SC-Telemetry-Setup-<verze>.exe` z [Releases](../../releases) a spusť ho.
   Windows může ukázat „Systém Windows ochránil váš počítač“ (instalátor není podepsaný) →
   **Další informace → Přesto spustit**. Práva správce nejsou potřeba.
2. Podle chuti zaškrtni spouštění s Windows.
3. *(Jen hra 4.x: nech zaškrtnutou proměnnou GRPC_CLIENT_SERVER_ENABLED a úplně restartuj RSI Launcher.)*
4. **Od verze hry 5.0:** ve hře otevři **Menu možností (Options) → Comms, FOIP, VR & Head Tracking**, sjeď úplně
   dolů a přepni **Game Telemetry** na **Ano** (**Local Services Access** nech na *Local Only*, **Game Telemetry
   Actions** na *Ne*; **Game Telemetry Debug Info** na *Ano* přidá do reportů chyb ping a FPS serveru). Pak klikni
   na tlačítko u **Game Telemetry Passphrase** – hra vygeneruje heslo (nové kdykoli přes **Regenerate**).
   Aplikace si heslo načte sama z profilu hry; kdyby ne, ukáže žlutý pruh, kam ho zkopírovat. Heslo zůstává jen
   v tvém počítači, není to heslo k účtu RSI – neukazuj ho na screenech a streamu.
5. Spusť hru. Ikona v liště zezelená. Graf otevřeš klikem na ikonu; máš-li druhý monitor, otevře se na něm
   sám při startu hry (s jedním monitorem ne, aby nevyskočil přes hru).

> ℹ️ Aplikace stojí na **oficiální Telemetry API** hry (od 5.0, [dokumentace CIG](https://developers.robertsspaceindustries.com/sc/sdk/5.0.0/telemetry/)).
> CIG nezaručuje zpětnou kompatibilitu mezi verzemi hry, a na **PTU** může být API vypnuté. Bez telemetrie
> se nezapisuje zůstatek, a tím ani bilance, sekce a TDD přehled; nasbíraná historie zůstává k prohlížení.
> Aplikace to pozná a ukáže „hra běží, ale telemetrie je nedostupná“ (a u chybějícího hesla i co s tím).

- Hra může být česky i anglicky. Přijetí a dokončení kontraktu je ověřené v obou jazycích; anglický tvar
  odměny za kill (Volání do zbraně / Call to Arms) zatím ověřený není.
- Aplikace je česky i anglicky (přepínač CZ/EN na stránce nebo v menu ikony v liště).
- Nasbíraná data jsou v `%LOCALAPPDATA%\SC Telemetry`. Aktualizace na ně nesahá; při prvním spuštění nové
  verze se databáze sama zazálohuje do podsložky `zalohy` (drží se poslední 3). Odinstalace se zeptá, jestli
  data smazat – výchozí odpověď je Ne.

## Pro koho to je

SC Telemetry dělám především pro sebe a podle toho, co potřebuji při vlastním hraní.
Sdílím to proto, že to může být užitečné i někomu dalšímu. Nápady a hlášení chyb jsou
vítané ([Issues](../../issues) nebo Discord), chyby se budu snažit opravit, ale nové funkce podle ohlasů
nejsou zaručené – přibudou, když je budu chtít sám nebo když mi dají smysl.

Kdo si to chce upravit podle sebe, může vzít zdrojáky – licence [MIT](LICENSE) to dovoluje
(postup níže v části *Spuštění ze zdrojáků* a *Sestavení instalátoru*). Výjimkou jsou složky `proto/` a `gen/`:
oficiální schéma od RSI pod jejich licencí (viz *Soubory*).

---

Lokální aplikace, která čte telemetrii Star Citizen (gRPC `127.0.0.1:2942`, služba
`sc.game.telemetry.v1.GameTelemetryService`), ukládá změny zůstatku aUEC do SQLite
a na `http://localhost:8765` ukazuje:

- aktuální zůstatek, bilanci za poslední hodinu a za aktuální / poslední herní sezení,
- graf zůstatku v čase (jen doba, kdy hra běžela – pauzy mezi sezeními se stáhnou do přerušované čáry), bilanci po hodinách, po herních sezeních (včetně aUEC/h) a **podle sekcí**,
- posledních 10 změn,
- **cíl** (na co šetříš): kolik zbývá a odhad času při tempu poslední hodiny / sezení / 3 sezení,
- **pronájmy lodí**: odpočet do konce pronájmu (z logu, i zdarma z IAE; jde zadat i ručně),
- **rafinérie**: zaplacenou zakázku nabídne k odpočtu (dobu opíšeš z terminálu), po dokončení upozorní prohlížeč,
- **expedice**: stopky s pojmenovanými fázemi (těžba, převoz, rafinérie…), start hned nebo až po povolení
  k odletu z hangáru, na konci SCU → SCU/h; zakázky rafinace se do fází vloží samy,
- **blueprinty** (`/blueprinty`): všechny získané blueprinty z logu (i ze starších záloh logu), zbroj jako
  mřížka sada × díl, zbytek podle typu předmětu ze hry (lodní zbraně, součástky, těžba…), k nim vlastní poznámky;
  co v logu není (starší, smazané logy), doplníš ručně nebo zaškrtáním v katalogu všech blueprintů ze hry;
  **recepty** ke každému blueprintu (sloty, suroviny v SCU, minimální kvalita, co kvalita suroviny mění na
  výsledku, čas výroby) a **plán výroby**, který sečte potřebné suroviny. Po patchi si aplikace katalog i recepty
  přečte znovu z tvých souborů hry; recept jde i ručně upravit,
- **reporty chyb** (`/reporty`): ve hře zmáčkni **Pause** – aplikace pípne a uloží, co se kolem té chvíle dělo:
  výřez Game.log (5 min před, 30 s po) s nahrazeným jménem postavy, GEID a účtem, shrnutí (build, shard,
  notifikace hry, chyby, odpojení) a časovou osu z telemetrie (místo, loď, kvantový skok, sledovaný kontrakt,
  události; se zapnutým *Game Telemetry Debug Info* i ping a FPS serveru) a k tomu **snímek** obrazovky se hrou
  při stisku a tvoje herní screenshoty (PrintScreen) z okna 10 min před až 15 min po – zaškrtneš, které přiložit
  (výchozí nezaškrtnuto: na snímku bývá jméno nebo chat). To většinou stačí na **Contribute** k existujícímu issue.
  Pro nové issue rozbalíš formulář ve stejném pořadí jako Issue Council (kategorie, title, kroky, co se stalo, co
  se mělo stát, workaround, závažnost) s počítadly znaků a zkopíruješ ho pole po poli. Nic se nikam neodesílá – report odešleš sám. Zkratku jde na stránce změnit,
- **suroviny** (`/suroviny`): tvoje poznámky, kde co najdeš.

Karty, které zrovna nic nedělají (cíl, pronájmy, rafinérie, expedice), se sbalí do tlačítek.

Běží na pozadí s ikonou v liště (`tray.py`). Jakmile se hra připojí, otevře graf na vedlejším monitoru – jen pokud nějaký je; s jedním monitorem
se otevírá jen klikem na ikonu (běžné okno, ne přes celou obrazovku).

## Jak se počítá bilance

- **Herní sezení** = od připojení ke hře do odpojení. Opětovné připojení do 15 min (pád hry) pokračuje ve stejném sezení.
- **Synchronizace**: první hodnota po připojení jen srovná zůstatek (např. když jsi hrál bez aplikace), do bilance se nepočítá.
- **Wipe**: spadne-li zůstatek na ≤ 25 000 aUEC o víc než 50 000, stránka se zeptá „Byl to wipe?“.
  Ano = nepočítá se do bilance, Ne = počítá se jako výdaj. Do potvrzení se nepočítá.
- **LIVE / PTU / …** se pozná podle složky běžícího `StarCitizen.exe`; každé prostředí má vlastní historii.
- Nová hodnota se uloží, až vydrží aspoň 2 s (ochrana proti krátkým chybným údajům ze hry).
- Hodnota `uec_balance = 0` se ignoruje (menu, načítání).

## Původ transakcí (sekce)

Aplikace průběžně čte `Game.log` prostředí, ve kterém běží hra, a každou změnu zůstatku spáruje:

- **fakticky z logu** (stejná částka v okně pár sekund): TDD (nákup/prodej komodit), Vozidla (dealeři,
  pronájmy), Nákupy v obchodech (vč. jídla), Prodej v obchodech, Odměny; výplata kontraktu = první příjem
  do 5 min po „KONTRAKT DOKONČEN“,
- **odvozeně podle času** (částka v logu není): palivo / protiopatření na plošině, terminál ASOP
  (claim / rafinace / pojistka), prodej rafinérii (Těžba / rafinérie),
- ostatní zůstane **Nezařazené** – na stránce jde každou transakci ručně zařadit a popsat (✎).

Komodity a TDD terminály jsou v logu jen jako ID – kliknutím na ně je pojmenuješ a jméno se zapamatuje.

## TDD přehled (`/tdd`, odkaz nahoře na hlavní stránce)

- **Suroviny**: nakoupeno / prodáno SCU, průměrné ceny, marže, zisk. Názvy komodit z `assets\commodities.json`
  (Star Citizen Wiki API, podle GUID z logu).
- **Obchodní cesty**: nákup → prodej stejné suroviny (FIFO), klidně i po týdnech (sklad). Prodej bez záznamu
  o nákupu = „bez nákupu“ (těžba, rafinérie, sběr) – celá tržba je zisk. aUEC/h jen u cest do 12 h.
- **Nevyprodaný náklad** čeká, dokud se neprodá. Ztracený náklad (smrt, sestřelení) ručně **odepiš** – jeho cena
  se započte jako ztráta a s dalšími prodeji se už nepáruje. Odpis jde vrátit.
- **Trasy** (odkud → kam) a **vývoj ceny** vybrané suroviny.
- Terminály jsou v logu jen jako ID, které se mění se serverem – pojmenuješ je kliknutím (našeptává dřívější názvy).

## Styl hry

Default + až 8 vlastních stylů (název a barva; výchozí jsou Profit a For Fun). Přidávají se tlačítkem +
na stránce, pravé tlačítko na stylu = upravit / smazat. Přepíná se na stránce nebo z menu ikony v liště
a platí od okamžiku přepnutí. Graf zůstatku je podle něj podbarvený (Default bez barvy); úseky smazaného
stylu zešednou, data zůstanou. Styly jsou v datové složce v `styly.json`.

Prahy jsou na začátku `app.py` (`WIPE_MAX`, `WIPE_MIN_DROP`, `SESSION_MERGE_S`, `DEBOUNCE_S`).

## Spuštění ze zdrojáků (vývoj)

0. Python 3.12+: `python -m venv .venv` a `.venv\Scripts\pip install -r requirements.txt`.
   Data se pak ukládají do `data\` vedle kódu (ne do `%LOCALAPPDATA%`).
1. Jednou: `nainstalovat-autostart.ps1` (pravý klik → Spustit v PowerShellu). Přidá aplikaci do spuštění
   s Windows, zapne telemetrii pro RSI Launcher (proměnná z doby 4.x) a aplikaci spustí. Pak restartuj RSI Launcher.
   Od 5.0 je navíc potřeba zapnout telemetrii a zadat heslo ve hře (viz Instalace, bod 4).
2. Hotovo – stačí zapnout hru. Ruční spuštění bez lišty: `start.bat`.

Test bez hry: `start.bat --mock` (falešná data, ukládá se zvlášť do `data\mock.sqlite`).

## Soubory

- `app.py` – sběr z gRPC + webový server
- `tray.py` – ikona v liště, okno na vedlejším monitoru
- `logwatch.py` – čtení Game.log, `ledger.py` – párování a sekce
- `web/index.html` – stránka s grafy, `web/tdd.html` – TDD přehled, `web/blueprints.html`, `web/resources.html`,
  `web/reports.html` – reporty chyb
- `reporter.py` – reporty chyb (výřez logu, anonymizace, shrnutí, časová osa z telemetrie), `hotkey.py` – zkratka
- `gamedata.py` – obnova katalogu a receptů z Data.p4k po patchi (`data/hra_data/`), ruční úpravy receptů
- `mock_server.py` – falešná hra pro testování
- `proto/` – oficiální schéma telemetrie z [Star Citizen SDK](https://github.com/cig-oss/starcitizen-sdk)
  (`sc-5.0.4`, beze změn), `gen/` – z něj vygenerovaný kód. **Tyto dvě složky nejsou pod MIT**, ale pod licencí
  RSI ([proto/LICENSE-RSI.txt](proto/LICENSE-RSI.txt), [proto/NOTICE-RSI.txt](proto/NOTICE-RSI.txt)).
- `dump_proto.py` – vytažení schématu z exe (kontrola, že SDK sedí na danou verzi hry)
- `paths.py` – kde jsou soubory aplikace a kde uživatelská data
- `assets/commodities.json` – názvy komodit (Star Citizen Wiki API)
- `assets/item_types.json` – typ předmětu podle názvu (kategorie blueprintů) a katalog všech vyrobitelných blueprintů,
  `assets/recipes.json` – recepty; obojí z `global.ini` a `Game2.dcb` hry přes `item_types.py` (`dcb.py` = čtečka
  `Game2.dcb`). Nainstalovaná aplikace si je po patchi obnoví sama.
- `data/auec.sqlite` – nasbíraná data (jen při běhu ze zdrojáků; nikdy se necommituje ani nebalí)

## Sestavení instalátoru

Potřeba: `.venv` s `requirements.txt` + `pip install pyinstaller`, [Inno Setup 6](https://jrsoftware.org/isinfo.php).
Verze je v souboru `VERSION`.

```
powershell -ExecutionPolicy Bypass -File build.ps1    # -> dist\SC-Telemetry-Setup-<verze>.exe
```

## Po patchi hry

API se mezi verzemi hry může změnit (CIG vydává SDK ke každé verzi). Aplikace to hlídá sama:

- **Telemetrie:** po připojení hry vytáhne schéma ze spuštěného `StarCitizen.exe` (≈1 s, výsledek se pamatuje
  v datové složce (`schema_check.json`), znovu se počítá jen po patchi) a u každého používaného údaje porovná číslo pole a typ.
  Přejmenovaný údaj funguje dál (jen informace). Chybějící nebo změněný údaj vypne **jen tu funkci**, která na něm
  stojí – nápovědu tankování/protiopatření, případně zápis zůstatku (aby se do historie nedostaly nesmysly).
- **Game.log:** pro každý zdroj (nákupy, vozidla, prodej, TDD, pojistka, kontrakty, odměny) počítá, kolik řádků
  se objevilo a kolik se jich podařilo přečíst. Když se formát změní, ukáže varování – zůstatek se počítá dál, jen
  změny z toho zdroje skončí v Nezařazených. Ukázka nepřečteného řádku se zapíše do `tray.log` v datové složce.
- Varování se ukazují jako žlutý pruh na stránce a v tooltipu ikony; podrobnosti po najetí myší na stav připojení.

Kategorie, katalog a recepty blueprintů (z `global.ini` a `Game2.dcb` hry, ~15 s) si aplikace po patchi obnoví sama
(když hra neběží; nebo tlačítkem na stránce Blueprinty). Do `assets/` pro vydání je přegeneruješ takhle:

```
.venv\Scripts\python item_types.py "C:\Program Files\Roberts Space Industries\StarCitizen\LIVE\Data.p4k"
```

Když něco nesedí, vezmi `.proto` z odpovídajícího vydání [SDK](https://github.com/cig-oss/starcitizen-sdk/releases)
(`crates/sc-telemetry-proto/proto/`) a přegeneruj `gen/`. Bez SDK jde schéma vytáhnout i ze hry:

```
.venv\Scripts\python dump_proto.py "C:\Program Files\Roberts Space Industries\StarCitizen\LIVE\Bin64\StarCitizen.exe" proto
.venv\Scripts\python -m grpc_tools.protoc -I proto --python_out=gen --grpc_python_out=gen proto/sc/game/telemetry/v1/api.proto proto/sc/game/telemetry/v1/types.proto
```

## Od stejného autora

🧠 **[NeuronIdle: AI Tycoon](https://neuronidle.com/?utm_source=sc-telemetry&utm_medium=github&utm_campaign=cross-promo)** – idle tycoon, ve kterém trénuješ vlastní AI modely.
Žádné dva nejsou stejné: nastavuj, optimalizuj, experimentuj, prodávej.
Zdarma na [Google Play](https://play.google.com/store/apps/details?id=com.nuroidle&referrer=utm_source%3Dsc-telemetry%26utm_medium%3Dgithub%26utm_campaign%3Dcross-promo).
