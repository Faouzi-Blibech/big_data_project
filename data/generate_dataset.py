"""Generate a synthetic smart meter dataset for the SmartGrid Analytics project.

Output:
  data/smartgrid.csv        Meter_ID,Region,Date,Hour,Consumption_kWh (one row per meter per hour)
  data/meters_profiles.csv  Meter_ID,Region,Profile (the hidden profile, used to check K-Means later)

Usage:
  python data/generate_dataset.py
"""

import csv
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
NUM_METERS = 200
START_DATE = date(2026, 11, 1)
NUM_DAYS = 30
REGIONS = ["Tunis", "Sfax", "Sousse", "Bizerte", "Gabes"]

# Hidden household profiles: (share of meters, base kWh per hour, noise std as a fraction)
PROFILES = {
    "low": (0.40, 0.6, 0.25),
    "medium": (0.40, 1.8, 0.30),
    "high": (0.20, 4.5, 0.35),
}

# Daily usage curve: multiplier per hour (night low, morning peak at 08:00, evening peak 19:00-21:00)
HOUR_CURVE = [
    0.45, 0.40, 0.40, 0.40, 0.45, 0.60,  # 00-05
    0.90, 1.20, 1.35, 1.00, 0.85, 0.85,  # 06-11
    0.95, 0.95, 0.85, 0.80, 0.85, 1.05,  # 12-17
    1.30, 1.60, 1.65, 1.50, 1.10, 0.70,  # 18-23
]
WEEKEND_FACTOR = 1.15
ANOMALY_RATE = 0.005  # share of readings replaced by a spike
ANOMALY_RANGE = (10.0, 15.0)

OUT_DIR = Path(__file__).resolve().parent


def assign_profiles(rng):
    names = list(PROFILES)
    weights = [PROFILES[n][0] for n in names]
    meters = []
    for i in range(1, NUM_METERS + 1):
        meters.append({
            "id": f"M{i:03d}",
            "region": rng.choice(REGIONS),
            "profile": rng.choices(names, weights)[0],
        })
    return meters


def reading(rng, profile, hour, weekend):
    _, base, noise = PROFILES[profile]
    if rng.random() < ANOMALY_RATE:
        return rng.uniform(*ANOMALY_RANGE)
    value = base * HOUR_CURVE[hour] * (WEEKEND_FACTOR if weekend else 1.0)
    value *= 1.0 + rng.gauss(0.0, noise)
    return max(value, 0.05)


def main():
    rng = random.Random(SEED)
    meters = assign_profiles(rng)

    with open(OUT_DIR / "meters_profiles.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Meter_ID", "Region", "Profile"])
        for m in meters:
            w.writerow([m["id"], m["region"], m["profile"]])

    rows = 0
    with open(OUT_DIR / "smartgrid.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Meter_ID", "Region", "Date", "Hour", "Consumption_kWh"])
        for d in range(NUM_DAYS):
            day = START_DATE + timedelta(days=d)
            weekend = day.weekday() >= 5
            for hour in range(24):
                for m in meters:
                    kwh = reading(rng, m["profile"], hour, weekend)
                    w.writerow([m["id"], m["region"], day.isoformat(), f"{hour:02d}:00", f"{kwh:.2f}"])
                    rows += 1

    print(f"Wrote {rows} readings for {NUM_METERS} meters to {OUT_DIR / 'smartgrid.csv'}")


if __name__ == "__main__":
    main()
