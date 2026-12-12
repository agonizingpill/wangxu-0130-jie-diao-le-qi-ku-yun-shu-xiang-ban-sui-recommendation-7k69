"""CLI and HTTP command table for 借调 · 乐器库运输箱伴随推荐."""
from domain import tours, instruments, cases, preferences, recommendations

ALL = ("viewer", "operator", "admin")
TEAM = ("operator", "admin")
ADMIN = ("admin",)

OPERATIONS = {
    'tour': (tours.apply, TEAM),
    'inspect-tour': (tours.inspect, ALL),
    'history-tour': (tours.history, TEAM),
    'withdraw-tour': (tours.withdraw, ADMIN),
    'list-tour': (tours.available, ALL),
    'instrument': (instruments.apply, TEAM),
    'inspect-instrument': (instruments.inspect, ALL),
    'history-instrument': (instruments.history, TEAM),
    'withdraw-instrument': (instruments.withdraw, ADMIN),
    'list-instrument': (instruments.available, ALL),
    'case': (cases.apply, TEAM),
    'inspect-case': (cases.inspect, ALL),
    'history-case': (cases.history, TEAM),
    'withdraw-case': (cases.withdraw, ADMIN),
    'list-case': (cases.available, ALL),
    'preference': (preferences.apply, TEAM),
    'inspect-preference': (preferences.inspect, ALL),
    'history-preference': (preferences.history, TEAM),
    'withdraw-preference': (preferences.withdraw, ADMIN),
    'list-preference': (preferences.available, ALL),
    'recommendation': (recommendations.apply, TEAM),
    'inspect-recommendation': (recommendations.inspect, ALL),
    'history-recommendation': (recommendations.history, TEAM),
    'withdraw-recommendation': (recommendations.withdraw, ADMIN),
    'list-recommendation': (recommendations.available, ALL),
}

# Reads and policy-sensitive outcomes observe the newest upstream versions.
NO_REPLAY = frozenset({
    'inspect-tour',
    'history-tour',
    'withdraw-tour',
    'list-tour',
    'instrument',
    'inspect-instrument',
    'history-instrument',
    'withdraw-instrument',
    'list-instrument',
    'case',
    'inspect-case',
    'history-case',
    'withdraw-case',
    'list-case',
    'preference',
    'inspect-preference',
    'history-preference',
    'withdraw-preference',
    'list-preference',
    'recommendation',
    'inspect-recommendation',
    'history-recommendation',
    'withdraw-recommendation',
    'list-recommendation',
})


from domain import tour_freight
OPERATIONS['plan-tour-cases'] = (tour_freight.packing_plan, ('viewer', 'operator', 'admin'))
NO_REPLAY = NO_REPLAY | {'plan-tour-cases'}


OPERATIONS['report-case-damage'] = (tour_freight.mark_damage, TEAM)

from domain import loan_requests

OPERATIONS['loan-request'] = (loan_requests.submit, TEAM)
OPERATIONS['inspect-loan-request'] = (loan_requests.inspect, ALL)
OPERATIONS['history-loan-request'] = (loan_requests.history, TEAM)
OPERATIONS['withdraw-loan-request'] = (loan_requests.withdraw, ADMIN)
OPERATIONS['list-loan-request'] = (loan_requests.available, ALL)
OPERATIONS['decide-loan-request'] = (loan_requests.decide, ADMIN)
# Suggestions and availability are re-evaluated against current upstream records,
# so a cached reply must never mask a damaged case or withdrawn recommendation.
NO_REPLAY = NO_REPLAY | {
    'loan-request',
    'inspect-loan-request',
    'history-loan-request',
    'withdraw-loan-request',
    'list-loan-request',
    'decide-loan-request',
}
