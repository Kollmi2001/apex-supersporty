# Apex Supersporty

Semestrální projekt do předmětu Webové aplikace. Český web půjčovny sportovních vozů s katalogem, registrací, žádostmi o rezervaci a správou vozidel, rezervací a účtů. Specifikace a návrhové diagramy jsou v [PDF](docs/Specifikace_pujcovny_supersportu.pdf).

## Spuštění

Vyžaduje Python 3.11 nebo novější. Příkazy spusťte v kořenovém adresáři projektu.

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py seed
.\.venv\Scripts\python.exe manage.py admin admin@example.cz
.\.venv\Scripts\python.exe -m uvicorn app:app --reload
```

**Linux nebo macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python manage.py seed
.venv/bin/python manage.py admin admin@example.cz
.venv/bin/python -m uvicorn app:app --reload
```

Otevřete [localhost:8000](http://127.0.0.1:8000). Příkaz `seed` přidá tři ukázková vozidla. Příkaz `admin` vytvoří administrátora a vyžádá si heslo v terminálu. Heslo se nevypisuje a nedává se do příkazové řádky. Běžné účty vznikají přes registraci. Administrátor jim na stránce **Uživatelé** může přidělit správcovskou roli.

## Ukázka k obhajobě

1. Jako host otevřete katalog a detail vozu. Zaregistrujte dva zákazníky a každého přihlaste v samostatném profilu prohlížeče nebo postupně.
2. Oba zákazníci podají žádost o stejné aktivní vozidlo a překrývající se termín. Uvidí stav **Čeká na vyřízení** a cenu uloženou při podání.
3. Přihlaste se jako administrátor. V části **Rezervace** schvalte první žádost. Systém odmítne schválit druhou, kterou můžete zamítnout s důvodem. Zákazník uvidí rozhodnutí ve svém účtu.
4. V části **Vozidla** upravte cenu nebo vyřaďte vůz z nabídky. Schválené rezervace zůstanou v evidenci s původní cenou.
5. U další čekající žádosti předveďte zrušení vlastníkem. V části **Uživatelé** ukažte změnu role a okamžitou aktualizaci oprávnění při následujícím požadavku.

## Principy implementace

| Soubor | Odpovědnost |
| --- | --- |
| `app.py` | HTTP směrování, validace formulářů, oprávnění a vykreslování šablon |
| `db.py` | Schéma SQLite, cizí klíče, indexy a správa transakcí |
| `reservations.py` | Kontrola intervalů, dostupnosti a přechodů stavů |
| `security.py` | Argon2id, tokeny relací a CSRF |
| `templates/` a `static/` | Serverově vykreslované UI, responzivní rozložení a průběžný výpočet ceny |
| `manage.py` | Inicializace, ukázkové vozy a vytvoření prvního správce |
| `tests/test_app.py` | Integrační testy HTTP formulářů a pravidel |

Rezervace používá polouzavřený interval **[datum převzetí, datum vrácení)**. Vůz s rezervací 12.–14. prosince má účtované dva dny a další rezervace může začít 14. prosince. Schvalování a kontrola kolize běží v téže transakci `BEGIN IMMEDIATE`. Překrývající se čekající žádosti jsou povolené. Schválená rezervace už termín blokuje. Celkovou cenu určuje denní sazba uložená při podání žádosti.

Aplikace podle zadání řeší dostupnost vozu a schvalování. Platba, kauce, smlouva a předání vozu probíhají mimo aplikaci. Ukázkové ceny slouží k demonstraci. Zdroje a licence fotografií jsou v [samostatném souboru](static/fotografie.txt) i v patičce webu.

## Testy

Po aktivaci virtuálního prostředí nebo se stejnou cestou k Pythonu jako výše spusťte:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Testy zakládají vlastní dočasný soubor SQLite. Ověřují registraci, relace, role, vlastnictví rezervace, kontrolu termínů, zrušení, zamítnutí, souběžné schválení, přepočet ceny a správu účtů i aut.

## Provoz na serveru

Pro běžné školní nasazení spusťte jednu instanci Uvicornu na lokální adrese za reverzní proxy s HTTPS. V Linuxu nastavte proměnné prostředí a trvalý adresář, do kterého má proces právo zapisovat:

```bash
export SUPERSPORTY_DB=/srv/apex-data/supersporty.sqlite3
export SUPERSPORTY_SECURE_COOKIES=1
.venv/bin/python manage.py seed
.venv/bin/python manage.py admin admin@example.cz
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Stejná cesta k databázi musí platit pro příkazy `manage.py` i pro běžící aplikaci. Proxy nasměrujte na `127.0.0.1:8000`. Port 8000 je určený pro spojení z proxy. Databáze je oddělená od Gitu. U běžící SQLite použijte pro zálohování mechanismus SQLite backup nebo zálohujte po zastavení procesu. Nasazení na konkrétní server závisí na jeho konfiguraci a dostupných právech.

## Nahrání na Git server

Archiv obsahuje zdrojové soubory v adresáři `apex-supersporty/` a samostatný soubor `apex-supersporty.bundle` s historií Gitu. Pro založení pracovní kopie přejděte do adresáře s rozbaleným souborem `.bundle` a spusťte:

```bash
git clone apex-supersporty.bundle apex-git
cd apex-git
git remote set-url origin <adresa-tveho-repozitare>
git push -u origin main
```

Příkaz `git push` předpokládá prázdný cílový repozitář a přístup k zápisu. U existujícího repozitáře nejprve ověřte jeho obsah a cílovou větev.
