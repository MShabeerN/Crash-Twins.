# Data

Everything here is public. It was downloaded on December 26, 2026 with `python -m crashtwins download`.

| File | Rows | What it holds | Used for |
|---|---|---|---|
| `crashes.csv` | 20,116 | Every reported Stafford crash, January 2017 to September 30, 2026 | Everything |
| `traffic_volume` | 2,579 | Cars per day, and the shape of each road | The road map, risk, twins |
| `speed_limits.csv` | 6,605 | Posted speed limits | Risk, twins |
| `curves` | 6,559 | How sharp and long each curve is | Risk, twins |
| `rural_road_risk.csv` | 485 | The state's own list of risky two-lane rural stretches | Skipping fixes the state already built or funded |
| `weather_hourly.csv` | 85,014 | Hourly readings at Stafford Regional Airport | The rain effect |
| `alcohol_licenses.csv` | 499 | Stafford license records, including tobacco, one-day and expired ones | Background only (see below) |

## Where it came from

- Crashes: [Full_Crash](https://services.arcgis.com/p5v98VHDX9Atv3l7/ArcGIS/rest/services/Full_Crash/FeatureServer/0)
- Traffic: [VDOT_Bidirectional_Traffic_Volume](https://services.arcgis.com/p5v98VHDX9Atv3l7/ArcGIS/rest/services/VDOT_Bidirectional_Traffic_Volume/FeatureServer/0)
- Speed limits: [SpeedLimit_Sep26_gdb](https://services.arcgis.com/p5v98VHDX9Atv3l7/arcgis/rest/services/SpeedLimit_Sep26_gdb/FeatureServer/0)
- Curves: [Horizontal_Curve_Dataset_ODU](https://services.arcgis.com/p5v98VHDX9Atv3l7/ArcGIS/rest/services/Horizontal_Curve_Dataset_ODU/FeatureServer)
- Rural roads: [Two_Lane_Rural_Road_Prioritized_Segments](https://services.arcgis.com/p5v98VHDX9Atv3l7/arcgis/rest/services/Two_Lane_Rural_Road_Prioritized_Segments/FeatureServer/0)
- Licenses: [Virginia ABC license search](https://www.abc.virginia.gov/licenses/find-a-license/search-tool)
- Weather: [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/request/download.phtml?network=VA_ASOS), station RMN

## Good to know

- Owners' names, phone numbers and staff emails were removed.
- The airport's rain gauge was broken for most of 2017, so rain results start in 2018.
- Alcohol licenses are not in the risk score. Off the interstate, alcohol or drugs were involved in 4.5% of crashes within a quarter mile of a place serving liquor and 7.5% elsewhere, so closeness to a bar does not mark a risky road.
- Arrests were left out on purpose. They show where police look, not where risk is.
