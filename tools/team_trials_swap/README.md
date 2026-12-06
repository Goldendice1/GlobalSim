# Team Trials Swap Tester

This local browser tool compares one of your Team Trials runners with up to 10
replacement builds across new race seeds. It uses the GlobalSim Rust engine and
keeps the tool's code and course mapping under `tools/team_trials_swap/` so it
does not modify the upstream simulator implementation.

## Run

From the repository root, with Python 3 and Rust/Cargo installed:

```powershell
python -m tools.team_trials_swap.app
```

Open the printed `http://127.0.0.1:8765` address. The first run builds the
release engine if it is not already present. Stop the server with Ctrl+C.
`TEAM_TRIALS_PORT` can be set to use a different local port.

## GitHub Pages test site

The GitHub Pages version runs the same Python experiment logic in Pyodide and
the Rust simulator in WebAssembly, entirely in the browser. The Pages workflow
builds the WASM module and publishes the required simulator data and course
geometry alongside the page. Once the workflow is merged to `main` and Pages
is configured to deploy with GitHub Actions, the site is available at
`https://goldendice1.github.io/GlobalSim/`.

The first folder import downloads the pinned Pyodide runtime from jsDelivr;
match files and replacement builds are not sent to that CDN or to a server.
The page requires an internet connection to load the runtime, simulator assets,
and character portraits. Portrait requests to UmamusumeDB reveal the outfit IDs
being displayed; match files and build JSON are not sent.

The server binds only to `127.0.0.1`. Imported match and build files are read
in the browser, sent to that local server for the duration of a run, and are
not uploaded to a remote service. Character portraits are loaded from
UmamusumeDB, which receives the outfit IDs requested by the browser.

## Input files

Choose a folder of exported Team Trials match JSON files. Each match must have
`race_start_params_array` and `race_result_array` with five races. The newest
file is selected from the timestamp in `TT-YYYYMMDD_HHMMSS_*.json` names (or
file modification times when no timestamp is present) and supplies the
15-runner roster. A selected runner is matched in reverse chronological order;
search stops at the first match file where that runner is absent.

Upload one or more replacement JSON files, up to 10. Each file must contain an
object with the following fields (additional fields are ignored):

```json
{
  "outfitId": 100101,
  "starCount": 4,
  "uniqueLv": 5,
  "speed": 1500,
  "stamina": 1100,
  "power": 1300,
  "guts": 900,
  "wisdom": 1200,
  "strategy": "Senkou",
  "distanceAptitude": "A",
  "surfaceAptitude": "A",
  "strategyAptitude": "A",
  "mood": 0,
  "skills": [
    { "skillId": "200011", "level": 1, "isUnique": false }
  ]
}
```

Stats must be between 1 and 3000. Strategies are `Nige`, `Senkou`, `Sasi`,
`Oikomi`, or `Oonige`; aptitudes are `S` through `G`; mood is between -2 and
2. Skills may be IDs or objects with `skillId`, optional `level` (1-10), and
optional `isUnique`. `starCount` is 1-5 and `uniqueLv` is 1-6. Unique and
inherited-unique skill IDs are inferred from the game's ID prefixes when
`isUnique` is omitted.

## Sampling and results

The requested sample count is allocated across all matching history files as
evenly as possible. Every file gets at least one sample, so the actual count
can exceed the request when there are more matching files than requested
samples. Each sample has new seeds for all five races. The original lineup is
simulated for all five races; each replacement is simulated in the selected
runner's race with the same seed, leaving all other runners unchanged.

Results report means, medians, and the mean of the top 5% of samples for total
Team Trials points, category points, and the selected runner's points. The
mean unmultiplied base score is reported for all three owned runners in the
selected category to help identify the runner who should receive the ace
bonus. The seed base can be set to reproduce the same sequence of samples.

## Scoring and course coverage

Scores are modeled, not official game totals. The model includes finish
placement, recognized skill activations, strong start, style-lead phases,
dark-horse, rushing penalties, the highest-base-score ace bonus, and the
all-three-in-top-five and clean-sweep awards. It excludes standard-time,
winning-margin, support, opponent-rating, and consecutive-win bonuses.
The audited v70 skill table is preferred; missing skill definitions are filled
from the bundled legacy table so older or newer recorded builds can still run.
GlobalSim's stadium telemetry is not a complete official Team Trials scorer;
see the notice in the app before interpreting results.

## Character names and portraits

The local `character_data.json` lookup maps Global racer and outfit IDs to
English names using the public character metadata from
[UmamusumeDB](https://github.com/shiyuzi-ship-it/umamusumedb), which credits
GameTora as its data source. Portraits are loaded on demand from UmamusumeDB;
the images are Cygames property. The lookup is a small snapshot and may need
updating as new Global outfits are released.

Team Trials exports also include recorded match totals, per-team and per-runner
score components, and consecutive-win metadata. Those values describe the
original race seeds; the comparison generates new seeds and therefore
simulates all five races for each sample instead of carrying over the other
four recorded race scores.

Race-instance IDs are mapped to GlobalSim course IDs in
`race_instance_courses.json`. Unknown IDs are reported rather than guessed;
add or correct mappings there only when the corresponding course is known.
