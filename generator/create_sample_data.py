import argparse
import getpass
import json
import os
import sys
from datetime import UTC, datetime

import requests

from generator.generator import TIMEOUT, GeneratorError, history_timestamps, problem_detail, send_measurement, sine_value

GAMES = [
    {"name": "Deadlock", "color": "#1f77b4", "icon": "circle", "low": 90000, "high": 195000},
    {"name": "Bongo Cat", "color": "#ff7f0e", "icon": "square", "low": 150000, "high": 205000},
    {"name": "Team Fortress 2", "color": "#2ca02c", "icon": "triangle", "low": 60000, "high": 120000},
]


def call(session, method, url, expected, **kwargs):
    try:
        response = session.request(method, url, timeout=TIMEOUT, allow_redirects=False, **kwargs)
    except requests.RequestException as error:
        raise GeneratorError(f"Brak odpowiedzi z {url}.") from error
    if response.status_code != expected:
        raise GeneratorError(f"{method} {url}: {problem_detail(response)}")
    return response.json()


def create_sample_data(api_url, username, password, keys_file):
    api = f"{api_url.rstrip('/')}/api"
    session = requests.Session()
    login = call(session, "POST", f"{api}/auth/login", 200, json={"username": username, "password": password})
    session.headers["Authorization"] = f"Bearer {login['accessToken']}"

    existing = {series["name"] for series in call(session, "GET", f"{api}/series", 200)}
    if existing & {game["name"] for game in GAMES}:
        raise GeneratorError("Serie przykładowe już istnieją, niczego nie dodano.")

    keys = {}
    for game in GAMES:
        body = {"name": game["name"], "minValue": 0, "maxValue": 500000, "color": game["color"], "icon": game["icon"], "unit": "graczy"}
        series = call(session, "POST", f"{api}/series", 201, json=body)
        sensor = call(session, "POST", f"{api}/sensors", 201, json={"name": f"Licznik {game['name']}", "seriesId": series["id"]})
        keys[game["name"]] = sensor["apiKey"]
    with open(os.open(keys_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(keys, file, indent=2)
    print(f"Klucze czujników zapisano w {keys_file}.")

    timestamps = history_timestamps(48, 3600, datetime.now(UTC))
    for game in GAMES:
        for timestamp in timestamps:
            value = round(sine_value(game["low"], game["high"], timestamp))
            send_measurement(api_url, keys[game["name"]], value, timestamp)
        print(f"{game['name']}: wysłano {len(timestamps)} wyników.")


def main():
    parser = argparse.ArgumentParser(description="Tworzy przykładowe serie i czujniki oraz wysyła symulowaną historię.")
    parser.add_argument("--api-url", default=os.environ.get("API_URL", "http://localhost:8000"))
    parser.add_argument("--username", default="admin")
    parser.add_argument("--keys-file", default="sensor_keys.json")
    args = parser.parse_args()
    if os.path.exists(args.keys_file):
        sys.exit(f"Plik {args.keys_file} już istnieje. Podaj inny przez --keys-file.")
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Hasło administratora: ")
    try:
        create_sample_data(args.api_url, args.username, password, args.keys_file)
    except GeneratorError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
