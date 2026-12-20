# Tools

Scripts outside the integration. Home Assistant never loads them; HACS does
not install them.

## battery_compare.py

Compares PowerPilot's battery decisions with what the battery really did
(for example the battery's own AI while PowerPilot plans in Shadow), for a
month or any period, from PowerPilot's day log.

It needs Python 3.10 or newer and nothing else. Run it from a copy of this
repository (it uses `custom_components/powerpilot/planner.py`):

```
python3 tools/battery_compare.py /config/.storage/powerpilot.days \
    --month 2026-11 --capacity 24 --charge-kw 12 --discharge-kw 12 --min-soc 10 \
    --out battery-report
```

- The day log file is `powerpilot.days` in Home Assistant's `.storage`
  folder (`powerpilot.<entry id>.days` before v0.86.0). A copy works just
  as well.
- Without `--month`, `--from` / `--to` give the period; without either it
  takes the last 30 days. `--from` also takes a clock time
  (`--from 2026-12-02T09:00`), e.g. when the battery's AI took over.
- `--capacity`, `--charge-kw`, `--discharge-kw` and `--min-soc` are the
  battery's; left out, they are estimated from the log (the report says so).
- `--strategy` (`self_use` default, `balanced`, `profit`) is used for the
  hindsight plan; pick `profit` if the battery sells to the grid.
- `--wear-cost` is the hindsight plan's cost per kWh the battery sells
  (default PowerPilot's 0.10); give the value PowerPilot runs with, e.g. `0`.
- Hours whose battery energy contradicts the level change (the level moved
  at least 1 kWh and the meters' figure is far from it) are left out and
  listed in the report.
- `--lang en` for an English HTML page.

PowerPilot's figure is worked out hour by hour: each hour its hour-start
decision is carried out from the real battery's level at the start of the
hour (the level it was made on) and set against what the battery did in
the same hour, energy stored more or less counted at the period's median
price. Its saving is the battery's plus those gains; it has no cost or end
level of its own. The old replay of the decisions on one simulated battery
over the whole period is kept as `powerpilot_period` (rough: its level
drifts from the real one, e.g. it drains when the real battery was kept
full).

Hours from day logs of v0.102.0 on carry their quarters' prices and
energy and are compared per quarter: the real battery by its meters,
PowerPilot's hour decision split over the quarters the way PowerPilot does
it, hindsight planned one quarter at a time. Older hours are costed at the
hour's price for all three (the report says how much the real quarter
prices gave in them).

It writes `report.html` (to look at), `report.json` (every hour and figure)
and `report.md` (the findings with their definitions, for a reader who will
improve the planner). PowerPilot's decisions only exist for hours the
battery was in Shadow; other hours are marked unknown and replayed as the
battery really did.
