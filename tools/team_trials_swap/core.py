import json
import math
import random
import re
import secrets
from pathlib import Path
from statistics import mean, median


ROOT = Path(__file__).resolve().parents[2]
COURSE_RANGES = json.loads(
    (Path(__file__).parent / "race_instance_courses.json").read_text(encoding="utf-8")
)
COURSES = json.loads((ROOT / "data" / "course_data.json").read_text(encoding="utf-8"))
V70_SKILLS = json.loads((ROOT / "data" / "v70-skill-data.json").read_text(encoding="utf-8"))
SKILLS = dict(V70_SKILLS)
LEGACY_SKILLS = json.loads((ROOT / "data" / "skill_data.json").read_text(encoding="utf-8"))
for _skill_id, _skill in LEGACY_SKILLS.items():
    SKILLS.setdefault(_skill_id, _skill)
SETTINGS = json.loads((ROOT / "examples" / "v77-settings.json").read_text(encoding="utf-8"))

DISTANCE_NAMES = {1: "Sprint", 2: "Mile", 3: "Medium", 4: "Long", 5: "Dirt"}
DISTANCE_FIELDS = {1: "short", 2: "mile", 3: "middle", 4: "long"}
APTITUDES = {1: "G", 2: "F", 3: "E", 4: "D", 5: "C", 6: "B", 7: "A", 8: "S"}
STRATEGIES = {1: "Nige", 2: "Senkou", 3: "Sasi", 4: "Oikomi", 5: "Oonige"}
STRATEGY_FIELDS = {1: "nige", 2: "senko", 3: "sashi", 4: "oikomi", 5: "nige"}
GROUND = {1: "Good", 2: "Yielding", 3: "Soft", 4: "Heavy"}
WEATHER = {1: "Sunny", 2: "Cloudy", 3: "Rainy", 4: "Snowy"}
SEASONS = {1: "Spring", 2: "Summer", 3: "Autumn", 4: "Winter", 5: "Sakura"}
PLACE_POINTS = [10000, 8000, 7000, 6000, 5000, 4000, 4000, 3000, 3000, 2000, 2000, 2000]
UNSUPPORTED_SCORING = [
    "standard-time awards (no complete target-time table is available)",
    "winning-margin awards (GlobalSim output does not retain dense finish-position samples here)",
    "support, opponent-rating, and consecutive-win multipliers",
]


def course_for_instance(race_instance_id):
    try:
        race_id = int(race_instance_id)
    except (TypeError, ValueError):
        return None
    for first, last, course_id in COURSE_RANGES:
        if first <= race_id <= last:
            return course_id
    return None


def _number(value, label, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite")
    if minimum is not None and value < minimum:
        raise ValueError(f"{label} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{label} must be at most {maximum}")
    return value


def _int(value, label, minimum=None, maximum=None):
    result = _number(value, label, minimum, maximum)
    if int(result) != result:
        raise ValueError(f"{label} must be an integer")
    return int(result)


def _race_result(root, round_number):
    for result in root.get("race_result_array", []):
        if int(result.get("round", -1)) == int(round_number):
            return result
    return {}


def _race_category(root, race):
    result = _race_result(root, race.get("round", -1))
    distance_type = int(result.get("distance_type", 0) or 0)
    if distance_type in DISTANCE_NAMES:
        return DISTANCE_NAMES[distance_type], distance_type
    course_id = course_for_instance(race.get("race_instance_id"))
    course = COURSES.get(str(course_id), {})
    if course.get("surface") == 2:
        return "Dirt", 5
    course_type = int(course.get("distanceType", 0) or 0)
    return DISTANCE_NAMES.get(course_type, "Unknown"), course_type


def _owned(horse):
    return int(horse.get("team_id", 0) or 0) == 1


def _horse_identity(horse):
    return (
        int(horse.get("chara_id", 0) or 0),
        int(horse.get("race_dress_id", 0) or 0),
        int(horse.get("team_member_id", 0) or 0),
    )


def _same_selected(horse, selected):
    if not _owned(horse):
        return False
    if int(horse.get("team_member_id", 0) or 0) != selected["teamMemberId"]:
        return False
    chara_id, dress_id, _ = _horse_identity(horse)
    return chara_id == selected["charaId"] and dress_id == selected["raceDressId"]


def _sort_files(files):
    def key(item):
        name = str(item.get("name", ""))
        match = re.search(r"TT-(\d{8})_(\d{6})_(\d+)", name)
        if match:
            return (1, "".join(match.groups()), name)
        return (0, str(item.get("lastModified", 0)).zfill(20), name)

    return sorted(files, key=key, reverse=True)


def _validate_trial_file(item):
    name = str(item.get("name", "race file"))
    data = item.get("data")
    if not isinstance(data, dict):
        raise ValueError(f"{name}: expected a JSON object")
    races = data.get("race_start_params_array")
    results = data.get("race_result_array")
    if not isinstance(races, list) or not isinstance(results, list):
        raise ValueError(f"{name}: missing Team Trials race arrays")
    if not races:
        raise ValueError(f"{name}: contains no races")
    if len(races) != 5:
        raise ValueError(f"{name}: expected five races from one complete Team Trials match")
    return item


def _roster_from_file(item):
    root = item["data"]
    roster = []
    for race in root["race_start_params_array"]:
        category, distance_type = _race_category(root, race)
        race_id = race.get("race_instance_id")
        for horse in race.get("race_horse_data_array", []):
            if not _owned(horse):
                continue
            chara_id, dress_id, member_id = _horse_identity(horse)
            roster.append({
                "runnerKey": f"{category}:{int(race.get('round', 0) or 0)}:{chara_id}:{dress_id}:{member_id}",
                "charaId": chara_id,
                "raceDressId": dress_id,
                "trainedCharaId": int(horse.get("trained_chara_id", 0) or 0),
                "teamMemberId": member_id,
                "category": category,
                "distanceType": distance_type,
                "raceInstanceId": race_id,
                "displayName": f"Chara {chara_id} · outfit {dress_id}",
                "stats": {
                    "speed": horse.get("speed"),
                    "stamina": horse.get("stamina"),
                    "power": horse.get("pow"),
                    "guts": horse.get("guts"),
                    "wisdom": horse.get("wiz"),
                },
                "strategy": STRATEGIES.get(int(horse.get("running_style", 0) or 0), "Unknown"),
                "sourceFile": item["name"],
            })
    roster.sort(key=lambda row: (row["distanceType"], row["teamMemberId"], row["charaId"]))
    return roster


def preview_import(files):
    if not isinstance(files, list) or not files:
        raise ValueError("Choose a folder containing Team Trials JSON files")
    valid = [_validate_trial_file(item) for item in files]
    ordered = _sort_files(valid)
    roster = _roster_from_file(ordered[0])
    if not roster:
        raise ValueError(f"{ordered[0]['name']}: no player-owned horses were found")
    unknown = sorted({
        str(race.get("race_instance_id"))
        for item in ordered
        for race in item["data"]["race_start_params_array"]
        if course_for_instance(race.get("race_instance_id")) is None
    })
    return {
        "files": len(ordered),
        "latestFile": ordered[0]["name"],
        "latestRaces": len(ordered[0]["data"]["race_start_params_array"]),
        "roster": roster,
        "unknownRaceIds": unknown,
    }


def _aptitude_from_game(horse, key):
    value = int(horse.get(key, 0) or 0)
    aptitude = APTITUDES.get(value)
    if aptitude is None:
        raise ValueError(f"Unknown aptitude code {value} in {key}")
    return aptitude


def _skill_rows(horse):
    rows = []
    for skill in horse.get("skill_array", []):
        skill_id = str(skill.get("skill_id", ""))
        if not skill_id:
            continue
        rows.append({
            "skillId": skill_id,
            "level": max(1, int(skill.get("level", 1) or 1)),
            "isUnique": skill_id.startswith(("1", "9")),
        })
    return rows


def _game_horse_to_engine(horse, course, slot_index):
    distance_type = int(course.get("distanceType", 0) or 0)
    distance_key = DISTANCE_FIELDS.get(distance_type)
    if distance_key is None:
        raise ValueError(f"Unsupported course distance type {distance_type}")
    surface_field = "proper_ground_dirt" if int(course.get("surface", 0) or 0) == 2 else "proper_ground_turf"
    strategy_code = int(horse.get("running_style", 0) or 0)
    strategy_key = STRATEGY_FIELDS.get(strategy_code)
    if strategy_key is None:
        raise ValueError(f"Unsupported running style {strategy_code}")
    motivation = int(horse.get("motivation", 3) or 3)
    return {
        "speed": _number(horse.get("speed"), "runner speed", 1),
        "stamina": _number(horse.get("stamina"), "runner stamina", 1),
        "power": _number(horse.get("pow"), "runner power", 1),
        "guts": _number(horse.get("guts"), "runner guts", 1),
        "wisdom": _number(horse.get("wiz"), "runner wisdom", 1),
        "strategy": STRATEGIES[strategy_code],
        "distanceAptitude": _aptitude_from_game(horse, f"proper_distance_{distance_key}"),
        "surfaceAptitude": _aptitude_from_game(horse, surface_field),
        "strategyAptitude": _aptitude_from_game(horse, f"proper_running_style_{strategy_key}"),
        "mood": max(-2, min(2, motivation - 3)),
        "gateIndex": max(0, int(horse.get("frame_order", slot_index + 1) or 1) - 1),
        "popularity": int(horse.get("popularity", 0) or 0),
        "teamRank": int(horse.get("team_rank", 0) or 0),
        "teamId": int(horse.get("team_id", 0) or 0),
        "charaId": int(horse.get("chara_id", 0) or 0),
        "fans": float(horse.get("fan_count", 0) or 0),
        "careerWins": float(horse.get("single_mode_win_count", 0) or 0),
        "skills": _skill_rows(horse),
        "_candidate": {
            "starCount": max(1, min(5, int(horse.get("talent_level", 3) or 3))),
            "uniqueLevel": 1,
        },
    }


def _candidate_to_engine(candidate, slot, course):
    distance_type = int(course.get("distanceType", 0) or 0)
    candidate_distance = str(candidate.get("distanceAptitude", "A")).upper()
    if candidate_distance not in APTITUDES.values():
        raise ValueError(f"{candidate['name']}: invalid distance aptitude")
    strategy = str(candidate.get("strategy", "")).strip()
    if strategy not in STRATEGIES.values():
        raise ValueError(f"{candidate['name']}: unsupported strategy {strategy!r}")
    surface_aptitude = str(candidate.get("surfaceAptitude", "A")).upper()
    strategy_aptitude = str(candidate.get("strategyAptitude", "A")).upper()
    if surface_aptitude not in APTITUDES.values():
        raise ValueError(f"{candidate['name']}: invalid surface aptitude")
    if strategy_aptitude not in APTITUDES.values():
        raise ValueError(f"{candidate['name']}: invalid strategy aptitude")
    skills = []
    for skill in candidate.get("skills", []):
        if isinstance(skill, dict):
            skill_id = skill.get("skillId", skill.get("skill_id", skill.get("id")))
            default_level = candidate.get("uniqueLv", 1) if str(skill_id or "").startswith("1") else 1
            level = skill.get("level", default_level)
            unique = skill.get("isUnique")
        else:
            skill_id, level, unique = skill, 1, None
        if skill_id is None:
            raise ValueError(f"{candidate['name']}: skill is missing an ID")
        skill_id = str(skill_id)
        skills.append({
            "skillId": skill_id,
            "level": _int(level, "skill level", 1, 10),
            "isUnique": bool(unique) if unique is not None else skill_id.startswith(("1", "9")),
        })
    distance_field = DISTANCE_FIELDS.get(distance_type)
    if distance_field is None:
        raise ValueError(f"{candidate['name']}: unsupported course distance type")
    return {
        "speed": _number(candidate.get("speed"), f"{candidate['name']} speed", 1, 3000),
        "stamina": _number(candidate.get("stamina"), f"{candidate['name']} stamina", 1, 3000),
        "power": _number(candidate.get("power"), f"{candidate['name']} power", 1, 3000),
        "guts": _number(candidate.get("guts"), f"{candidate['name']} guts", 1, 3000),
        "wisdom": _number(candidate.get("wisdom"), f"{candidate['name']} wisdom", 1, 3000),
        "strategy": strategy,
        "distanceAptitude": candidate_distance,
        "surfaceAptitude": surface_aptitude,
        "strategyAptitude": strategy_aptitude,
        "mood": _int(candidate.get("mood", 0), f"{candidate['name']} mood", -2, 2),
        "gateIndex": slot["gateIndex"],
        "popularity": slot["popularity"],
        "teamRank": slot["teamRank"],
        "teamId": 1,
        "charaId": int(candidate.get("outfitId", 0) or 0) // 100,
        "fans": 0,
        "careerWins": 0,
        "skills": skills,
        "_candidate": {
            "name": candidate["name"],
            "starCount": _int(candidate.get("starCount", 3), f"{candidate['name']} starCount", 1, 5),
            "uniqueLevel": _int(candidate.get("uniqueLv", 1), f"{candidate['name']} uniqueLv", 1, 6),
        },
    }


def parse_candidate(item):
    data = item.get("data")
    if not isinstance(data, dict):
        raise ValueError(f"{item.get('name', 'Candidate')}: expected a JSON object")
    name = Path(str(item.get("name", "Replacement"))).stem
    normalized = dict(data)
    normalized["name"] = name
    for field in ("speed", "stamina", "power", "guts", "wisdom"):
        _number(normalized.get(field), f"{name} {field}", 1, 3000)
    if not isinstance(normalized.get("skills", []), list):
        raise ValueError(f"{name}: skills must be an array")
    return normalized


def _request_for_race(root, race, seed):
    race_id = race.get("race_instance_id")
    course_id = course_for_instance(race_id)
    if course_id is None:
        raise ValueError(f"No course mapping for race_instance_id {race_id}")
    course = COURSES.get(str(course_id))
    if course is None:
        raise ValueError(f"Mapped course {course_id} is missing from course_data.json")
    horses = sorted(
        race.get("race_horse_data_array", []),
        key=lambda horse: int(horse.get("frame_order", 0) or 0),
    )
    if not 3 <= len(horses) <= 120:
        raise ValueError(f"Race {race_id}: unsupported runner count {len(horses)}")
    converted = [_game_horse_to_engine(horse, course, index) for index, horse in enumerate(horses)]
    owned_indexes = [index for index, horse in enumerate(converted) if horse["teamId"] == 1]
    if len(owned_indexes) != 3:
        raise ValueError(f"Race {race_id}: expected exactly 3 player-owned runners")
    season = int(race.get("season", 1) or 1)
    weather = int(race.get("weather", 1) or 1)
    ground = int(race.get("ground_condition", 1) or 1)
    if season not in SEASONS or weather not in WEATHER or ground not in GROUND:
        raise ValueError(f"Race {race_id}: unsupported season, weather, or ground condition")
    request = {
        "seed": seed,
        "courseId": course_id,
        "groundCondition": GROUND[ground],
        "weather": WEATHER[weather],
        "season": SEASONS[season],
        "time": "midday",
        "grade": "g1",
        "isDirtGrade": course.get("surface") == 2,
        "horses": converted,
        "playerHorseIndex": owned_indexes[0],
        "wisdomChecks": True,
        "singleMode": False,
        "omitFrames": True,
        "dataSignature": f"{SETTINGS.get('dataSignature')}+legacy-skill-fallback",
        "skillData": SKILLS,
    }
    for key in (
        "experimentalRetailInitialization",
        "experimentalRetailSections",
        "experimentalRetailRuntime",
        "experimentalRetailGeometry",
        "retainAllFrames",
    ):
        request[key] = SETTINGS.get(key, False)
    return request, converted, course, owned_indexes


def _skill_points(horse, result, horse_index, candidate_meta=None):
    skills_by_id = {}
    for skill in horse.get("skills", []):
        skills_by_id[str(skill.get("skillId"))] = skill
    points = {}
    groups = {}
    for event in result.get("skillEvents", []):
        if int(event.get("horseIndex", -1)) != horse_index:
            continue
        raw_skill_id = str(event.get("skillId", ""))
        if not raw_skill_id.isdigit():
            continue
        skill_id = str(int(raw_skill_id))
        skill = skills_by_id.get(skill_id)
        if skill is None:
            continue
        level = max(1, int(skill.get("level", 1) or 1))
        if skill_id.startswith("9"):
            score, group = 500, "inherited-unique"
        elif bool(skill.get("isUnique")):
            star = int((candidate_meta or {}).get("starCount", horse.get("starCount", 3)))
            score = (1500 if star < 3 else 2000) + (100 * level if level > 1 else 0)
            group = f"own-unique:{score}"
        else:
            rarity = int(SKILLS.get(skill_id, {}).get("rarity", 0) or 0)
            if rarity in (2, 6):
                score, group = 1200, "gold"
            else:
                score, group = 500, "normal"
        points[skill_id] = points.get(skill_id, 0) + score
        groups[group] = groups.get(group, 0) + score
    return points, groups


def _runner_points(horse, result, horse_index, runner_result, popularity):
    finish_order = int(runner_result.get("finishOrder", 0) or 0)
    awards = []
    award = PLACE_POINTS[min(max(finish_order, 0), len(PLACE_POINTS) - 1)]
    awards.append(("finish", award))
    if float(runner_result.get("startDelayTime", 0) or 0) <= 0.02:
        awards.append(("strong-start", 1000))
    phases = runner_result.get("positioningPhases", [])
    if 1 in phases:
        awards.append(("style-lead-mid", 1000))
    if 2 in phases:
        awards.append(("style-lead-late", 1000))
    if int(popularity or 0) >= 8 and finish_order < 3:
        awards.append(("dark-horse", 4000))
    rushing = int(runner_result.get("rushingPenaltyCount", 0) or 0)
    rushed_start = int(runner_result.get("rushingStartCount", 0) or 0)
    if rushing > 0 or rushed_start > 0:
        awards.append(("rushed", -500))
    if rushing > 0:
        awards.append(("rushed-time", -100 * rushing))
    skill_points, skill_groups = _skill_points(
        horse, result, horse_index, horse.get("_candidate")
    )
    base = sum(skill_points.values()) + sum(points for _, points in awards)
    positive_components = list(skill_groups.values())
    positive_components.extend(points for _, points in awards if points > 0)
    return {
        "baseScore": base,
        "skillPoints": sum(skill_points.values()),
        "awards": dict(awards),
        "positiveComponents": positive_components,
    }


def score_race(result, horses, owned_indexes):
    runner_results = result.get("results", [])
    if len(runner_results) != len(horses):
        raise ValueError("Simulator returned a different runner count than requested")
    scored = {}
    for index in owned_indexes:
        scored[index] = _runner_points(
            horses[index],
            result,
            index,
            runner_results[index],
            horses[index].get("popularity", 0),
        )
    ace_index = max(owned_indexes, key=lambda index: (scored[index]["baseScore"], -index))
    for index in owned_indexes:
        ace_bonus = sum(math.ceil(component * 0.1 - 1e-9) for component in scored[index]["positiveComponents"]) if index == ace_index else 0
        scored[index]["aceBonus"] = ace_bonus
        scored[index]["totalScore"] = scored[index]["baseScore"] + ace_bonus
    places = sorted(int(runner_results[index].get("finishOrder", 0) or 0) for index in owned_indexes)
    team_award = 5000 if places == [0, 1, 2] else (4000 if all(place <= 4 for place in places) else 0)
    return {
        "teamPoints": sum(scored[index]["totalScore"] for index in owned_indexes) + team_award,
        "teamAward": team_award,
        "runnerScores": {index: scored[index]["totalScore"] for index in owned_indexes},
        "baseScores": {index: scored[index]["baseScore"] for index in owned_indexes},
        "aceIndex": ace_index,
        "places": places,
    }


def _select_target_file(files, selected):
    history = []
    for item in _sort_files(files):
        found = None
        for race in item["data"]["race_start_params_array"]:
            category, distance_type = _race_category(item["data"], race)
            if category != selected["category"]:
                continue
            for index, horse in enumerate(sorted(
                race.get("race_horse_data_array", []),
                key=lambda row: int(row.get("frame_order", 0) or 0),
            )):
                if _same_selected(horse, selected):
                    found = {
                        "race": race,
                        "raceIndex": index,
                        "category": category,
                        "distanceType": distance_type,
                    }
                    break
            if found:
                break
        if found is None:
            break
        history.append((item, found))
    return history


def _summary(values):
    values = [float(value) for value in values]
    if not values:
        return {"mean": 0, "median": 0, "top5Mean": 0}
    top_count = max(1, math.ceil(len(values) * 0.05))
    return {
        "mean": round(mean(values), 2),
        "median": round(median(values), 2),
        "top5Mean": round(mean(sorted(values, reverse=True)[:top_count]), 2),
    }


def _scenario_summary(name, kind, records, base_labels):
    base_count = len(base_labels)
    return {
        "name": name,
        "kind": kind,
        "samples": len(records),
        "totalPoints": _summary([row["totalPoints"] for row in records]),
        "categoryPoints": _summary([row["categoryPoints"] for row in records]),
        "runnerPoints": _summary([row["runnerPoints"] for row in records]),
        "baseScores": [
            {"name": base_labels[index], "mean": round(mean(row["baseScores"][index] for row in records), 2)}
            for index in range(base_count)
        ],
    }


def run_experiment(payload, simulate, progress=None):
    files = [_validate_trial_file(item) for item in payload.get("files", [])]
    if not files:
        raise ValueError("Import Team Trials files before running a test")
    candidates = [parse_candidate(item) for item in payload.get("candidates", [])]
    if not candidates or len(candidates) > 10:
        raise ValueError("Upload between 1 and 10 replacement builds")
    samples_requested = _int(payload.get("samples", 500), "samples", 1, 5000)
    preview = preview_import(files)
    selected_key = str(payload.get("selectedRunnerKey", ""))
    ordered = _sort_files(files)
    roster = _roster_from_file(ordered[0])
    selected = next((row for row in roster if row["runnerKey"] == selected_key), None)
    if selected is None:
        raise ValueError("Selected runner is not in the most recent Team Trials roster")
    history = _select_target_file(ordered, selected)
    if not history:
        raise ValueError("No matching historical races were found for the selected runner")
    unknown = sorted({
        str(race.get("race_instance_id"))
        for item, _ in history
        for race in item["data"]["race_start_params_array"]
        if course_for_instance(race.get("race_instance_id")) is None
    })
    if unknown:
        raise ValueError("Unknown race_instance_id values: " + ", ".join(unknown))

    samples_per_file, remainder = divmod(samples_requested, len(history))
    if samples_per_file == 0:
        samples_per_file = 1
        remainder = 0
    file_allocations = [
        {"file": item["name"], "samples": samples_per_file + (1 if index < remainder else 0)}
        for index, (item, _) in enumerate(history)
    ]
    actual_samples = sum(row["samples"] for row in file_allocations)
    total_steps = actual_samples * (5 + len(candidates))
    completed_steps = 0
    seed_base = _int(payload.get("seedBase", secrets.randbelow(2**31 - 1) + 1), "seedBase", 0, 2**31 - 1)
    scenario_records = [{"name": "Original", "kind": "original", "records": []}]
    scenario_records.extend({
        "name": candidate["name"],
        "kind": "replacement",
        "records": [],
    } for candidate in candidates)
    base_labels = [
        f"Chara {row['charaId']} · outfit {row['raceDressId']}"
        for row in sorted(
            [horse for horse in roster if horse["category"] == selected["category"]],
            key=lambda row: row["teamMemberId"],
        )
    ]

    sample_index = 0
    for file_index, (item, target) in enumerate(history):
        root = item["data"]
        races = sorted(root["race_start_params_array"], key=lambda row: int(row.get("round", 0) or 0))
        target_round = int(target["race"].get("round", 0) or 0)
        target_position = next(
            index for index, race in enumerate(races)
            if int(race.get("round", -1)) == target_round
        )
        for local_sample in range(file_allocations[file_index]["samples"]):
            random.seed((seed_base + sample_index * 104729) & 0x7FFFFFFF)
            race_seeds = [random.randint(1, 2**31 - 1) for _ in races]
            baseline_scores = []
            baseline_requests = []
            for race_index, race in enumerate(races):
                request, converted_horses, course, owned_indexes = _request_for_race(
                    root, race, race_seeds[race_index]
                )
                sim_result = simulate(request)
                race_score = score_race(sim_result, converted_horses, owned_indexes)
                baseline_scores.append(race_score)
                baseline_requests.append((request, converted_horses, course, owned_indexes, sim_result))
                completed_steps += 1
                if progress:
                    progress(completed_steps, total_steps)
            baseline_total = sum(row["teamPoints"] for row in baseline_scores)
            target_baseline = baseline_scores[target_position]
            original_index = next(
                index for index in baseline_requests[target_position][3]
                if _same_selected(
                    sorted(
                        target["race"].get("race_horse_data_array", []),
                        key=lambda horse: int(horse.get("frame_order", 0) or 0),
                    )[index],
                    selected,
                )
            )
            scenario_records[0]["records"].append({
                "totalPoints": baseline_total,
                "categoryPoints": target_baseline["teamPoints"],
                "runnerPoints": target_baseline["runnerScores"][original_index],
                "baseScores": [
                    target_baseline["baseScores"][index]
                    for index in baseline_requests[target_position][3]
                ],
            })

            for candidate_index, candidate in enumerate(candidates, start=1):
                request, converted_horses, course, owned_indexes, _ = baseline_requests[target_position]
                candidate_horse = _candidate_to_engine(
                    candidate, converted_horses[original_index], course
                )
                candidate_horse["_candidate"] = {
                    "starCount": int(candidate.get("starCount", 3)),
                    "uniqueLevel": int(candidate.get("uniqueLv", 1)),
                }
                candidate_horse["popularity"] = converted_horses[original_index]["popularity"]
                replacement_horses = [dict(horse) for horse in converted_horses]
                replacement_horses[original_index] = candidate_horse
                replacement_request = dict(request)
                replacement_request["horses"] = replacement_horses
                replacement_result = simulate(replacement_request)
                replacement_score = score_race(replacement_result, replacement_horses, owned_indexes)
                scenario_records[candidate_index]["records"].append({
                    "totalPoints": baseline_total - target_baseline["teamPoints"] + replacement_score["teamPoints"],
                    "categoryPoints": replacement_score["teamPoints"],
                    "runnerPoints": replacement_score["runnerScores"][original_index],
                    "baseScores": [
                        replacement_score["baseScores"][index] for index in owned_indexes
                    ],
                })
                completed_steps += 1
                if progress:
                    progress(completed_steps, total_steps)
            sample_index += 1

    return {
        "category": selected["category"],
        "selectedRunner": selected["displayName"],
        "samplesRequested": samples_requested,
        "samples": actual_samples,
        "seedBase": seed_base,
        "matchingFiles": [item["name"] for item, _ in history],
        "fileAllocations": file_allocations,
        "unsupportedScoring": UNSUPPORTED_SCORING,
        "scenarios": [
            _scenario_summary(row["name"], row["kind"], row["records"], base_labels)
            for row in scenario_records
        ],
        "progress": {"completed": completed_steps, "total": total_steps},
        "importSummary": preview,
    }
