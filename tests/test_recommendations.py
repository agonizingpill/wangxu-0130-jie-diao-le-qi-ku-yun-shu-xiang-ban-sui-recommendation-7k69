"""Business and revision contract for 装箱推荐."""
from domain import recommendations
from runtime.errors import BusinessError
from tests.support import BusinessCase


class RecommendationsTests(BusinessCase):
    kind = 'recommendations'

    def test_seeded_record_applies_domain_rules(self):
        row = recommendations.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(row["status"], "current")
        self.assertEqual(row["revision"], 1)
        for field, expected in {'rank': 1, 'score': 100}.items():
            self.assertEqual(row[field], expected, field)

    def test_dirty_input_domain_branch(self):
        value = recommendations.apply(self.conn, {**self.payload, **{'approved': False}, "ref": "dirty"}, "operator")
        for field, expected in {'score': 35}.items():
            self.assertEqual(value[field], expected)

    def test_rejects_field_of_wrong_type(self):
        payload = {**self.payload, "ref": "wrong-type", 'preference_key': None}
        with self.assertRaises(BusinessError) as failure:
            recommendations.apply(self.conn, payload, "operator")
        self.assertEqual(failure.exception.status, 400)
        self.assertIsNone(recommendations.current(self.conn, "wrong-type"))

    def test_stale_editor_does_not_replace_current_revision(self):
        with self.assertRaises(BusinessError) as failure:
            recommendations.apply(self.conn, self.payload, "operator")
        self.assertEqual(failure.exception.code, "stale_revision")
        self.assertEqual(recommendations.current(self.conn, self.payload["ref"])["revision"], 1)

    def test_revision_chain_retains_source_and_paginates(self):
        ref = self.payload["ref"]
        row = recommendations.apply(self.conn, {**self.payload, "expected_revision": 1, "source": "proof review"}, "operator")
        self.assertEqual((row["revision"], row["prior"], row["source"]), (2, 1, "proof review"))
        history = recommendations.history(self.conn, {"ref": ref, "before_revision": 2, "limit": 1}, "operator")
        self.assertEqual([previous["revision"] for previous in history["revisions"]], [1])
        entries = recommendations.available(self.conn, {"limit": 1}, "viewer")
        self.assertEqual(entries["after"], ref)
        self.assertFalse(recommendations.available(self.conn, {"after": ref}, "viewer")["entries"])

    def test_withdrawal_closes_reference_and_erases_public_fields(self):
        ref = self.payload["ref"]
        result = recommendations.withdraw(self.conn, {"ref": ref, "expected_revision": 1, "reason": "source withdrawn"}, "admin")
        self.assertEqual(result["revision"], 2)
        self.assertEqual(recommendations.inspect(self.conn, {"ref": ref}, "viewer")["status"], "unavailable")
        self.assertEqual(recommendations.available(self.conn, {}, "viewer")["entries"], [])
        with self.assertRaises(BusinessError) as failure:
            recommendations.apply(self.conn, {**self.payload, "expected_revision": 2}, "operator")
        self.assertEqual(failure.exception.code, "withdrawn")

    def test_stale_parent_hides_derived_record(self):
        from domain import preferences
        reference = self.payload['preferences']
        preferences.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "field correction"}, "admin")
        inspected = recommendations.inspect(self.conn, {"ref": self.payload["ref"]}, "viewer")
        self.assertEqual(inspected, {"ref": self.payload["ref"], "revision": 1, "status": "unavailable"})
        self.assertEqual(recommendations.available(self.conn, {}, "viewer")["entries"], [])

    def test_live_domain_outcome(self):
        from domain import tour_freight

        result = tour_freight.packing_plan(self.conn, {'tour': 'tour-winter', 'performer': '岑号', 'vehicle_limit_kg': 40, 'days_on_road': 8, 'preference_age_days': 30}, "viewer")
        for field, expected in {'status': 'packed', 'total_mass_kg': 20, 'unpacked': []}.items():
            self.assertEqual(result[field], expected, field)

    def test_live_dirty_request(self):
        from domain import tour_freight

        result = tour_freight.packing_plan(self.conn, {'tour': 'tour-winter', 'performer': '岑号', 'vehicle_limit_kg': 18, 'days_on_road': 8, 'preference_age_days': 30}, "viewer")
        for field, expected in {'status': 'requires_review', 'cases': [], 'unpacked': ['horn-7']}.items():
            self.assertEqual(result[field], expected, field)

    def test_source_change_for_live_command(self):
        from domain import tour_freight
        from domain.seed import MODULES, samples

        first_name = next(iter(MODULES))
        source = MODULES[first_name]
        reference = samples()[first_name]["ref"]
        source.withdraw(self.conn, {"ref": reference, "expected_revision": 1, "reason": "retracted"}, "admin")
        result = tour_freight.packing_plan(self.conn, {'tour': 'tour-winter', 'performer': '岑号', 'vehicle_limit_kg': 40, 'days_on_road': 8, 'preference_age_days': 30}, "viewer")
        self.assertNotEqual(result, {'status': 'packed', 'total_mass_kg': 20, 'unpacked': []})
        self.assertNotEqual(result['status'], 'packed')

    def test_knapsack_picks_at_most_one_case_for_each_instrument(self):
        from domain.tour_freight import Load, fit
        options = {'i1': [Load('wood1','i1',20,1.8,(1,)), Load('foam1','i1',12,1.5,(1,))],
                   'i2': [Load('foam2','i2',15,1.6,(1,))]}
        picked = fit(options, 30)
        self.assertEqual([item.case for item in picked], ['foam1','foam2'])
        self.assertEqual(sum(item.mass for item in picked), 27)

    def test_damage_report_immediately_blocks_packed_case(self):
        from domain import tour_freight
        body = {'tour':'tour-winter','performer':'岑号','vehicle_limit_kg':40}
        self.assertEqual(tour_freight.packing_plan(self.conn, body, 'viewer')['status'], 'packed')
        notice = {'case':'case-7','incident':'damage-1','reason':'foam seam pulled'}
        self.assertEqual(tour_freight.mark_damage(self.conn, notice, 'operator')['status'], 'blocked_for_transport')
        self.assertEqual(tour_freight.mark_damage(self.conn, notice, 'operator')['incident'], 'damage-1')
        self.assertEqual(tour_freight.packing_plan(self.conn, body, 'viewer')['cases'], [])
