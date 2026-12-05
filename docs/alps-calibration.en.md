# ALPS sensor calibration

🇬🇧 English | [🇷🇺 Русский](alps-calibration.md)

[← Back to the table of contents](../README.en.md)

`calibrate_alps.sh` is a wizard that calibrates the ALPS load cells against a known weight:
Klipper itself computes and stores `counts_per_gram` (sensitivity) and `reference_tare_counts`
(zero) for each sensor. It is needed in two cases: showing the weight in the sensors card of
Fluidd/KlipperScreen (before calibration it reads -273.2 — see [docs/autopa.md](autopa.en.md),
"ALPS readings") and meaningful grams in the `[load_cell_probe]` `trigger_force`. The command
requires a running Moonraker and Klipper in the `ready` state; during a print it refuses to run —
`SAVE_CONFIG` restarts Klipper. The wizard never moves any axis: the load is applied by a human.

    ./calibrate_alps.sh                     # all sensors in order, asks for the method
    ./calibrate_alps.sh --load-cell alps_t1 --method bench --grams 1200
    ./calibrate_alps.sh --dry-run           # plan only: which sensors are found

Menu item: "Themes & services → ALPS sensor calibration" (visible when `printer.cfg` has
`[mcu alps]`; the status column shows how many sensors are calibrated).

## How much load is needed

Klipper accepts a measurement only if the load changed the reading by at least **1 % of the
sensor range**: for the ALPS (ADS131M02, gain 128) that is **≥ ~610 g**. Less — the error
"Tare and Calibration readings are less than 1% different". The target load is **~1000 g**
(700–1500 works): more risks crushing the hotend, less is rejected by Klipper. The command
bounds are 50…25000 g.

Two warnings in Klipper's replies are **normal** for the ALPS, not errors:

- "tare value is more than 2% away from 0" — the sensor zero is offset by ~4 % (mounting);
- "capacity is more than 25Kg" — at 138 counts/gram the saturation headroom is ~±60 kg,
  the gain is already at maximum.

If after calibration `counts_per_gram` is far from the typical ~138 — the weight or the scale
reading was wrong; the wizard offers to repeat.

## Method 1: assembled printer (kitchen scales on the bed)

You need kitchen scales up to 5 kg with 1 g resolution and a rigid plate on the pan (so the
nozzle does not slip between the prongs). The nozzle must be clean, cold or below 140 °C.

1. The wizard tares the sensor (`TARE`) — nothing must press on the nozzle or block at this moment.
2. Put the scales on the bed, the plate on the pan, the nozzle above the plate centre.
3. Lower the bed onto the nozzle: big steps (~1 mm), then 0.1–0.2 mm near contact. On the VOSTOK
   the bed moves in Z; from the console, checking the direction with 1 mm first (in the stock
   config `DISTANCE>0` moves the bed down, minus moves it up):
   `FORCE_MOVE STEPPER='stepper motor_z' DISTANCE=-0.2 VELOCITY=1`
   You can also turn the screws by hand with the motors off (`M84`). Afterwards restore the bed
   (`G28 Z`).
4. Bring the scale reading to ~1000 g and enter **the scale reading** in grams — the wizard runs
   `CALIBRATE GRAMS=…`.
5. Sign check: with the load still applied the wizard reads `force_g`. Pressing the nozzle onto
   the scales must give a **positive** weight; if it is negative, add the sensor section to
   `printer.cfg` ("User settings", after the include) with `sensor_orientation: inverted`:

       [load_cell alps_t0]
       sensor_orientation: inverted

6. Remove the load and repeat for the second toolhead (the wizard walks the sensors in order).
7. `SAVE_CONFIG`: Klipper writes `counts_per_gram` and `reference_tare_counts` into the `#*#`
   block of **printer.cfg** and restarts. Do not put them into the `#*#` block of
   alps_display.cfg — SAVE_CONFIG refuses a parameter already set in an included file (that is
   why they are commented out in the installer template).

## Method 2: bench (a known weight on the heater block)

No mechanics or bed needed. Weigh the load in advance (700–1500 g, e.g. a ~1000 g water bottle).

1. The wizard tares the sensor — the load must be off.
2. Put or hang the load on the hotend's **heater block**: the sensor sits between the heatsink and
   the block, so any force through the block (or the nozzle) loads it. The load must touch the
   block only; the block wiring hangs freely, not resting on the load.
3. Enter the weight of the load — the wizard runs `CALIBRATE GRAMS=…`.
4. Sign check: on the bench the load pulls the block **down**, so `force_g` must be
   **negative** (when probing, the bed pushes the nozzle up and the sign becomes positive). If
   the bench weight is positive — as in step 5 above, `sensor_orientation: inverted`.

## IDEX: two toolheads

The `alps_t0` (left, T0) and `alps_t1` (right, T1) sensors are calibrated one by one, each with
its own load on its own block/nozzle. The sensor order comes from `printer.cfg`;
`--load-cell alps_t1` calibrates only the right one.

## AutoPA

AutoPA (see [docs/autopa.md](autopa.en.md)) computes force from **raw ADC counts**
(`load_cell/dump_force`), which are not affected by the calibration constants or
`sensor_orientation` — its math does not change from this calibration. But its sensor is the
**last tared one** (`LOAD_CELL_TARE`/`LOAD_CELL_CALIBRATE` switch it): after the wizard it is
the sensor calibrated last. The wizard's summary shows who is active (`load_cell_name`) and the
switch command: before `AUTOPA_SWEEP` for a specific toolhead run

    LOAD_CELL_TARE LOAD_CELL=alps_t0    # left (T0)
    LOAD_CELL_TARE LOAD_CELL=alps_t1    # right (T1)

The wizard writes nothing into the AutoPA files (profiles, captures) and never calls its commands.

## After calibration

- The frontends show the weight in grams instead of -273.2 ("Alps T0 25.3°C" = 25.3 g; the "°C"
  label is hard-coded in the frontends).
- The sensor zero drifts with temperature and cable drag: before measuring (bed mesh, probing,
  AutoPA) run `ALPS_TARE` (zeroes both sensors) — it does not change `counts_per_gram`.
- `--skip-save` keeps the calibration in memory only: after a Klipper restart the values revert.
- Recalibrating simply overwrites the values (a new `SAVE_CONFIG`).

Klipper command reference: `klipper/docs/Load_Cell.md`, `docs/G-Codes.md` (the
`load_cell_probe` section).
