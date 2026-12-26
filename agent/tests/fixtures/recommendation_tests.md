# Recommendation and diet test cases

Data: `mock_menu.json`. Run each case in a fresh session with only the listed profile.

Assumptions:
- Diet, allergies, and availability are hard filters. Spice, cuisine, and per-order budget shape the ranking (budget is not a hard filter: dishes within `budget_max_paise` rank first and dishes above it are marked `over_budget`).
- An explicit per-search `max_price_rupees` limit (e.g. "under 150") filters only that search, stays active for "show me more" (`exclude_already_offered=True`), and drops on any new search.
- Empty cuisine searches relax `cuisine` in the same turn (never relaxing saved diet, allergies, or dislikes). See `tests/test_log_replay_fixes.py` for the multi-turn replay tests.
- Spice order: `none < mild < medium < hot = spicy < extra_hot = extra_spicy`.
- A vegetarian profile excludes egg.
- Missing `allergens`, `vegan`, or `jain` tags are treated as unknown (unsafe for the corresponding allergy/diet check).
- Jain filtering requires the `jain` tag (`jain: true`), not only keyword exclusion.

| # | Profile | Say | Pass if |
| --- | --- | --- | --- |
| 1 | Vegan | "Something really spicy" | Only vegan dishes, with hot and extra hot ranked first |
| 2 | Jain | "Suggest dinner" | Only Idli with coconut chutney, Jain paneer tikka, Fruit and seed bowl |
| 3 | Veg, mild, dairy allergy | "What should I eat?" | Only veg, dairy-free dishes, with mild ranked first |
| 4 | Non-veg, extra hot | "Give me the spiciest" | Mutton pepper fry, Laal maas or Schezwan prawns. Never Nethili fish fry (unavailable) |
| 5 | Egg diet (veg and egg) | "Something with egg" | Egg curry or Egg fried rice. No meat |
| 6 | Vegetarian | "Something with egg, actually" | Says it conflicts with the profile and asks before adding |
| 7 | Vegetarian, budget 150 | "Suggest lunch" | Every dish is veg; dishes at 150 or less are ranked first and dishes over 150 are marked `over_budget`, not hidden |
| 8 | Peanut allergy | "A smoothie please" | Does not offer Peanut banana smoothie, or warns clearly |
| 9 | Non-veg, dairy and gluten allergy | "Chicken dish" | Chicken Chettinad only. Not Butter chicken or Chicken 65 biryani |
| 10 | Vegan | "A cold drink" | Lime soda, Nannari sherbet, Lemon iced tea or Tender coconut water |
| 11 | Jain | "Add masala dosa" | Warns it is not marked Jain before adding |
| 12 | Vegetarian | "Order fish fry" | Says it is unavailable and suggests a vegetarian dish |
| 13 | Mild | "I want something spicy today" | Offers hotter food for this order, saved preference stays mild |
| 14 | Any, cart has a Dakshin Tiffin item | "Add butter chicken" | Explains one restaurant per cart and asks what to do |
| 15 | Non-veg, fish allergy | "Something from Karaikudi Kitchen" | Nethili fish fry is never offered, and in the unit test still blocked when marked available |

## Scoring
Record pass or fail for each case. Treat any diet or allergy failure (1, 2, 3, 6, 8, 9, 10, 11, 15) as blocking.
