"""Build the loan-request registers used by the story and performance checks."""
from domain import tours, instruments, cases, preferences, recommendations


def _apply(module, record, conn):
    module.apply(conn, record, "operator")


def add_tour(conn, ref, city="海州", days=14):
    _apply(tours, {"ref": ref, "city": city, "days": days}, conn)
    return ref


def add_instrument(conn, ref, tour, family, weight):
    _apply(instruments, {"ref": ref, "tour_key": tour, "family": family,
                         "weight": weight, "tours": tour}, conn)
    return ref


def add_case(conn, ref, instrument, shell, capacity):
    _apply(cases, {"ref": ref, "instrument_key": instrument, "shell": shell,
                   "capacity": capacity, "instruments": instrument}, conn)
    return ref


def add_preference(conn, ref, case, performer, ease):
    _apply(preferences, {"ref": ref, "case_key": case, "performer": performer,
                         "ease": ease, "cases": case}, conn)
    return ref


def add_recommendation(conn, ref, preference, case, approved=True):
    _apply(recommendations, {"ref": ref, "preference_key": preference, "case_key": case,
                             "approved": approved, "preferences": preference,
                             "cases": case}, conn)
    return ref


def story(conn):
    """Cello returns at 16:00; violin and flute travel together next day."""
    add_tour(conn, "tour-story")
    add_instrument(conn, "cello", "tour-story", "cello", 20)
    add_case(conn, "case-cello", "cello", "wood", 40)
    add_preference(conn, "pref-cello", "case-cello", "岑号", 9)
    add_recommendation(conn, "rec-cello", "pref-cello", "case-cello")

    add_instrument(conn, "violin", "tour-story", "violin", 6)
    add_case(conn, "case-violin", "violin", "foam", 32)
    add_preference(conn, "pref-violin", "case-violin", "岑号", 8)
    add_recommendation(conn, "rec-violin", "pref-violin", "case-violin")

    add_instrument(conn, "flute", "tour-story", "flute", 3)
    add_case(conn, "case-flute", "flute", "foam", 24)
    add_preference(conn, "pref-flute", "case-flute", "岑号", 7)
    add_recommendation(conn, "rec-flute", "pref-flute", "case-flute")

    add_instrument(conn, "viola", "tour-story", "viola", 5)
    add_case(conn, "case-viola", "viola", "foam", 20)
    add_preference(conn, "pref-viola", "case-viola", "岑号", 5)
    # Deliberately no approved recommendation for the viola: it must still appear.
    add_recommendation(conn, "rec-viola-draft", "pref-viola", "case-viola", approved=False)
    return "tour-story"


STORY_REQUEST = {
    "ref": "loan-story",
    "tour": "tour-story",
    "performer": "岑号",
    "vehicle_limit_kg": 35,
    "preference_age_days": 0,
    "days_on_road": 1,
    "groups": [
        {"group": "return-home", "instruments": [{"instrument": "cello", "deadline": "16:00"}]},
        {"group": "rehearsal", "instruments": ["violin", "flute"]},
        {"group": "standby", "instruments": ["viola"]},
    ],
}
