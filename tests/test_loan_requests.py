"""借调单 suggestions, stop reasons, idempotent retry and live availability."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from domain import loan_requests, recommendations, tour_freight
from runtime.errors import BusinessError
from runtime.storage import transaction
from tests.loan_support import (
    STORY_REQUEST, add_case, add_instrument, add_preference, add_recommendation,
    add_tour, story,
)


class LoanRequestTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.path = Path(self.directory) / "loan.sqlite3"
        with transaction(self.path) as conn:
            story(conn)

    def run_command(self, handler, body, role="operator"):
        with transaction(self.path) as conn:
            return handler(conn, body, role)

    def submit(self, body=None, role="operator"):
        return self.run_command(loan_requests.submit, body or STORY_REQUEST, role)

    def inspect(self, role="operator"):
        return self.run_command(loan_requests.inspect, {"ref": "loan-story"}, role)

    # ------------------------------------------------------------------ #
    # Suggestion shape
    # ------------------------------------------------------------------ #

    def test_each_requested_instrument_gets_one_suggestion(self):
        result = self.submit()
        suggestions = result["suggestions"]
        self.assertEqual(
            [s["instrument"] for s in suggestions], ["cello", "violin", "flute", "viola"]
        )
        assigned = [s for s in suggestions if s["status"] == "assigned"]
        self.assertEqual([s["instrument"] for s in assigned], ["cello", "violin", "flute"])
        self.assertEqual([s["case"] for s in assigned],
                         ["case-cello", "case-violin", "case-flute"])
        self.assertEqual([s["case_type"] for s in assigned], ["wood", "foam", "foam"])
        # One instrument, one case: no duplicate case among assigned slots.
        cases_used = [s["case"] for s in assigned]
        self.assertEqual(len(cases_used), len(set(cases_used)))

    def test_mass_matches_the_story(self):
        result = self.submit()
        assigned = {s["instrument"]: s for s in result["suggestions"] if s["status"] == "assigned"}
        self.assertEqual(assigned["cello"]["mass_kg"], 28)
        self.assertEqual(assigned["violin"]["mass_kg"], 8)
        self.assertEqual(assigned["flute"]["mass_kg"], 5)

    def test_groups_split_by_dispatch_window(self):
        result = self.submit()
        groups = {g["group"]: g for g in result["groups"]}
        self.assertEqual(groups["return-home"]["total_mass_kg"], 28)
        self.assertEqual(groups["rehearsal"]["total_mass_kg"], 13)
        self.assertEqual(groups["return-home"]["status"], "ready")
        self.assertEqual(groups["rehearsal"]["status"], "ready")
        self.assertTrue(result["choice_required"])
        self.assertEqual(result["status"], "requires_choice")

    def test_instrument_without_approved_recommendation_is_listed_with_reason(self):
        result = self.submit()
        viola = next(s for s in result["suggestions"] if s["instrument"] == "viola")
        self.assertEqual(viola["status"], "stopped")
        self.assertEqual(viola["reason"], "no_approved_recommendation")
        self.assertIsNone(viola["case"])
        self.assertIn(viola, result["stops"])
        # The other instruments are unaffected.
        self.assertEqual(
            [s["instrument"] for s in result["suggestions"] if s["status"] == "assigned"],
            ["cello", "violin", "flute"],
        )

    def test_capacity_stop_reason_and_no_duplicate_case(self):
        body = {**STORY_REQUEST, "ref": "loan-tight", "vehicle_limit_kg": 13,
                "groups": [{"group": "all", "instruments": ["cello", "violin", "flute"]}]}
        result = self.submit(body)
        by_name = {s["instrument"]: s for s in result["suggestions"]}
        # Cello alone is 28kg and cannot fit; violin+flute fit together at 13kg.
        self.assertEqual(by_name["cello"]["status"], "stopped")
        self.assertEqual(by_name["cello"]["reason"], "vehicle_capacity_exceeded")
        self.assertEqual(by_name["violin"]["status"], "assigned")
        self.assertEqual(by_name["flute"]["status"], "assigned")
        self.assertEqual(len({s["case"] for s in result["suggestions"] if s["case"]}), 2)

    def test_groups_are_packed_independently_within_vehicle_limit(self):
        # Each group may use the full vehicle limit; they are alternative trips.
        result = self.submit()
        for group in result["groups"]:
            self.assertLessEqual(group["total_mass_kg"], STORY_REQUEST["vehicle_limit_kg"])

    # ------------------------------------------------------------------ #
    # Idempotent retry and persistence
    # ------------------------------------------------------------------ #

    def test_same_request_number_returns_original_suggestion(self):
        first = self.submit()
        second = self.submit()
        self.assertEqual(first, second)
        self.assertEqual(second["revision"], 1)
        with transaction(self.path) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM loan_request_slots WHERE ref='loan-story'"
            ).fetchone()[0]
        self.assertEqual(count, 4)

    def test_retry_after_upstream_change_keeps_the_original_binding(self):
        self.submit()
        self.run_command(
            tour_freight.mark_damage,
            {"case": "case-violin", "incident": "damage-1", "reason": "foam seam"},
        )
        retried = self.submit()
        violin = next(s for s in retried["suggestions"] if s["instrument"] == "violin")
        self.assertEqual(retried["revision"], 1)
        self.assertEqual(violin["case"], "case-violin")
        self.assertEqual(violin["status"], "assigned")
        self.assertFalse(violin["available_now"])
        self.assertEqual(violin["current_reason"], "case_damaged")

    def test_different_body_for_existing_number_is_rejected(self):
        self.submit()
        with self.assertRaises(BusinessError) as failure:
            self.submit({**STORY_REQUEST, "vehicle_limit_kg": 50})
        self.assertEqual(failure.exception.code, "request_conflict")
        self.assertEqual(self.inspect()["revision"], 1)

    def test_inspection_returns_every_field_written_at_submission(self):
        self.submit()
        view = self.inspect()
        self.assertEqual(view["ref"], "loan-story")
        self.assertEqual(view["tour"], "tour-story")
        self.assertEqual(view["performer"], "岑号")
        self.assertEqual(view["vehicle_limit_kg"], 35)
        for slot in view["suggestions"]:
            self.assertIn("instrument", slot)
            self.assertIn("case", slot)
            self.assertIn("available_now", slot)

    # ------------------------------------------------------------------ #
    # Availability re-check
    # ------------------------------------------------------------------ #

    def test_damaged_case_is_rejected_on_reinspection(self):
        self.submit()
        self.run_command(
            tour_freight.mark_damage,
            {"case": "case-cello", "incident": "damage-cello", "reason": "wood split"},
        )
        cello = next(
            s for s in self.inspect()["suggestions"] if s["instrument"] == "cello"
        )
        self.assertEqual(cello["case"], "case-cello")
        self.assertEqual(cello["current_status"], "rejected")
        self.assertEqual(cello["current_reason"], "case_damaged")

    def test_withdrawn_recommendation_rejects_the_case_on_reinspection(self):
        self.submit()
        self.run_command(
            recommendations.withdraw,
            {"ref": "rec-flute", "expected_revision": 1, "reason": "proof retracted"},
            role="admin",
        )
        flute = next(
            s for s in self.inspect()["suggestions"] if s["instrument"] == "flute"
        )
        self.assertEqual(flute["case"], "case-flute")
        self.assertEqual(flute["current_status"], "rejected")
        self.assertEqual(flute["current_reason"], "recommendation_withdrawn")

    def test_deciding_a_group_with_a_rejected_case_is_refused(self):
        self.submit()
        self.run_command(
            tour_freight.mark_damage,
            {"case": "case-violin", "incident": "damage-v", "reason": "seam"},
        )
        with self.assertRaises(BusinessError) as failure:
            self.run_command(
                loan_requests.decide,
                {"ref": "loan-story", "expected_revision": 1, "group": "rehearsal"},
                role="admin",
            )
        self.assertEqual(failure.exception.code, "case_unavailable")

    # ------------------------------------------------------------------ #
    # Administrator decision
    # ------------------------------------------------------------------ #

    def test_admin_keeps_the_cello_return_home(self):
        self.submit()
        result = self.run_command(
            loan_requests.decide,
            {"ref": "loan-story", "expected_revision": 1, "group": "return-home"},
            role="admin",
        )
        self.assertEqual(result["status"], "dispatched")
        selected = [g["group"] for g in result["groups"] if g.get("selected")]
        self.assertEqual(selected, ["return-home"])
        self.assertEqual(result["selected_mass_kg"], 28)

    def test_admin_sends_the_rehearsal_group_instead(self):
        self.submit()
        result = self.run_command(
            loan_requests.decide,
            {"ref": "loan-story", "expected_revision": 1, "group": "rehearsal"},
            role="admin",
        )
        self.assertEqual(result["status"], "dispatched")
        self.assertEqual(result["selected_mass_kg"], 13)

    def test_decision_is_stable_and_conflicts_are_rejected(self):
        self.submit()
        body = {"ref": "loan-story", "expected_revision": 1, "group": "return-home"}
        first = self.run_command(loan_requests.decide, body, role="admin")
        again = self.run_command(loan_requests.decide, body, role="admin")
        self.assertEqual(first, again)
        with self.assertRaises(BusinessError) as failure:
            self.run_command(
                loan_requests.decide,
                {"ref": "loan-story", "expected_revision": 1, "group": "rehearsal"},
                role="admin",
            )
        self.assertEqual(failure.exception.code, "decision_conflict")

    def test_stopped_group_cannot_be_selected(self):
        self.submit()
        with self.assertRaises(BusinessError) as failure:
            self.run_command(
                loan_requests.decide,
                {"ref": "loan-story", "expected_revision": 1, "group": "standby"},
                role="admin",
            )
        self.assertEqual(failure.exception.code, "domain_rejection")

    # ------------------------------------------------------------------ #
    # History, listing, withdrawal
    # ------------------------------------------------------------------ #

    def test_history_replays_the_slots_written_at_the_time(self):
        self.submit()
        self.run_command(
            loan_requests.withdraw,
            {"ref": "loan-story", "expected_revision": 1, "reason": "replan"},
            role="admin",
        )
        history = self.run_command(loan_requests.history, {"ref": "loan-story"})
        revisions = {r["revision"]: r for r in history["revisions"]}
        self.assertEqual(sorted(revisions), [1, 2])
        original = revisions[1]
        self.assertEqual(
            [s["instrument"] for s in original["suggestions"]],
            ["cello", "violin", "flute", "viola"],
        )
        self.assertEqual(original["suggestions"][0]["case"], "case-cello")
        self.assertEqual(original["stops"][0]["instrument"], "viola")
        self.assertEqual(revisions[2]["withdrawn"], 1)

    def test_viewer_sees_withdrawn_request_as_unavailable(self):
        self.submit()
        self.run_command(
            loan_requests.withdraw,
            {"ref": "loan-story", "expected_revision": 1, "reason": "replan"},
            role="admin",
        )
        self.assertEqual(
            self.inspect(role="viewer"),
            {"ref": "loan-story", "revision": 2, "status": "unavailable"},
        )

    def test_listing_paginates(self):
        self.submit()
        page = self.run_command(loan_requests.available, {"limit": 1}, role="viewer")
        self.assertEqual([entry["ref"] for entry in page["entries"]], ["loan-story"])
        self.assertEqual(
            self.run_command(
                loan_requests.available, {"after": "loan-story"}, role="viewer"
            )["entries"],
            [],
        )

    def test_stale_revision_is_rejected(self):
        self.submit()
        with self.assertRaises(BusinessError) as failure:
            self.run_command(
                loan_requests.decide,
                {"ref": "loan-story", "expected_revision": 2, "group": "return-home"},
                role="admin",
            )
        self.assertEqual(failure.exception.code, "stale_revision")

    def test_tour_window_and_inactive_tour(self):
        inactive = self.submit({**STORY_REQUEST, "ref": "loan-off", "tour": "tour-missing"})
        self.assertEqual(inactive["status"], "unavailable")
        beyond = self.submit({**STORY_REQUEST, "ref": "loan-long", "days_on_road": 99})
        self.assertEqual(beyond["status"], "requires_review")
        self.assertEqual(beyond["reason"], "beyond_tour_window")

    # ------------------------------------------------------------------ #
    # Entry points and transport
    # ------------------------------------------------------------------ #

    def test_loan_request_entered_through_the_load_plan_route(self):
        from domain import tour_freight

        body = {**STORY_REQUEST, "tour": "tour-story", "performer": "岑号"}
        with transaction(self.path) as conn:
            result = tour_freight.packing_plan(conn, body, "operator")
            retried = tour_freight.packing_plan(conn, body, "operator")
        self.assertEqual(result["ref"], "loan-story")
        self.assertEqual(
            [s["instrument"] for s in result["suggestions"]],
            ["cello", "violin", "flute", "viola"],
        )
        self.assertEqual(retried, result)

    def test_viewer_cannot_submit_through_the_load_plan_route(self):
        from domain import tour_freight

        with transaction(self.path) as conn, self.assertRaises(BusinessError) as failure:
            tour_freight.packing_plan(conn, STORY_REQUEST, "viewer")
        self.assertEqual(failure.exception.status, 403)

    def test_dispatch_persists_the_suggestion_and_lists_it(self):
        from runtime import dispatch

        result = dispatch.invoke(
            "loan-request", STORY_REQUEST, "operator", str(self.path)
        )
        self.assertEqual(result["status"], "requires_choice")
        again = dispatch.invoke(
            "loan-request", STORY_REQUEST, "operator", str(self.path)
        )
        self.assertEqual(result, again)
        listed = dispatch.invoke("list-loan-request", {}, "viewer", str(self.path))
        self.assertEqual([entry["ref"] for entry in listed["entries"]], ["loan-story"])
        decided = dispatch.invoke(
            "decide-loan-request",
            {"ref": "loan-story", "expected_revision": 1, "group": "return-home"},
            "admin",
            str(self.path),
        )
        self.assertEqual(decided["status"], "dispatched")

    # ------------------------------------------------------------------ #
    # Scale
    # ------------------------------------------------------------------ #

    def test_catalogue_scale_meets_latency_budget(self):
        with transaction(self.path) as conn:
            add_tour(conn, "tour-big", days=30)
            for n in range(80):
                add_instrument(conn, f"ins-{n:03d}", "tour-big", "strings", 3 + (n % 20))
                for c in range(2):
                    case_ref = f"case-{n:03d}-{c}"
                    add_case(conn, case_ref, f"ins-{n:03d}", "foam" if c else "wood", 20 + n)
                    add_preference(conn, f"pref-{n:03d}-{c}", case_ref, "岑号", 5 + (n % 5))
                    add_recommendation(
                        conn, f"rec-{n:03d}-{c}", f"pref-{n:03d}-{c}", case_ref
                    )
            body = {
                "ref": "loan-perf", "tour": "tour-big", "performer": "岑号",
                "vehicle_limit_kg": 35, "days_on_road": 1,
                "instruments": [f"ins-{n:03d}" for n in range(80)],
            }
            loan_requests.submit(conn, body, "operator")
            timings = []
            for _ in range(25):
                start = time.perf_counter()
                result = loan_requests.submit(conn, body, "operator")
                timings.append((time.perf_counter() - start) * 1000)
        self.assertEqual(result["revision"], 1)
        self.assertEqual(len(result["suggestions"]), 80)
        timings.sort()
        p95 = timings[int(0.95 * (len(timings) - 1))]
        self.assertLess(p95, 80, f"p95 was {p95:.1f}ms")

    def test_large_catalogue_packs_without_duplicating_cases(self):
        with transaction(self.path) as conn:
            add_tour(conn, "tour-wide", days=30)
            for n in range(10):
                add_instrument(conn, f"wide-{n}", "tour-wide", "strings", 4)
                add_case(conn, f"wide-case-{n}", f"wide-{n}", "foam", 20)
                add_preference(conn, f"wide-pref-{n}", f"wide-case-{n}", "岑号", 8)
                add_recommendation(conn, f"wide-rec-{n}", f"wide-pref-{n}", f"wide-case-{n}")
            result = loan_requests.submit(
                conn,
                {"ref": "loan-wide", "tour": "tour-wide", "performer": "岑号",
                 "vehicle_limit_kg": 200, "days_on_road": 1,
                 "instruments": [f"wide-{n}" for n in range(10)]},
                "operator",
            )
        assigned = [s for s in result["suggestions"] if s["status"] == "assigned"]
        self.assertEqual(len(assigned), 10)
        self.assertEqual(len({s["case"] for s in assigned}), 10)
        for slot in assigned:
            self.assertEqual(slot["mass_kg"], 6)


if __name__ == "__main__":
    unittest.main()
