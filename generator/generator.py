import argparse
import math
import os
import random
import sys
import time
from datetime import UTC, datetime, timedelta

import requests

STEAM_RANKING_URL = "https://api.steampowered.com/ISteamChartsService/GetGamesByConcurrentPlayers/v1/"
STEAM_PLAYERS_URL = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/"
STEAM_MIN_INTERVAL = 300
TIMEOUT = 30
RETRY_DELAYS = (2, 5, 10)
DAY = 24 * 3600


class GeneratorError(Exception):
    pass


class MeasurementRejected(GeneratorError):
    pass


class TemporaryError(GeneratorError):
    pass


def random_value(minimum, maximum):
    return round(random.uniform(minimum, maximum), 2)


def sine_value(minimum, maximum, timestamp):
    wave = (1 + math.sin(2 * math.pi * timestamp.timestamp() / DAY)) / 2
    noise = random.uniform(-0.05, 0.05)
    position = min(1, max(0, wave + noise))
    return round(minimum + position * (maximum - minimum), 2)


def steam_value(app_id):
    try:
        response = requests.get(STEAM_RANKING_URL, timeout=TIMEOUT)
        response.raise_for_status()
        for game in response.json()["response"]["ranks"]:
            if game["appid"] == app_id:
                return game["concurrent_in_game"]

        response = requests.get(STEAM_PLAYERS_URL, params={"appid": app_id}, timeout=TIMEOUT)
        response.raise_for_status()
        return response.json()["response"]["player_count"]
    except (requests.RequestException, KeyError, ValueError) as error:
        raise TemporaryError(f"Steam nie podał liczby graczy dla gry {app_id}.") from error


def read_value(args, timestamp):
    if args.source == "steam":
        return steam_value(args.app_id)
    if args.source == "sine":
        return sine_value(args.min, args.max, timestamp)
    return random_value(args.min, args.max)


def problem_detail(response):
    try:
        return response.json()["detail"]
    except (ValueError, KeyError, TypeError):
        return f"Serwer odpowiedział kodem {response.status_code}."


def post_with_retry(url, **kwargs):
    attempt = 0
    while True:
        try:
            response = requests.post(url, timeout=TIMEOUT, allow_redirects=False, **kwargs)
            if response.status_code not in (502, 503, 504):
                return response
            reason = f"serwer odpowiedział kodem {response.status_code}"
        except requests.ConnectionError:
            reason = "brak połączenia z serwerem"
        except requests.Timeout as error:
            raise TemporaryError("Serwer nie odpowiedział na czas.") from error
        if attempt == len(RETRY_DELAYS):
            raise TemporaryError(f"Nie udało się wysłać danych: {reason}.")
        delay = RETRY_DELAYS[attempt]
        attempt += 1
        print(f"Ponawiam za {delay} s: {reason}.", file=sys.stderr)
        time.sleep(delay)


def send_measurement(api_url, api_key, value, timestamp):
    response = post_with_retry(
        f"{api_url.rstrip('/')}/api/measurements",
        headers={"X-API-Key": api_key},
        json={"value": value, "timestamp": timestamp.isoformat()},
    )
    if response.status_code == 422:
        raise MeasurementRejected(f"Wynik odrzucony: {problem_detail(response)}")
    if response.status_code == 401:
        raise GeneratorError(f"Brak dostępu: {problem_detail(response)}")
    if response.is_redirect:
        raise GeneratorError(f"Serwer przekierowuje na {response.headers['Location']}. Popraw --api-url.")
    if response.status_code != 201:
        raise GeneratorError(f"Błąd wysyłania: {problem_detail(response)}")


def history_timestamps(count, interval, end):
    return [end - timedelta(seconds=interval * index) for index in reversed(range(count))]


def run_history(args):
    rejected = 0
    for timestamp in history_timestamps(args.count, args.interval, args.end or datetime.now(UTC)):
        value = read_value(args, timestamp)
        try:
            send_measurement(args.api_url, args.api_key, value, timestamp)
            print(f"{timestamp:%Y-%m-%d %H:%M:%S} {value}")
        except MeasurementRejected as error:
            rejected += 1
            print(error, file=sys.stderr)
    print(f"Zapisano: {args.count - rejected}, odrzucono: {rejected}.")


def run_live(args):
    sent = 0
    while True:
        timestamp = datetime.now(UTC)
        try:
            value = read_value(args, timestamp)
            send_measurement(args.api_url, args.api_key, value, timestamp)
            print(f"{timestamp:%Y-%m-%d %H:%M:%S} {value}", flush=True)
        except (MeasurementRejected, TemporaryError) as error:
            print(error, file=sys.stderr)
        sent += 1
        if args.count and sent >= args.count:
            return
        time.sleep(args.interval)


def positive_int(text):
    number = int(text)
    if number <= 0:
        raise ValueError
    return number


def iso_datetime(text):
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        raise ValueError
    return parsed


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Generator wyników czujnika.")
    parser.add_argument("mode", choices=["history", "live"], help="history: wyniki z przeszłości, live: wyniki bieżące")
    parser.add_argument("--api-url", default=os.environ.get("API_URL", "http://localhost:8000"))
    parser.add_argument("--api-key", default=os.environ.get("SENSOR_API_KEY"), help="domyślnie ze zmiennej SENSOR_API_KEY")
    parser.add_argument("--source", choices=["random", "sine", "steam"], default="random")
    parser.add_argument("--min", type=float, default=0)
    parser.add_argument("--max", type=float, default=100)
    parser.add_argument("--app-id", type=positive_int, help="identyfikator gry na Steamie")
    parser.add_argument("--count", type=positive_int, help="liczba wyników (history: domyślnie 48, live: bez limitu)")
    parser.add_argument("--interval", type=positive_int, help="odstęp w sekundach (history: domyślnie 3600, live: 300)")
    parser.add_argument("--end", type=iso_datetime, help="czas ostatniego wyniku z historii, np. 2026-12-28T12:00:00Z")
    args = parser.parse_args(argv)

    if not args.api_key:
        parser.error("Podaj klucz czujnika w zmiennej SENSOR_API_KEY albo przez --api-key.")
    if args.min > args.max:
        parser.error("--min nie może być większe niż --max.")
    if args.mode == "history":
        args.count = args.count or 48
    args.interval = args.interval or (3600 if args.mode == "history" else 300)
    if args.source == "steam":
        if args.mode == "history":
            parser.error("Steam podaje tylko bieżącą liczbę graczy, użyj trybu live.")
        if not args.app_id:
            parser.error("Źródło steam wymaga --app-id.")
        if args.interval < STEAM_MIN_INTERVAL:
            parser.error(f"Dla źródła steam --interval musi wynosić co najmniej {STEAM_MIN_INTERVAL}.")
    return args


def main():
    args = parse_args()
    try:
        if args.mode == "history":
            run_history(args)
        else:
            run_live(args)
    except GeneratorError as error:
        sys.exit(str(error))
    except KeyboardInterrupt:
        print("Zatrzymano.")


if __name__ == "__main__":
    main()
