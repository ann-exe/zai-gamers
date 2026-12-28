# Generator danych

Program wysyła wyniki do API jako czujnik. Klucz czujnika podaje się w zmiennej `SENSOR_API_KEY` (albo przez `--api-key`), a adres w `API_URL` (albo przez `--api-url`).

```bash
export API_URL=http://localhost:8000
export SENSOR_API_KEY=klucz-czujnika
```

## Tryby

```bash
# 48 wyników z przeszłości co godzinę
python generator/generator.py history --source sine --min 1000 --max 5000

# symulowany wynik co 5 minut
python generator/generator.py live --source sine --min 1000 --max 5000

# szybki test wysyłania: całkowicie losowy wynik co 10 sekund
python generator/generator.py live --source random --min 1000 --max 5000 --interval 10

# prawdziwa liczba graczy Team Fortress 2 co 5 minut
python generator/generator.py live --source steam --app-id 440
```

Tryb `live` działa do momentu zatrzymania skrótem Ctrl+C w terminalu albo wysłania liczby wyników podanej w `--count`.

Identyfikatory gier: Deadlock 1422450, Bongo Cat 3419430, Team Fortress 2 440. Wszystkie opcje: `python generator/generator.py --help`.

Aby zobaczyć odrzucenie wyniku, podaj wartości spoza przedziału serii, np. `--min 900000 --max 900000 --count 1`.

## Dane przykładowe

```bash
python -m generator.create_sample_data --api-url http://localhost:8000
```

Skrypt pyta o hasło administratora, tworzy trzy serie z czujnikami i wysyła po 48 wyników. Klucze czujników zapisuje lokalnie w pliku `sensor_keys.json`, pomijanym przez Git.

## Źródło danych

Dane historyczne są symulowane. Bieżąca liczba graczy pochodzi z publicznego Steam Web API i może być niedokładna. Aplikacja powstała na potrzeby zajęć i nie jest powiązana z Valve.
