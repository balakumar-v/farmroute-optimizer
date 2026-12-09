#!/usr/bin/env python3
"""Pretend to be one vehicle's temperature sensor, for a demo or a test without the ESP32.

  python hardware/simulate_vehicle_sensor.py --plan 1 --vehicle 3 --mode normal
  python hardware/simulate_vehicle_sensor.py --plan 1 --vehicle 3 --mode hot --temp 17
  python hardware/simulate_vehicle_sensor.py --plan 1 --vehicle 3 --mode fault     # an impossible value
  python hardware/simulate_vehicle_sensor.py --plan 1 --vehicle 3 --mode silent    # sends a few readings, then stops

Posts to POST /sensors/reading with pool_id "<plan>:<vehicle>", the id the cold-chain watch looks for (backend/coldchain.py).
`silent` is the failure to show: after the last reading nothing arrives, and about five minutes later (on the next scan, or when
the Cold chain page refreshes) the vehicle shows as "temperature unknown" and an incident opens. If the backend has ADMIN_TOKEN
set, pass this vehicle's device key with --sensor-key (its SENSOR_KEYS entry for "<plan>:<vehicle>"; the ESP32 sketch sends its
key the same way). --admin-token still works for the operator, but a real device should never hold the admin token.
"""
import argparse
import sys
import time

import httpx

MODES = {"normal": 6.0, "hot": 17.0, "fault": 150.0, "silent": 6.0}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--plan", type=int, required=True, help="the published plan's id")
    ap.add_argument("--vehicle", type=int, required=True, help="the vehicle's id in that plan")
    ap.add_argument("--mode", choices=sorted(MODES), default="normal")
    ap.add_argument("--temp", type=float, help="temperature to send (default depends on the mode)")
    ap.add_argument("--count", type=int, default=5, help="how many readings to send")
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between readings")
    ap.add_argument("--sensor-key", default="", help="this vehicle's key from the backend's SENSOR_KEYS")
    ap.add_argument("--admin-token", default="", help="the backend's ADMIN_TOKEN (operator use; prefer --sensor-key)")
    a = ap.parse_args()
    temp = MODES[a.mode] if a.temp is None else a.temp
    bearer = a.sensor_key or a.admin_token
    headers = {"Authorization": f"Bearer {bearer}"} if bearer else {}
    with httpx.Client(base_url=a.api.rstrip("/"), timeout=15, headers=headers) as c:
        for i in range(a.count):
            body = {"pool_id": f"{a.plan}:{a.vehicle}", "temperature": temp + (0.1 * (i % 3) if a.mode != "fault" else 0), "humidity": 55.0,
                    "timestamp": time.time() % 100000}
            r = c.post("/sensors/reading", json=body)
            print(f"{i + 1}/{a.count} sent {body['temperature']:.1f} C -> HTTP {r.status_code}")
            if r.status_code >= 300:
                print(r.text, file=sys.stderr)
                return 1
            if i + 1 < a.count:
                time.sleep(a.interval)
    if a.mode == "silent":
        print("Now stopped. Within about five minutes this vehicle should show as 'temperature unknown' on the Cold chain page.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
