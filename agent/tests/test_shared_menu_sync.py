"""Verify every dish in shared/mock_menu.json is orderable through MockFoodProvider."""

import json
from pathlib import Path

from tools.mock_provider import MockFoodProvider

SHARED_MENU_PATH = Path(__file__).resolve().parents[2] / "shared" / "mock_menu.json"


def test_every_shared_menu_dish_is_orderable_in_mock_provider():
    assert SHARED_MENU_PATH.exists(), f"Missing shared catalog at {SHARED_MENU_PATH}"
    catalog = json.loads(SHARED_MENU_PATH.read_text(encoding="utf-8"))
    provider = MockFoodProvider()
    runtime_by_id = {d.id: d for d in provider._dishes}
    runtime_rests = {r.id for r in provider._restaurants}

    total_checked = 0
    for rest in catalog["restaurants"]:
        assert rest["id"] in runtime_rests, f"Restaurant {rest['id']} missing from MockFoodProvider"
        for item in rest["items"]:
            dish_id = item["id"]
            assert dish_id in runtime_by_id, f"Dish {dish_id} ({item['name']}) missing from MockFoodProvider"
            runtime_dish = runtime_by_id[dish_id]
            assert runtime_dish.restaurant_id == rest["id"]
            assert runtime_dish.name == item["name"]
            assert runtime_dish.available == item["available"]
            total_checked += 1

    assert total_checked == len(provider._dishes)
