# 请求字段和参照关系

- `tour` 读取 city, days，关联 无外部记录。示例请求 `{"ref": "tour-winter", "city": "海州", "days": 14}`。
- `instrument` 读取 tour_key, family, weight，关联 tours。示例请求 `{"ref": "horn-7", "tour_key": "tour-winter", "family": "horn", "weight": 18, "tours": "tour-winter"}`。
- `case` 读取 instrument_key, shell, capacity，关联 instruments。示例请求 `{"ref": "case-7", "instrument_key": "horn-7", "shell": "foam", "capacity": 32, "instruments": "horn-7"}`。
- `preference` 读取 case_key, performer, ease，关联 cases。示例请求 `{"ref": "pref-7", "case_key": "case-7", "performer": "岑号", "ease": 8, "cases": "case-7"}`。
- `recommendation` 读取 preference_key, case_key, approved，关联 preferences, cases。示例请求 `{"ref": "rec-7", "preference_key": "pref-7", "case_key": "case-7", "approved": true, "preferences": "pref-7", "cases": "case-7"}`。
