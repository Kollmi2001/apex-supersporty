"""Obsahuje devět ukázkových vozů a doplňuje chybějící položky podle značky a modelu."""

DEMO_CARS = [
    ("Ferrari", "488 Spider", "Otevřený supersport s osmiválcem a dvouspojkovou převodovkou.",
     "/static/cars/ferrari.webp", 27900),
    ("Lamborghini", "Huracán EVO", "Atmosférický desetiválec a výrazný design kupé.",
     "/static/cars/huracan.webp", 34900),
    ("Porsche", "911 GT3", "Silniční sportovní vůz s atmosférickým šestiválcem a podvozkem naladěným na okruh.",
     "/static/cars/gt3.webp", 18900),
    ("McLaren", "720S", "Lehký britský supersport s osmiválcem a dvěma turbodmychadly.",
     "/static/cars/mclaren.webp", 36900),
    ("Audi", "R8 V10 plus", "Kupé s atmosférickým desetiválcem a pohonem všech kol.",
     "/static/cars/audi.webp", 22900),
    ("Chevrolet", "Corvette Stingray", "Americké kupé generace C8 s osmiválcem za sedadly.",
     "/static/cars/corvette.webp", 19900),
    ("BMW", "M4 Competition", "Sportovní kupé s přeplňovaným řadovým šestiválcem.",
     "/static/cars/bmw.webp", 14900),
    ("Nissan", "GT-R", "Japonské kupé generace R35 s pohonem všech kol.",
     "/static/cars/nissan.webp", 17900),
    ("Toyota", "GR Supra", "Sportovní kupé s třílitrovým řadovým šestiválcem.",
     "/static/cars/supra.webp", 11900),
]


def seed_cars(conn):
    # Doplň jen chybějící vozy, aby seed nepřepsal úpravy správce.
    conn.executemany(
        """INSERT INTO cars (brand, model, description, photo_url, daily_price)
           SELECT ?, ?, ?, ?, ?
           WHERE NOT EXISTS (SELECT 1 FROM cars WHERE brand=? AND model=?)""",
        [(*car, *car[:2]) for car in DEMO_CARS],
    )
