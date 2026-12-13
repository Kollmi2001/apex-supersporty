<!-- Návod ke spuštění Apex Supersporty, sdílení přes Cloudflare a nahrání změn na GitHub. -->
# Apex Supersporty

## 1. Spusť web

V PowerShellu otevřeném ve složce `apex-supersporty` spusť:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app
```

Otevři [místní web](http://127.0.0.1:8000) a nech PowerShell běžet.

Po aktualizaci můžeš jednorázově doplnit ukázková auta:

```powershell
.\.venv\Scripts\python.exe manage.py seed
```

Příkaz doplní jen chybějící vozy podle značky a modelu.

## 2. Veřejný odkaz přes Cloudflare

Pro veřejnou ukázku spusť Uvicorn s databází ukázky. Pokud chceš doplnit auta i do ní, po nastavení cesty spusť `manage.py seed`. Pokud už Uvicorn běží, zastav ho přes `Ctrl+C` a ve stejném okně zadej:

```powershell
$env:SUPERSPORTY_DB = Join-Path (Get-Location) 'data\ukazka.sqlite3'
.\.venv\Scripts\python.exe -m uvicorn app:app
```

V druhém PowerShellu spusť:

```powershell
Set-Location "C:\Users\peter\Desktop\PROJEKT WEB\cloudflare"
.\cloudflared-windows-amd64.exe tunnel --url http://127.0.0.1:8000
```

Veřejnou adresu `.trycloudflare.com` najdeš ve výpisu. Sdílení ukončíš přes `Ctrl+C` v okně s tunelem. Pro místní spuštění s běžnou databází použij nový PowerShell.

## 3. Nahraj všechny změny na GitHub

V PowerShellu otevřeném ve složce `apex-supersporty` spusť:

```powershell
git status --short
git add -A
git diff --cached --stat
```

Pokud seznam obsahuje soubory, které chceš nahrát, pokračuj:

```powershell
git commit -m "Popis změn"
git push
```
