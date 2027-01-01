import pytest
from models.property_input import UnitMix, PropertyInput
from models.report_row import ReportRow


class TestUnitMix:
    def test_total_units_zero(self):
        mix = UnitMix()
        assert mix.total_units == 0

    def test_total_units_sum(self):
        mix = UnitMix(bachelor=1, one_br=2, two_br=3, three_br=1, four_br=0, unknown=1)
        assert mix.total_units == 8

    def test_unit_types_returns_six_tuples(self):
        mix = UnitMix(one_br=3, two_br=2)
        types = mix.unit_types()
        assert len(types) == 6
        keys = [t[0] for t in types]
        assert "bachelor" in keys
        assert "four_br" in keys

    def test_unit_types_count_and_override(self):
        mix = UnitMix(one_br=5, one_br_rent=900.0)
        types = dict((k, (c, r)) for k, c, r in mix.unit_types())
        assert types["one_br"] == (5, 900.0)
        assert types["bachelor"] == (0, None)

    def test_floors_default(self):
        assert UnitMix().floors == 1

    def test_floors_explicit(self):
        assert UnitMix(floors=4).floors == 4


class TestPropertyInput:
    def _make(self, **kwargs):
        defaults = dict(
            original_price=500_000, asking_price=480_000,
            total_sq_ft=5000, property_taxes=7500,
            down_payment_pct=0.25, interest_rate=0.055,
            term_years=25, hold_years=10,
        )
        defaults.update(kwargs)
        return PropertyInput(**defaults)

    def test_basic_creation(self):
        p = self._make()
        assert p.asking_price == 480_000
        assert p.down_payment_pct == 0.25

    def test_defaults(self):
        p = self._make()
        assert p.status == "active"
        # no override → the field stays blank; the applied ratio is the configured
        # 'untyped' one (no property_type)
        assert p.expense_ratio is None
        assert p.expense_ratio_applied == pytest.approx(0.40)
        assert p.lease_type == "Normal"
        assert p.construction_cost == 0.0
        assert p.hotel_rooms == 0

    def test_optional_fields_none(self):
        p = self._make()
        assert p.annual_rent is None
        assert p.city is None
        assert p.unit_mix is None

    def test_annual_rent_set(self):
        p = self._make(annual_rent=60_000)
        assert p.annual_rent == 60_000

    def test_unit_mix_attached(self):
        mix = UnitMix(two_br=4)
        p = self._make(unit_mix=mix)
        assert p.unit_mix.total_units == 4

    def test_hotel_fields(self):
        p = self._make(hotel_rooms=30, hotel_adr=120.0, hotel_occupancy=0.70)
        assert p.hotel_rooms == 30
        assert p.hotel_adr == 120.0
        assert p.hotel_occupancy == 0.70

    def test_industrial_fields(self):
        p = self._make(
            ind_warehouse_sqft=8000, ind_office_sqft=1000,
            ind_dock_doors=2, ind_clear_height_ft=24
        )
        assert p.ind_warehouse_sqft == 8000
        assert p.ind_dock_doors == 2


# ── Expense ratio defaults (bug #6 fix) ──────────────────────────────────────

class TestExpenseRatioDefaults:

    def _prop(self, **kwargs):
        base = dict(
            original_price=500_000, asking_price=500_000,
            total_sq_ft=5_000, property_taxes=8_000,
            down_payment_pct=0.25, interest_rate=0.055, term_years=25,
        )
        base.update(kwargs)
        return PropertyInput(**base)

    # ── per-type ratios come from the `expense_ratios` config document ───────
    # (v5.11.0) `expense_ratio` is the per-listing override only and stays None;
    # `expense_ratio_applied` is the ratio the listing is analysed at.

    @staticmethod
    def _cfg():
        from analysis.expense_ratio_config import load_expense_ratio_config
        return load_expense_ratio_config()

    def test_no_override_leaves_field_blank(self):
        """The model must NOT write a default into the override field — that is what
        froze the ratio on the record before v5.11.0."""
        p = self._prop(property_type="Hotel")
        assert p.expense_ratio is None
        assert p.expense_ratio_source == "type default"

    def test_hotel_defaults_above_60pct(self):
        """Hotel must default to ≥ 0.60 (STR/CoStar 2023: full-service ~63%)."""
        assert self._prop(property_type="Hotel").expense_ratio_applied >= 0.60

    @pytest.mark.parametrize("ptype", ["Office", "Retail", "Industrial", "Retail-Office",
                                       "Multi-Family", "Residential", "Hotel"])
    def test_type_ratio_comes_from_config(self, ptype):
        assert self._prop(property_type=ptype).expense_ratio_applied == pytest.approx(
            self._cfg()["by_type"][ptype.lower()])

    def test_mixed_use_has_no_building_wide_ratio(self):
        """Mixed-Use is computed per component (MixedUseComponents), so it has no entry
        of its own; the model-level figure is only the 'untyped' placeholder."""
        assert "mixed-use" not in self._cfg()["by_type"]
        assert self._prop(property_type="Mixed-Use").expense_ratio_applied == pytest.approx(
            self._cfg()["untyped"])

    def test_unknown_type_falls_back_to_untyped(self):
        """An unrecognised property type uses the configured 'untyped' ratio."""
        p = self._prop(property_type="Warehouse")
        assert p.expense_ratio_applied == pytest.approx(self._cfg()["untyped"])
        assert p.expense_ratio_source == "no type set"

    def test_no_property_type_falls_back_to_untyped(self):
        assert self._prop().expense_ratio_applied == pytest.approx(self._cfg()["untyped"])

    # ── NNN lease overrides property type ────────────────────────────────────

    def test_nnn_lease_overrides_hotel_default(self):
        """NNN with the listing's own rent wins over the type default, even for hotels."""
        prop = self._prop(property_type="Hotel", lease_type="NNN",
                          commercial_rent=60_000, commercial_rent_user_entered=True)
        assert prop.expense_ratio_applied == pytest.approx(self._cfg()["nnn"])
        assert prop.expense_ratio_source == "NNN lease"

    def test_nnn_lease_overrides_office_default(self):
        prop = self._prop(property_type="Office", lease_type="NNN",
                          commercial_rent=60_000, commercial_rent_user_entered=True)
        assert prop.expense_ratio_applied == pytest.approx(self._cfg()["nnn"])

    # ── explicit value is never overridden ────────────────────────────────────

    def test_explicit_value_not_overridden_for_hotel(self):
        """An explicitly supplied expense_ratio must never be replaced by a type default."""
        prop = self._prop(property_type="Hotel", expense_ratio=0.55)
        assert prop.expense_ratio == pytest.approx(0.55)
        assert prop.expense_ratio_applied == pytest.approx(0.55)
        assert prop.expense_ratio_source == "override"

    def test_explicit_value_not_overridden_for_nnn(self):
        prop = self._prop(lease_type="NNN", expense_ratio=0.12)
        assert prop.expense_ratio_applied == pytest.approx(0.12)

    def test_explicit_zero_not_overridden(self):
        """expense_ratio=0.0 is a valid explicit value and must not be replaced."""
        prop = self._prop(expense_ratio=0.0)
        assert prop.expense_ratio_applied == pytest.approx(0.0)
        assert prop.expense_ratio_source == "override"


class TestReportRow:
    def test_to_dict(self):
        row = ReportRow("Cap Rate", "7.50%", "GOOD")
        d = row.to_dict()
        assert d == {"metric": "Cap Rate", "value": "7.50%", "grade": "GOOD"}

    def test_str_format(self):
        row = ReportRow("Cap Rate", "7.50%", "GOOD")
        s = str(row)
        assert "Cap Rate" in s
        assert "7.50%" in s
        assert "GOOD" in s

    def test_str_pads_metric(self):
        row = ReportRow("X", "Y", "Z")
        s = str(row)
        # metric field padded to 25 chars
        assert s.startswith("X" + " " * 24)

    def test_grade_empty(self):
        row = ReportRow("Note", "some text", "")
        assert row.to_dict()["grade"] == ""
