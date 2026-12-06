import json
import unittest
from pathlib import Path

from tools.team_trials_swap.core import (
    SKILLS,
    V70_SKILLS,
    _request_for_race,
    course_for_instance,
    preview_import,
    run_experiment,
    score_race,
)

CHARACTER_DATA = json.loads(
    (Path(__file__).parent / "character_data.json").read_text(encoding="utf-8")
)


def horse(chara_id, team_member_id, team_id=1, speed=1200):
    return {
        "chara_id": chara_id,
        "race_dress_id": chara_id * 100 + 1,
        "trained_chara_id": chara_id * 10,
        "team_member_id": team_member_id,
        "team_id": team_id,
        "frame_order": team_member_id,
        "speed": speed,
        "stamina": 1000,
        "pow": 1000,
        "guts": 900,
        "wiz": 900,
        "running_style": 2,
        "proper_distance_short": 7,
        "proper_distance_mile": 7,
        "proper_distance_middle": 7,
        "proper_distance_long": 7,
        "proper_running_style_senko": 7,
        "proper_ground_turf": 7,
        "proper_ground_dirt": 7,
        "motivation": 3,
        "popularity": team_member_id,
        "team_rank": 0,
        "skill_array": [],
    }


def trial_file(name="TT-20261203_024905_149.json", speed=1200):
    ids = [(610001, 1), (610021, 2), (610039, 3), (610081, 4), (610234, 5)]
    races = []
    results = []
    for index, (race_id, distance_type) in enumerate(ids, start=1):
        races.append({
            "round": index,
            "race_instance_id": race_id,
            "season": 1,
            "weather": 1,
            "ground_condition": 1,
            "random_seed": 1234 + index,
            "race_horse_data_array": [
                horse(1001, 1, speed=speed),
                horse(1002, 2, speed=1100),
                horse(1003, 3, speed=1000),
            ],
        })
        results.append({"round": index, "distance_type": distance_type})
    return {"name": name, "lastModified": 1, "data": {
        "race_start_params_array": races,
        "race_result_array": results,
    }}


def candidate(name="Test build", speed=1800):
    return {
        "name": name,
        "data": {
            "outfitId": 100101,
            "starCount": 4,
            "uniqueLv": 5,
            "speed": speed,
            "stamina": 1000,
            "power": 1000,
            "guts": 900,
            "wisdom": 900,
            "strategy": "Senkou",
            "distanceAptitude": "A",
            "surfaceAptitude": "A",
            "strategyAptitude": "A",
            "mood": 0,
            "skills": [],
        },
    }


class TeamTrialsCoreTests(unittest.TestCase):
    def test_character_and_outfit_ids_resolve_to_the_racer(self):
        self.assertEqual(CHARACTER_DATA["1002"]["name"], "Silence Suzuka")
        self.assertEqual(
            CHARACTER_DATA["1002"]["outfits"]["100201"],
            "Innocent Silence",
        )

    def test_legacy_skill_definitions_fill_missing_audited_entries(self):
        self.assertIn("100651", SKILLS)
        self.assertEqual(SKILLS["100011"], V70_SKILLS["100011"])

    def test_known_team_trials_ids_map_to_course_data(self):
        self.assertEqual(course_for_instance(610023), 10202)
        self.assertEqual(course_for_instance(610104), 10509)
        self.assertEqual(course_for_instance(610206), 10906)
        self.assertIsNone(course_for_instance(619999))

    def test_preview_finds_latest_fifteen_runner_roster(self):
        older = trial_file()
        newer = trial_file("TT-20261203_024925_584.json", speed=1300)
        preview = preview_import([older, newer])
        self.assertEqual(preview["files"], 2)
        self.assertEqual(preview["latestFile"], newer["name"])
        self.assertEqual(len(preview["roster"]), 15)
        self.assertEqual(
            {row["category"] for row in preview["roster"]},
            {"Sprint", "Mile", "Medium", "Long", "Dirt"},
        )
        self.assertEqual(preview["unknownRaceIds"], [])

    def test_game_race_converts_to_simulator_request(self):
        item = trial_file()
        race = item["data"]["race_start_params_array"][0]
        request, horses, course, owned = _request_for_race(item["data"], race, 987)
        self.assertEqual(request["courseId"], 10101)
        self.assertEqual(request["seed"], 987)
        self.assertEqual(request["horses"][0]["distanceAptitude"], "A")
        self.assertEqual(request["horses"][0]["strategy"], "Senkou")
        self.assertEqual(len(horses), 3)
        self.assertEqual(owned, [0, 1, 2])
        self.assertEqual(course["distance"], 1200)

    def test_oonige_uses_game_nige_aptitude(self):
        item = trial_file()
        horse_data = item["data"]["race_start_params_array"][0]["race_horse_data_array"][0]
        horse_data["running_style"] = 5
        horse_data["proper_running_style_nige"] = 7
        request, horses, _, _ = _request_for_race(
            item["data"], item["data"]["race_start_params_array"][0], 987
        )
        self.assertEqual(request["horses"][0]["strategy"], "Oonige")
        self.assertEqual(horses[0]["strategyAptitude"], "A")

    def test_score_uses_only_each_runners_skill_events_and_all_three_bonus(self):
        horses = [
            {"popularity": 1, "skills": [{"skillId": "200011", "level": 1, "isUnique": False}]},
            {"popularity": 2, "skills": []},
            {"popularity": 3, "skills": []},
        ]
        result = {
            "results": [
                {"finishOrder": 0, "startDelayTime": 0.01, "positioningPhases": [1], "rushingPenaltyCount": 1, "rushingStartCount": 1},
                {"finishOrder": 1, "startDelayTime": 0.1, "positioningPhases": [], "rushingPenaltyCount": 0, "rushingStartCount": 0},
                {"finishOrder": 2, "startDelayTime": 0.1, "positioningPhases": [], "rushingPenaltyCount": 0, "rushingStartCount": 0},
            ],
            "skillEvents": [{"horseIndex": 0, "skillId": 200011}],
        }
        scored = score_race(result, horses, [0, 1, 2])
        self.assertEqual(scored["baseScores"][0], 11900)
        self.assertEqual(scored["teamAward"], 5000)
        self.assertGreater(scored["runnerScores"][0], scored["baseScores"][0])

    def test_score_ignores_non_skill_activation_events(self):
        result = {
            "results": [
                {"finishOrder": index, "startDelayTime": 0.1, "positioningPhases": []}
                for index in range(3)
            ],
            "skillEvents": [{"horseIndex": 0, "skillId": "kakari"}],
        }
        horses = [{"popularity": 1, "skills": []}, {"skills": []}, {"skills": []}]
        scored = score_race(result, horses, [0, 1, 2])
        self.assertEqual(scored["baseScores"][0], 10000)

    def test_run_reuses_baseline_races_and_matches_seed_sets(self):
        older = trial_file("TT-20261203_024905_149.json")
        older_race = older["data"]["race_start_params_array"][0]
        older_race["race_instance_id"] = 619999
        older_race["race_horse_data_array"][0]["chara_id"] = 9999
        item = trial_file("TT-20261203_024925_584.json")
        preview = preview_import([older, item])
        selected = next(row for row in preview["roster"] if row["category"] == "Sprint")
        calls = []

        def fake_simulate(request):
            calls.append(request)
            order = sorted(
                range(len(request["horses"])),
                key=lambda index: request["horses"][index]["speed"],
                reverse=True,
            )
            ranks = {horse_index: rank for rank, horse_index in enumerate(order)}
            return {
                "results": [
                    {
                        "finishOrder": ranks[index],
                        "finishTime": 100 + ranks[index],
                        "finishTimeRaw": 100 + ranks[index],
                        "startDelayTime": 0.1,
                        "positioningPhases": [],
                        "rushingPenaltyCount": 0,
                        "rushingStartCount": 0,
                    }
                    for index in range(len(request["horses"]))
                ],
                "skillEvents": [],
            }

        result = run_experiment({
            "files": [older, item],
            "selectedRunnerKey": selected["runnerKey"],
            "candidates": [candidate()],
            "samples": 2,
            "seedBase": 42,
        }, fake_simulate)
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["progress"], {"completed": 12, "total": 12})
        self.assertEqual(len(calls), 12)
        self.assertEqual(result["scenarios"][0]["name"], "Original")
        self.assertEqual(result["scenarios"][1]["name"], "Test build")
        self.assertEqual(result["matchingFiles"], [item["name"]])
        self.assertEqual(result["scenarios"][0]["totalPoints"]["mean"], result["scenarios"][0]["totalPoints"]["median"])
        self.assertEqual(len(result["scenarios"][0]["baseScores"]), 3)
        self.assertEqual(result["scenarios"][0]["baseScores"][0]["mean"], 10000)
        self.assertEqual(calls[0]["seed"], calls[5]["seed"])
        self.assertEqual(calls[5]["horses"][0]["speed"], 1800)


if __name__ == "__main__":
    unittest.main()
