# Crash Twins

A model and interactive map of where the next serious crash in Stafford County, Virginia is most likely, why, when crashes peak there, and what has been proven to help.

![The map](docs/map.png)

A **serious crash** means someone was killed or severely injured. The model covers 3,241 stretches of road (785 miles), each at most half a mile long.

## Run it

You need Python 3.11 or newer. The data and the trained model are included, so nothing has to be downloaded first.

```
pip install -r requirements.txt
python -m crashtwins map
```

You can also just open `web/index.html`. The street names and satellite photos behind the roads come from the internet; without it, the map still works and draws only the measured roads.

| Command | What it does |
|---|---|
| `python -m crashtwins map` | Opens the map |
| `python -m crashtwins road "Garrisonville" --hour 17 --rain` | Prints one road's risk, reasons, twin and fixes |
| `python -m crashtwins train` | Retrains the model and rebuilds the map (about 1 minute) |
| `python -m crashtwins score` | Rebuilds the map with the saved model |
| `python -m crashtwins test` | Reruns every accuracy test (about 1 minute) |
| `python -m crashtwins download` | Gets fresh data from the state. Delete a file in `data/` first to replace it |
| `python -m pytest` | Checks the code (needs `pip install pytest`) |

## Does it work?

The tested model learned from 2017 to 2023. It was then scored on 253 serious crashes from 2024 to September 2026. This is the share it caught by picking the riskiest 10% of road miles:

| Method | Caught |
|---|---|
| Past serious crashes only | 58% |
| Busiest roads | 69% |
| Counting every past crash | 72% |
| **This model** | **74%** |

It clearly beats using past serious crashes (16 points, likely range 11 to 21). It is **tied** with counting every past crash (2 points, likely range 1 behind to 5 ahead). What a count can't do is explain the road.

| Part | Result on 2024 to 2026 |
|---|---|
| Reasons | 10 of 13 kinds of crash kept happening on the roads flagged for them. For example, flagged roads had 2.4 times the usual share of curve crashes |
| Hours, any crash | Hours the model calls busy had 1.7 times the average crash rate. Hours it calls quiet had 0.4 times |
| Hours, serious crashes | **Failed.** No better than ignoring the clock, so the map doesn't claim it |
| Twins | A small, real match. A road's later mix of crashes was 17.8 points from its twin's and 19.7 from a random similar road's |
| Rain | Crashes per hour are 2.0 times as high in rain, and 2.7 times in heavy rain |

Full numbers are in `outputs/test_results.json`. The method and its limits are in [docs/METHOD.md](docs/METHOD.md).

## What's in here

| Folder | Contents |
|---|---|
| `crashtwins/` | The model: roads, risk, hours, reasons, twins, tests |
| `data/` | All seven public datasets. See [data/README.md](data/README.md) |
| `models/` | The trained model |
| `outputs/` | Every road scored, and the test results |
| `web/` | The interactive map |
| `docs/` | Method, limits and research |
| `tests/` | Automatic checks |

## Please note

- Risk levels compare Stafford roads with each other. "Typical" does not mean safe.
- The fixes worked in other places. An engineer has to check each road first.
- The map shows places, never people. It has no names, homes or arrests.
- Don't use it while driving.

## Credits

Crash, traffic, speed limit, curve and rural road data: Virginia Department of Transportation. Licenses: Virginia Alcoholic Beverage Control Authority. Weather: Iowa Environmental Mesonet. Street map: OpenFreeMap, OpenMapTiles and OpenStreetMap contributors. Satellite photos: U.S. Geological Survey. Map software: MapLibre.

**AI disclosure:** Claude, an AI model made by Anthropic, wrote this code and ran the analysis under the direction of Basheer Noorzad.
