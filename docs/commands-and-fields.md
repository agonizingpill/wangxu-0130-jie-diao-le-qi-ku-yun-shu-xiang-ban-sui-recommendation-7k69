# 请求字段和参照关系

- `tour` 读取 city, days，关联 无外部记录。示例请求 `{"ref": "tour-winter", "city": "海州", "days": 14}`。
- `instrument` 读取 tour_key, family, weight，关联 tours。示例请求 `{"ref": "horn-7", "tour_key": "tour-winter", "family": "horn", "weight": 18, "tours": "tour-winter"}`。
- `case` 读取 instrument_key, shell, capacity，关联 instruments。示例请求 `{"ref": "case-7", "instrument_key": "horn-7", "shell": "foam", "capacity": 32, "instruments": "horn-7"}`。
- `preference` 读取 case_key, performer, ease，关联 cases。示例请求 `{"ref": "pref-7", "case_key": "case-7", "performer": "岑号", "ease": 8, "cases": "case-7"}`。
- `recommendation` 读取 preference_key, case_key, approved，关联 preferences, cases。示例请求 `{"ref": "rec-7", "preference_key": "pref-7", "case_key": "case-7", "approved": true, "preferences": "pref-7", "cases": "case-7"}`。
- `loan-request` 读取 ref, tour, performer, vehicle_limit_kg, preference_age_days, days_on_road, groups，关联 tours 及每件乐器自身的 cases, preferences, recommendations。`groups` 为 `[{"group": 出车时段, "instruments": [乐器号或 {"instrument": 乐器号, "deadline": 截止}]}]`；也可平铺为 `instruments` 列表，此时全部归入 `default` 组。示例 `{"ref": "loan-story", "tour": "tour-story", "performer": "岑号", "vehicle_limit_kg": 35, "days_on_road": 1, "groups": [{"group": "return-home", "instruments": [{"instrument": "cello-story", "deadline": "16:00"}]}, {"group": "rehearsal", "instruments": ["violin-story", "flute-story"]}]}`。
- `decide-loan-request` 读取 ref, expected_revision, group，管理角色为当前版本选定出车组。
- `plan-tour-cases` 不带 `instruments` / `groups` 时保持原装箱建议；带其一时按借调单提交，建议结果与 `loan-request` 相同。
