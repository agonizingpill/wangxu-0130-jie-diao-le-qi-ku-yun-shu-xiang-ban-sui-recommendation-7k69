# 借调 · 乐器库运输箱伴随推荐

巡演乐器防震运输箱组合 → 满足乐手装卸偏好与车辆载重的装箱建议

## 工作台命令

| 操作 | HTTP / CLI 命令 | 主输入 | 结果字段 |
|---|---|---|---|
| 巡演行程 | `tour` | city, days | rank, score |
| 乐器箱设备 | `instrument` | tour_key, family, weight | rank, score |
| 运输箱 | `case` | instrument_key, shell, capacity | rank, score |
| 乐手偏好 | `preference` | case_key, performer, ease | rank, score |
| 装箱推荐 | `recommendation` | preference_key, case_key, approved | rank, score |
| 借调单 | `loan-request` | tour, performer, groups, vehicle_limit_kg | suggestions, groups |

首次启动需要 Python 3.11.2，无需安装依赖。数据库默认写到 `data/service.sqlite3`。

```sh
python3 -m app seed
python3 -m app demo
python3 -m app commands --role operator
python3 -m app call inspect-recommendation --body '{"ref": "rec-7"}' 
python3 -m unittest
pytest -q
docker compose up -d --build --wait
```

HTTP 的 `POST /session` 接收 `role` 与 `password`，业务指令由 `POST /commands/<命令>` 执行。观测、操作、管理角色的本地开发密码依次为 `viewer-demo`、`operator-demo`、`admin-demo`。

每个业务命令都有 `inspect-`、`history-`、`withdraw-` 和 `list-` 对应入口。首次登记使用 0 版；更新携带 `expected_revision`。查询会逐层核对发布或撤回记录。只有管理角色可撤回记录，历史读取限于操作和管理角色。

运行说明见 [HTTP 命令](docs/http.md)、[持久化](docs/persistence.md)、[业务操作](docs/workflow.md)。采用 MIT 许可证。


## 在线接口

乐团装车库根据乐手装卸偏好、壳体保护和车辆可用载重组合运输箱。多选一背包规划保证一件乐器仅占一个运输箱，偏好随时间衰减。运输事故登记会从后续规划移除对应箱体。

```sh
python3 -m app call plan-tour-cases --body '{"tour": "tour-winter", "performer": "岑号", "vehicle_limit_kg": 40, "days_on_road": 8, "preference_age_days": 30}'
```

确认数据的在线传播时，查询 `inspect-recommendation` 可读取持久化回执。

## 借调单

借调管理员从装车建议入口（`plan-tour-cases` 携带 `instruments` 或 `groups`）或 `loan-request` 提交借调单。乐器、运输箱、乐手偏好和核准荐单都沿用现有登记。单内的乐器按出车时段分组，例如下午四点回原库的大提琴，与次日三重奏排练的小提琴和长笛分属不同组；车辆载重对每组分别生效，一次只出一组，由管理员用 `decide-loan-request` 选定。

返回的建议按申请号为每件乐器给出一条结果：

- `status: assigned`：`case` 为当次可用箱号，`case_type` 为 `wood` 或 `foam`，并给出 `mass_kg` 与 `preference_strength`。
- `status: stopped`：`reason` 给出停运原因（如 `vehicle_capacity_exceeded`、`no_approved_recommendation`），并附中文 `reason_text`。

同一件乐器只落一只箱，且必定出现在建议中；申请中的乐器没有核准荐单时单独列为停运项，其余乐器仍照常出建议。`stops` / `unpacked` 汇总所有停运项。

建议在申请号首次提交时写入并按该版本持久化：

- 同一申请号、同一内容重试返回原建议与原箱号，不重复分箱；申请号已被不同内容占用时返回 `request_conflict`。
- `inspect-loan-request` 回放当时写入的乐器、箱号，并追加 `available_now` / `current_status`；箱体报损或核准荐单撤回后，该箱体复核为 `rejected`，原因分别为 `case_damaged` / `recommendation_withdrawn`，但原箱号保留。
- `decide-loan-request` 选择出车组；组内含失效箱体时拒绝（`case_unavailable`）。
- `history-loan-request` 按版本回查当时写入的乐器与箱号；`withdraw-loan-request` 由管理角色撤回。

80 件乐器、160 份核准荐单的登记下，连续 25 次查询同一借调单的 95 百分位低于 80 毫秒（见 `tests/test_loan_requests.py`）。示例单在 `fixtures/loan.json`，`python3 -m app demo` 会在临时库内重放。
