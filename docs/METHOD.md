# How it works

## 1. Roads

`roads.py` cuts every road in the state's traffic file into stretches of up to half a mile. Each crash goes to the nearest stretch of the road named in its report. If that road isn't within 0.15 miles, it goes to any road within 0.06 miles. 99.5% of crashes were placed, including 820 of 824 serious ones.

## 2. Risk

`model.py` averages two models. Each predicts serious crashes per mile per year.

1. **A count formula** (negative binomial regression). Easy to read, and steady with few crashes.
2. **Boosted trees** (scikit-learn). They can pick up combinations, such as a sharp curve on a fast road.

Both use traffic, speed limit, curves, road type, and the past record of the stretch and of roads within 0.75 miles. The record counts all, serious, injury, impaired, night, run-off-road and intersection crashes.

- **The tested model** learned how 2017 to 2020 led to 2021 to 2023. It was then given 2017 to 2023 and predicted 2024 to 2026.
- **The final model** on the map uses the same recipe, trained on how 2017 to 2023 led to 2024 to 2026. Its forecasts are for crashes that haven't happened yet, so it can't be tested until they do.

## 3. Hours

`hours.py` splits the week into 24 weekday and 24 weekend hours. Each stretch starts with the pattern of similar roads and is adjusted by crashes within 0.75 miles. This works for all crashes but not for serious ones, so the hour view on the map shows crashes of any kind.

It shows when crashes happen, not the risk to one driver. Few cars are out at 2 AM, so a low count then does not mean a low chance per car.

## 4. Reasons

`reasons.py` gives a reason only if that kind of crash is at least 1.3 times as common as on similar roads, after pulling small numbers toward the average. A stretch needs 8 crashes of its own. With fewer, the map uses roads within 0.75 miles and says so.

Each kind was then checked on 2024 to 2026 crashes. **Alcohol or drugs**, **crossing the center line** and **night crashes** didn't reliably stay on the same roads, so they are never given as a reason. Alcohol does follow the clock, so the map shows it by hour.

## 5. Twins

`twins.py` finds the most similar road that has had a serious crash, using only traffic, speed, curves and road type. A twin explains a risk. It is not a prediction, and it did not beat traffic at finding later crashes on its own.

## 6. Fixes

Each fix matches a reason and links to its source. Rumble strips are suggested only where the state's list confirms a two-lane rural road, and never where the state has already built or funded them.

## Limits

- Traffic counts, speed limits and curves are today's values, not those of 2017. Small-road traffic is often an estimate.
- 253 later serious crashes is a small test. Differences of a few points can be luck.
- The checks of which reasons and which hour view to keep used 2024 to 2026 crashes. Those parts still need a check on newer data. While building, an error in how nearby roads were compared was fixed and the reasons were tested again.
- The speed limit is missing on some roads, where the usual limit for that road type is used instead.
- Minor crashes that nobody reported are missing, and drug use is undercounted.
- Hartwood High, opened in 2026, isn't in the school filter because its exact location wasn't confirmed.
- These are links, not proof of cause.

## Research behind it

- Severe crashes look random by place but share consistent causes, so past spots alone can miss the riskiest roads: [Federal Highway Administration](https://highways.dot.gov/safety/data-analysis-tools/systemic/why-systemic-approach)
- Fixes and their tested effects: [Proven Safety Countermeasures](https://highways.dot.gov/safety/proven-safety-countermeasures)
- Bars and night crashes, 50 California cities: [study](https://pmc.ncbi.nlm.nih.gov/articles/PMC5984166)
- Why arrest data misleads: [Lum and Isaac, To Predict and Serve?](https://academic.oup.com/jrssig/article/13/5/14/7029190)
- School locations: U.S. Geological Survey place names and Wikipedia
