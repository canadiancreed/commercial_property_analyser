"""Tests for the door-count regulation report (reporting/regulation_report.py).

Classification is server-side (classify / build_rows) and embedded as JSON; the
page only filters and sorts.
"""
import json
import re

from reporting.regulation_report import (
    RULES,
    RegulationReportGenerator,
    _rule_applies_in,
    band_of,
    classify,
    door_count,
    regulation_tags,
)


def _prop(units=0, floors=2, province="ON", city="Ottawa", ptype="Multi-Family",
          sqft=5000, mli=False, status="active", address="1 Main St"):
    return {
        "address": address, "city": city, "province": province,
        "property_type": ptype, "status": status, "asking_price": 1_000_000,
        "total_sq_ft": sqft, "floors": floors,
        "unit_mix": {"one_br": units, "floors": floors},
        "select_results": [] if mli else None,
    }


def _ids(p):
    return [rule_id for rule_id, _ in classify(p)]


class TestDoorCount:
    def test_sums_every_unit_type(self):
        p = {"unit_mix": {"bachelor": 1, "one_br": 2, "two_br": 3, "three_br": 1,
                          "four_br": 1, "unknown": 2}}
        assert door_count(p) == 10

    def test_missing_or_bad_unit_mix_is_zero(self):
        assert door_count({}) == 0
        assert door_count({"unit_mix": None}) == 0
        assert door_count({"unit_mix": {"one_br": "x", "two_br": None}}) == 0

    def test_bands_split_at_every_threshold(self):
        assert [band_of(n) for n in (1, 2, 3, 4, 5, 6, 7, 9, 10, 250)] == \
            ["1–2", "1–2", "3", "4", "5", "6", "7–9", "7–9", "10+", "10+"]
        assert band_of(0) is None


class TestThresholds:
    def test_commercial_lending_starts_at_5(self):
        assert "fin_commercial" not in _ids(_prop(units=4))
        assert "fin_commercial" in _ids(_prop(units=5))

    def test_gst_rebate_unit_test_starts_at_4(self):
        assert "gst_pbrh" not in _ids(_prop(units=3))
        assert "gst_pbrh" in _ids(_prop(units=4))

    def test_mli_uses_app_eligibility_flag(self):
        # 8 units but not MLI-eligible (e.g. mixed-use over the 30% rule) → no tag.
        assert "cmhc_mli" not in _ids(_prop(units=8, ptype="Mixed-Use", mli=False))
        assert "cmhc_mli" in _ids(_prop(units=8, mli=True))

    def test_ontario_multires_tax_class_starts_at_7(self):
        assert "on_multires_tax" not in _ids(_prop(units=6))
        assert "on_multires_tax" in _ids(_prop(units=7))
        assert "on_multires_tax" not in _ids(_prop(units=12, province="NB"))

    def test_bill23_tags_fewer_than_3_units_in_ontario(self):
        assert "on_bill23" in _ids(_prop(units=2))
        assert "on_bill23" not in _ids(_prop(units=3))
        assert "on_bill23" not in _ids(_prop(units=2, province="NS"))

    def test_rentsafeto_needs_toronto_10_units_and_3_storeys(self):
        assert "on_rentsafeto" in _ids(_prop(units=10, floors=3, city="Toronto"))
        assert "on_rentsafeto" not in _ids(_prop(units=10, floors=2, city="Toronto"))
        assert "on_rentsafeto" not in _ids(_prop(units=9, floors=3, city="Toronto"))
        assert "on_rentsafeto" not in _ids(_prop(units=10, floors=3, city="Ottawa"))

    def test_quebec_6plus_and_nl_4plus_are_province_gated(self):
        assert "qc_6plus" in _ids(_prop(units=6, province="QC"))
        assert "qc_6plus" not in _ids(_prop(units=5, province="QC"))
        assert "nl_4plus" in _ids(_prop(units=4, province="NL"))
        assert "nl_4plus" not in _ids(_prop(units=4, province="NB"))

    def test_building_code_part3_by_storeys_or_footprint(self):
        assert "bldg_part3" in _ids(_prop(floors=4))
        assert "bldg_part3" not in _ids(_prop(floors=3, sqft=9000))      # 3,000 sqft/floor
        assert "bldg_part3" in _ids(_prop(floors=1, sqft=7000))          # > 600 m² footprint
        assert "bldg_part3" in _ids(_prop(floors=6, ptype="Office"))     # applies to any type

    def test_commercial_types_without_units_get_no_unit_rules(self):
        ids = _ids(_prop(units=0, ptype="Retail", floors=1, sqft=3000))
        assert ids == []


class TestApplicability:
    def test_rules_exist_only_in_their_jurisdiction(self):
        assert _rule_applies_in("fin_commercial", "NB", "moncton")
        assert _rule_applies_in("on_multires_tax", "ON", "ottawa")
        assert not _rule_applies_in("on_multires_tax", "QC", "gatineau")
        assert _rule_applies_in("on_rentsafeto", "ON", "toronto")
        assert not _rule_applies_in("on_rentsafeto", "ON", "ottawa")
        assert _rule_applies_in("qc_6plus", "QC", "gatineau")
        assert not _rule_applies_in("nl_4plus", "NS", "halifax")

    def test_build_rows_carries_applicable_and_hits(self):
        row = RegulationReportGenerator().build_rows([_prop(units=7)])[0]
        assert "on_multires_tax" in row["rules"]
        assert "on_multires_tax" in row["applicable"]
        assert "qc_6plus" not in row["applicable"]
        assert row["ppd"] == round(1_000_000 / 7)


class TestRegulationTags:
    def test_tags_carry_display_fields_for_each_hit(self):
        tags = regulation_tags(_prop(units=7))
        names = [t["name"] for t in tags]
        assert "Multi-residential property tax class" in names
        for t in tags:
            assert set(t) == {"name", "jurisdiction", "detail", "confidence", "source"}
            assert t["source"].startswith("https://")

    def test_no_tags_for_small_commercial(self):
        assert regulation_tags(_prop(units=0, ptype="Retail", floors=1, sqft=3000)) == []

    def test_investment_report_row_includes_tags(self):
        from analysis.report_builder import build_report_row
        row = build_report_row(_prop(units=7), {}, {})
        assert [t["name"] for t in row["regulations"]] == \
            [t["name"] for t in regulation_tags(_prop(units=7))]


class TestRender:
    def test_embeds_rows_and_every_rule(self):
        html = RegulationReportGenerator().render([_prop(units=5), _prop(units=0, ptype="Retail")])
        m = re.search(r"const P = (\{.*?\});\n", html, re.DOTALL)
        assert m, "embedded payload not found"
        payload = json.loads(m.group(1))
        assert len(payload["rows"]) == 2
        assert [r["id"] for r in payload["rules"]] == [r["id"] for r in RULES]
        assert all(r["source"].startswith("https://") for r in payload["rules"])

    def test_empty_portfolio_renders(self):
        html = RegulationReportGenerator().render([])
        assert "Regulation <em>Thresholds</em>" in html
