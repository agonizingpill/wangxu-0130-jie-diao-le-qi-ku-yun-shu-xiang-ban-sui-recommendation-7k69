# 业务操作路径

巡演乐器防震运输箱组合 → 满足乐手装卸偏好与车辆载重的装箱建议

| 接续来源 | 操作 | 可核验结果 |
|---|---|---|
| 上游登记 | `tour` | `{"rank": 1, "score": 83}` |
| tours | `instrument` | `{"rank": 1, "score": 82}` |
| instruments | `case` | `{"rank": 1, "score": 100}` |
| cases | `preference` | `{"rank": 1, "score": 94}` |
| preferences、cases | `recommendation` | `{"rank": 1, "score": 100}` |

先执行 `python3 -m app demo`。示例会在临时数据库内重放当前结果、传入脏输入、撤回源记录、重新读取下游结果。`fixtures/desk.json` 可作为真实输入格式示例。


## 装运事故

`report-case-damage` 接收箱体 `case`、事件凭证 `incident` 和 `reason`。同凭证重试可安全获得原有状态，原因或箱体更改需使用新凭证。
