# ESP32 + DHT22 (3-pin) room sensor

`farmroute_esp32/farmroute_esp32.ino` posts the DHT22 reading to `POST /sensors/reading` under pool id `room`.
Every plan compute uses the latest `room` reading from the last 5 minutes as the plan's "Current temperature"
(shown with the previous plan's value). With no recent reading it falls back to the simulated feed.

Wiring: module `+` -> 3V3, `OUT` -> GPIO4, `-` -> GND. Power the board over USB-C.

1. Edit WIFI_SSID, WIFI_PASS, API_HOST (laptop LAN IP) and, if the backend has ADMIN_TOKEN set, ADMIN_TOKEN in the sketch.
2. Run the backend with `uvicorn main:app --host 0.0.0.0 --port 8000` and allow port 8000 through the firewall.
3. Upload, open Serial Monitor at 115200; expect `HTTP 200`. Then click Compute plan.

Optional: `pool 4:2` in the Serial Monitor sends per-vehicle readings for the Map tab's Live sensors panel instead.


## Per-vehicle sensors (cold-chain watch)

Besides the room node, each vehicle can carry its own sensor. Post to `POST /sensors/reading` with `pool_id` set to
`<plan_id>:<vehicle_id>` (for example `1:3` for vehicle 3 in plan 1; the Cold chain page shows the exact id). The backend checks
that vehicle against the safe-temperature limit of the crops on board (`backend/coldchain.py`) as each reading arrives, and a
vehicle that stops reporting is flagged as *temperature unknown* within about five minutes of the next scan.

No hardware to hand? `python hardware/simulate_vehicle_sensor.py --plan 1 --vehicle 3 --mode hot` (or `normal`, `silent`,
`fault`) plays the vehicle's sensor. Pass `--admin-token` if the backend has `ADMIN_TOKEN` set, the same as the sketch's `ADMIN_TOKEN`.
