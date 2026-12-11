"""
v6.0.0 — realtor.ca listing pages are read through the realtor_extractor module.

scraping/listing_reader.py is the adapter between that module's output and the
application's listing fields. These tests cover the pure mapping (on a dict shaped
like the module's real output for a mixed-use listing), the reader's failure
handling, the import record, and the price check's use of the reader.

No browser is started and no website is contacted. The tests that run the real
realtor_extractor parser are skipped where that module is not installed.
"""
from datetime import date
from unittest.mock import MagicMock

import pytest

from scraping import listing_reader as lr
from scraping.listing_reader import (
    OUTCOME_BLOCKED, OUTCOME_FOUND, OUTCOME_NOT_FOUND, DEFAULT_SQFT, ListingData,
)

TODAY = date(2026, 12, 10)
URL = "https://www.realtor.ca/real-estate/11111111/10-example-street-west-sampletown"


def _extract(**over):
    """A realtor_extractor listing dict, shaped like its output for a real mixed-use
    listing (realtor.ca's own 'Property Type' says Industrial; the description says
    commercial with residential units above)."""
    data = {
        "source_url": URL,
        "listing_id": "11111111",
        "mls_number": "26000001",
        "address": "10 Example STREET West\nSampletown, Ontario N7M1E3",
        "postal_address": None,
        "price": 3_800_000,
        "price_text": "$3,800,000",
        "time_on_realtor": "2 days ago",
        "units": {"count": 7, "type": "Multi-unit building", "unit_mix": [],
                  "unit_mix_text": None, "summary": "7 units", "confidence": "stated",
                  "basis": "description", "mentions": []},
        "income": {"found": False, "summary": None, "rents": [], "rent_total": None,
                   "noi": None, "cap_rate": None},
        "description": ("A multi-tenant commercial and residential property. The second "
                        "floor offers 7 residential units."),
        "details": {
            "Property Summary": {
                "Property Type": "Industrial", "Building Type": "House", "Title": "Freehold",
                "Land Size": "61.42 X", "Built in": "1899",
                "Annual Property Taxes": "$37,013.58 (CAD)", "Time on REALTOR.ca": "2 days",
            },
            "Building": {"Heating & Cooling": {"Cooling": "Central air conditioning"},
                         "Business": {"Business Type": "Residential (Residential)"}},
            "Land": {"Other Property Information": {"Zoning Description": "UC(CBD)"}},
        },
    }
    data.update(over)
    return data


def _details(**summary):
    return {"Property Summary": summary}


# ── The mapping, on the real-shaped listing ───────────────────────────────────

class TestRealShapedListing:
    def setup_method(self):
        self.l = lr.listing_from_extract(_extract(), TODAY)

    def test_identity_and_price(self):
        assert self.l.outcome == OUTCOME_FOUND and self.l.found
        assert self.l.listing_url == URL
        assert self.l.mls_number == "26000001"
        assert self.l.asking_price == 3_800_000.0

    def test_address_is_split_and_tidied(self):
        assert (self.l.address, self.l.city, self.l.province) == \
            ("10 Example St W", "Sampletown", "ON")

    def test_taxes_come_from_the_tax_field(self):
        assert self.l.property_taxes == 37_013.58

    def test_listing_date_counts_back_from_time_on_site(self):
        assert self.l.listing_date == "2026-12-08"

    def test_no_area_posted_uses_the_default_and_says_so(self):
        assert self.l.total_sq_ft == DEFAULT_SQFT and self.l.sqft_posted is False

    def test_land_size_is_never_taken_as_floor_area(self):
        assert lr.parse_sqft(lr.flatten_details(_extract()["details"])) is None

    def test_no_storeys_field_leaves_floors_blank(self):
        assert self.l.floors is None

    def test_commercial_with_dwellings_is_mixed_use_despite_the_site_label(self):
        assert self.l.property_type == "Mixed-Use"
        assert "Industrial" in self.l.type_basis and "commercial and residential" in self.l.type_basis

    def test_units_without_a_described_mix_go_to_unknown(self):
        assert self.l.units == 7
        assert self.l.unit_mix == {"bachelor": 0, "one_br": 0, "two_br": 0, "three_br": 0,
                                   "four_br": 0, "unknown": 7}
        assert self.l.units_confidence == "stated"


# ── Field parsers ─────────────────────────────────────────────────────────────

class TestParsers:
    def test_flatten_keeps_leaf_values_in_order(self):
        pairs = lr.flatten_details({"A": {"x": "1", "Sub": {"y": "2"}}, "B": {"z": None, "w": " "}})
        assert pairs == [("x", "1"), ("y", "2")]

    @pytest.mark.parametrize("text,expected", [
        ("2,500 sqft", 2500.0),
        ("1,000 - 2,000 sqft", 1500.0),
        ("3200", 3200.0),
        ("100 m2", pytest.approx(1076.39)),
        ("232.26 sq m", pytest.approx(2500.0, abs=1)),
        ("", None), (None, None), ("call agent", None),
    ])
    def test_parse_area(self, text, expected):
        assert lr.parse_area(text) == expected

    @pytest.mark.parametrize("label", ["Square Footage", "Floor Space", "Building Area",
                                       "Total Finished Area", "Size Interior", "Total Building Area"])
    def test_area_labels(self, label):
        assert lr.parse_sqft([(label, "4,200 sqft")]) == 4200.0

    @pytest.mark.parametrize("label", ["Land Size", "Lot Size", "Total Lot Area", "Frontage"])
    def test_land_labels_are_ignored(self, label):
        assert lr.parse_sqft([(label, "8,000 sqft")]) is None

    def test_storeys(self):
        assert lr.parse_storeys([("Storeys", "2")]) == 2
        assert lr.parse_storeys([("Stories", "3.5")]) == 3
        assert lr.parse_storeys([("Number of Floors", "4")]) == 4
        assert lr.parse_storeys([("Storeys", "")]) is None
        assert lr.parse_storeys([("Flooring", "Hardwood")]) is None

    def test_taxes(self):
        assert lr.parse_taxes([("Annual Property Taxes", "$12,450")]) == 12450.0
        assert lr.parse_taxes([("Tax Amount", "8000.50 (CAD)")]) == 8000.5
        assert lr.parse_taxes([("Title", "Freehold")]) is None

    @pytest.mark.parametrize("text,expected", [
        ("3 hours", "2026-12-10"), ("1 day", "2026-12-09"), ("45 days ago", "2026-10-26"),
        ("2 weeks", "2026-11-26"), ("1 month", "2026-11-10"),
        ("9 days", "2026-12-01"), ("7 Days", "2026-12-03"), ("30+ days", "2026-11-10"),
        ("1 year", "2025-12-10"), ("20 minutes", "2026-12-10"),
        ("", "2026-12-10"), (None, "2026-12-10"), ("New", "2026-12-10"),
    ])
    def test_time_on_realtor(self, text, expected):
        assert lr.parse_time_on_realtor(text, TODAY) == expected


class TestAddress:
    def test_structured_postal_address_wins(self):
        pa = {"streetAddress": "5 King St", "addressLocality": "Toronto", "addressRegion": "Ontario"}
        assert lr.split_address("ignored", pa) == ("5 King St", "Toronto", "ON")

    def test_displayed_two_line_address(self):
        assert lr.split_address("129 Principale Street\nThe Nation, Ontario K0A 2M0") == \
            ("129 Principale St", "The Nation", "ON")

    def test_province_already_a_code(self):
        assert lr.split_address("5 King St, Toronto, ON M5H 2N2") == ("5 King St", "Toronto", "ON")

    def test_two_word_province(self):
        assert lr.split_address("44 Kennedy St\nSaint John, New Brunswick E2K1P3") == \
            ("44 Kennedy St", "Saint John", "NB")

    def test_city_and_province_without_a_comma(self):
        assert lr.split_address("9 Main St\nOttawa Ontario") == ("9 Main St", "Ottawa", "ON")

    def test_unit_and_street_with_commas_keep_together(self):
        assert lr.split_address("Unit 4, 20 Front St\nBelleville, Ontario") == \
            ("Unit 4, 20 Front St", "Belleville", "ON")

    def test_no_province_leaves_it_blank(self):
        assert lr.split_address("20 Front St\nBelleville") == ("20 Front St", "Belleville", "")

    def test_empty(self):
        assert lr.split_address("") == ("", "", "")

    def test_neighbourhood_in_brackets_is_dropped_from_the_city(self):
        """realtor.ca: '384 DIVISION STREET / Kingston (East of Sir John A. Blvd), Ontario K7K4A5'."""
        assert lr.split_address(
            "384 DIVISION STREET\nKingston (East of Sir John A. Blvd), Ontario K7K4A5") == \
            ("384 Division St", "Kingston", "ON")

    def test_brackets_holding_a_comma_do_not_break_the_split(self):
        assert lr.split_address("9 Main St\nOttawa (Centretown, West of Bank), Ontario") == \
            ("9 Main St", "Ottawa", "ON")
        assert lr.split_address("9 Main St, Ottawa (Centretown, West of Bank), ON K1A 0B1") == \
            ("9 Main St", "Ottawa", "ON")

    def test_brackets_in_the_structured_address_city(self):
        pa = {"streetAddress": "5 King St", "addressLocality": "Toronto (Bay Street Corridor)",
              "addressRegion": "ON"}
        assert lr.split_address("ignored", pa) == ("5 King St", "Toronto", "ON")

    @pytest.mark.parametrize("raw,clean", [
        ("Kingston (East of Sir John A. Blvd)", "Kingston"),
        ("Kingston(Downtown)", "Kingston"),
        ("St. Catharines (446 - Fairview) (extra)", "St Catharines"),
        ("Quinte West (Trenton", "Quinte West"),
        ("Belleville", "Belleville"), ("", ""), (None, ""),
    ])
    def test_tidy_city(self, raw, clean):
        assert lr.tidy_city(raw) == clean


class TestListingDate:
    """The listing date is today minus the listing's 'Time on REALTOR.ca', never
    simply the day of the import when the listing shows that value."""

    def test_time_on_site_only_in_the_details_table(self):
        """The Kingston listing: the extractor's own field is empty, the value is a
        row of the Property Summary."""
        data = _extract(time_on_realtor=None)
        data["details"] = {**data["details"],
                           "Property Summary": {**data["details"].get("Property Summary", {}),
                                                "Time on REALTOR.ca": "9 days"}}
        listing = lr.listing_from_extract(data, date(2026, 12, 11))
        assert listing.listing_date == "2026-12-02" and listing.listing_date_read is True

    def test_the_extractors_own_field_is_used_when_it_has_a_value(self):
        listing = lr.listing_from_extract(_extract(time_on_realtor="7 days"), TODAY)
        assert listing.listing_date == "2026-12-03" and listing.listing_date_read is True

    def test_no_time_on_site_anywhere_uses_today_and_says_so(self):
        data = _extract(time_on_realtor=None)
        data["details"] = {sec: {k: v for k, v in rows.items() if "REALTOR" not in k}
                           for sec, rows in data["details"].items()}
        listing = lr.listing_from_extract(data, TODAY)
        assert listing.listing_date == "2026-12-10" and listing.listing_date_read is False

    def test_import_record_carries_the_counted_back_date(self):
        data = _extract(time_on_realtor="9 days")
        record, _ = lr.build_import_record(lr.listing_from_extract(data, TODAY), _resolver(), TODAY)
        assert record["listing_date"] == "2026-12-01"

    def test_tidy_street_leaves_short_capitals_alone(self):
        assert lr.tidy_street("12 QUEEN STREET NW") == "12 Queen St NW"
        assert lr.tidy_street("12 Queen St E") == "12 Queen St E"

    def test_province_written_with_an_ampersand(self):
        """realtor.ca: '161 CASEY Street / ST. JOHN'S, Newfoundland & Labrador A1C2H4'.
        The province was not recognised, so the city landed in the street and the
        province name in the city."""
        assert lr.split_address("161 CASEY Street\nST. JOHN'S, Newfoundland & Labrador A1C2H4") == \
            ("161 Casey St", "St Johns", "NL")
        assert lr.split_address("161 Casey St\nSt. John's Newfoundland & Labrador") == \
            ("161 Casey St", "St Johns", "NL")
        pa = {"streetAddress": "161 Casey St", "addressLocality": "ST. JOHN'S",
              "addressRegion": "Newfoundland & Labrador"}
        assert lr.split_address("ignored", pa) == ("161 Casey St", "St Johns", "NL")

    @pytest.mark.parametrize("name", [
        "Alberta", "British Columbia", "Manitoba", "New Brunswick", "Newfoundland & Labrador",
        "Newfoundland and Labrador", "Nova Scotia", "Northwest Territories", "Nunavut",
        "Ontario", "Prince Edward Island", "Quebec", "Québec", "Saskatchewan", "Yukon",
    ])
    def test_every_province_name_splits_off_the_city(self, name):
        street, city, prov = lr.split_address(f"1 Main St\nSometown, {name} A1A1A1")
        assert (street, city) == ("1 Main St", "Sometown") and len(prov) == 2


class TestPortfolioCitySpelling:
    """An import takes the city spelling the portfolio already uses, so the new
    record joins the city's other listings and its rent rates."""

    RECORDS = [{"city": "St Johns", "province": "NL"}, {"city": "St Johns", "province": "NL"},
               {"city": "St. Johns", "province": "NL"}, {"city": "Saint John", "province": "NB"},
               {"city": "Kingston", "province": "ON"}, {"city": "Windsor", "province": "NS"},
               {"city": None, "province": None}]

    def test_punctuation_only_difference_adopts_the_most_used_spelling(self):
        assert lr.portfolio_city("St. John's", "NL", self.RECORDS) == "St Johns"

    def test_capitals_only_difference(self):
        assert lr.portfolio_city("KINGSTON", "ON", self.RECORDS) == "Kingston"

    def test_a_different_city_is_not_merged(self):
        assert lr.portfolio_city("Saint Johns", "NL", self.RECORDS) == "Saint Johns"
        assert lr.portfolio_city("Chatham", "ON", self.RECORDS) == "Chatham"

    def test_same_name_in_another_province_is_not_adopted(self):
        records = [{"city": "windsor", "province": "NS"}]
        assert lr.portfolio_city("Windsor", "ON", records) == "Windsor"

    def test_no_records_or_no_city(self):
        assert lr.portfolio_city("St. John's", "NL", []) == "St. John's"
        assert lr.portfolio_city("", "NL", self.RECORDS) == ""

    def test_adopt_sets_the_listing_city(self):
        listing = lr.listing_from_extract(
            _extract(address="161 CASEY Street\nST. JOHN'S, Newfoundland & Labrador A1C2H4"), TODAY)
        assert listing.city == "St Johns"
        lr.adopt_portfolio_city(listing, self.RECORDS)
        assert (listing.address, listing.city, listing.province) == ("161 Casey St", "St Johns", "NL")


class TestNameCapitals:
    """No street or city is saved all in capitals or all in lower case."""

    @pytest.mark.parametrize("raw,clean", [
        ("ST. JOHN'S", "St Johns"), ("st. john's", "St Johns"), ("St. John's", "St Johns"),
        ("NIAGARA-ON-THE-LAKE", "Niagara-on-the-Lake"), ("niagara-on-the-lake", "Niagara-on-the-Lake"),
        ("Niagara-on-the-Lake", "Niagara-on-the-Lake"), ("Les Îles-de-la-Madeleine", "Les Îles-de-la-Madeleine"),
        ("SAULT STE. MARIE", "Sault Ste Marie"), ("THE NATION", "The Nation"),
        ("St. Marys", "St Marys"), ("St. Catharines", "St Catharines"),
        ("the nation", "The Nation"), ("HEAD OF CHEZZETCOOK", "Head of Chezzetcook"),
        ("L'ASSOMPTION", "LAssomption"), ("TROIS-RIVIÈRES", "Trois-Rivières"),
        ("MCNAB/BRAESIDE", "McNab Braeside"), ("ottawa", "Ottawa"),
        ("Quinte West", "Quinte West"), ("St Marys", "St Marys"), ("McNab", "McNab"),
        ("Kingston (EAST OF SIR JOHN A. BLVD)", "Kingston"),
    ])
    def test_city(self, raw, clean):
        assert lr.tidy_city(raw) == clean

    @pytest.mark.parametrize("raw,clean", [
        ("161 CASEY Street", "161 Casey St"), ("161 casey street e", "161 Casey St E"),
        ("12 MAIN ST", "12 Main St"), ("12 QUEEN STREET NW", "12 Queen St NW"),
        ("UNIT A 20 FRONT ST", "Unit A 20 Front St"), ("45 2ND AVE", "45 2nd Ave"),
        ("12A KING ST W", "12A King St W"), ("100 MCDONALD RD", "100 McDonald Rd"),
        ("5 O'BRIEN CRT", "5 O'Brien Crt"), ("7 McLeod St", "7 McLeod St"),
        ("99 HWY 7", "99 Hwy 7"), ("138 King STREET West", "138 King St W"),
    ])
    def test_street(self, raw, clean):
        assert lr.tidy_street(raw) == clean

    def test_imported_record_has_tidy_names(self):
        data = _extract(address="161 CASEY Street\nST. JOHN'S, Newfoundland & Labrador A1C2H4")
        record, _ = lr.build_import_record(lr.listing_from_extract(data, TODAY), _resolver(), TODAY)
        assert (record["address"], record["city"], record["province"]) == \
            ("161 Casey St", "St Johns", "NL")


class TestStreetConventions:
    """Addresses are saved the way the portfolio writes them."""

    @pytest.mark.parametrize("raw,clean", [
        ("1269/1267 MAIN STREET", "1267-1269 Main St"),
        ("1267/1269 Main St", "1267-1269 Main St"),
        ("1269 / 1267 Main Street West", "1267-1269 Main St W"),
        ("1265/1267/1269 King Road", "1265-1269 King Rd"),
        ("12A/12B Queen Avenue E", "12A-12B Queen Ave E"),
        ("12 1/2 Main Street", "12 1/2 Main St"),           # a fraction, not two numbers
        ("249-255 Division St", "249-255 Division St"),     # already lower first
        ("1269-1267 Main Street", "1267-1269 Main St"),     # a hyphen pair is ordered too
        ("255-249 Division St", "249-255 Division St"),
        ("301-25 King St", "25-301 King St"),
        ("1269 - 1267 Main Street", "1267-1269 Main St"),
        ("1269–1267 King Road", "1267-1269 King Rd"),       # an en dash
        ("12B-12A Queen Ave", "12A-12B Queen Ave"),
        ("427 Princess St & 181-177 Division St", "427 Princess St & 177-181 Division St"),
        ("45-41 Kennedy Street, Saint John", "41-45 Kennedy St, Saint John"),
        ("5-7 10th St", "5-7 10th St"), ("10 2nd Ave", "10 2nd Ave"),
    ])
    def test_house_number_pairs_become_a_range_lower_first(self, raw, clean):
        assert lr.tidy_street(raw) == clean

    @pytest.mark.parametrize("raw,clean", [
        ("10 Elm Street", "10 Elm St"), ("10 Elm Avenue", "10 Elm Ave"), ("10 Elm Road", "10 Elm Rd"),
        ("10 Elm Drive", "10 Elm Dr"), ("10 Elm Boulevard", "10 Elm Blvd"),
        ("10 Elm Crescent", "10 Elm Cres"), ("10 Elm Court", "10 Elm Crt"), ("10 Elm Place", "10 Elm Pl"),
        ("10 Elm Square", "10 Elm Sq"), ("10 Elm Terrace", "10 Elm Terr"), ("10 Elm Circle", "10 Elm Cir"),
        ("10 Elm Parkway", "10 Elm Pkwy"), ("10 Elm Heights", "10 Elm Hts"),
        ("10 Elm Gardens", "10 Elm Gdns"), ("99 Highway 7", "99 Hwy 7"),
        ("10 Elm Lane", "10 Elm Lane"), ("10 Elm St", "10 Elm St"), ("10 Elm St.", "10 Elm St"),
    ])
    def test_street_types_are_abbreviated(self, raw, clean):
        assert lr.tidy_street(raw) == clean

    @pytest.mark.parametrize("raw,clean", [
        ("138 King Street West", "138 King St W"), ("88 Elm Boulevard North", "88 Elm Blvd N"),
        ("290 King St. W.", "290 King St W"), ("33 Queen St E.", "33 Queen St E"),
        ("10 Street NW", "10 St NW"), ("5 Oak Avenue Southwest", "5 Oak Ave SW"),
        ("200 North Service Road", "200 North Service Rd"),   # a compass point in the name stays
    ])
    def test_compass_point_after_the_street_type(self, raw, clean):
        assert lr.tidy_street(raw) == clean

    @pytest.mark.parametrize("raw,clean", [
        ("20 Avenue Road", "20 Avenue Rd"), ("5 Court Lane", "5 Court Lane"),
        ("100 Park Place Mall", "100 Park Place Mall"), ("12 The Boulevard", "12 The Boulevard"),
        ("15 Street Road", "15 Street Rd"), ("1 Main Street Unit 4", "1 Main St Unit 4"),
        ("6 Lakeshore Drive #2", "6 Lakeshore Dr #2"),
        ("427 Princess Street & 177-181 Division Street", "427 Princess St & 177-181 Division St"),
    ])
    def test_only_the_street_type_word_is_shortened(self, raw, clean):
        assert lr.tidy_street(raw) == clean


class TestPriceRoundedUp:
    @pytest.mark.parametrize("posted,saved", [
        (674_900, 675_000.0), (675_000, 675_000.0), (675_001, 676_000.0), (3_800_000, 3_800_000.0),
        (649_999.99, 650_000.0), (500, 1_000.0),
    ])
    def test_up_to_the_next_thousand(self, posted, saved):
        assert lr.round_price_up(posted) == saved

    @pytest.mark.parametrize("bad", [0, -5, None, "675000", True])
    def test_no_usable_price(self, bad):
        assert lr.round_price_up(bad) is None

    def test_listing_and_record_carry_the_rounded_price(self):
        listing = lr.listing_from_extract(_extract(price=674_900), TODAY)
        assert listing.asking_price == 675_000.0 and listing.price_posted == 674_900.0
        record, _ = lr.build_import_record(listing, _resolver(), TODAY)
        assert record["asking_price"] == 675_000.0

    def test_listing_without_a_price(self):
        listing = lr.listing_from_extract(_extract(price=None), TODAY)
        assert listing.asking_price is None and listing.price_posted is None

    def test_price_check_sees_a_rounded_stored_price_as_unchanged(self):
        """Stored $675,000 (rounded on import) against a listing still at $674,900."""
        from scraping.price_comparator import compare, STATUS_SAME
        from scraping.realtor_scraper import FetchResult
        listing = lr.listing_from_extract(_extract(price=674_900), TODAY)
        row = compare(675_000.0, FetchResult(price=listing.asking_price, outcome=OUTCOME_FOUND,
                                             listing_url=URL))
        assert row["status"] == STATUS_SAME and row["delta"] == 0


class TestPropertyType:
    def _t(self, ptype="", btype="", units=None, description=""):
        return lr.map_property_type(_details(**{"Property Type": ptype, "Building Type": btype}),
                                    units or {}, description)[0]

    @pytest.mark.parametrize("ptype,expected", [
        ("Office", "Office"), ("Retail", "Retail"), ("Industrial", "Industrial"),
        ("Hospitality", "Hotel"), ("Multi-family", "Multi-Family"),
    ])
    def test_site_property_type(self, ptype, expected):
        assert self._t(ptype) == expected

    def test_retail_and_office_together(self):
        assert self._t("Retail", "Office") == "Retail-Office"

    def test_plex_named_by_the_units_estimate(self):
        assert self._t("Single Family", "House", {"type": "Triplex", "count": 3,
                                                  "confidence": "stated"}) == "Multi-Family"

    def test_stated_unit_count_makes_a_house_multi_family(self):
        assert self._t("Single Family", "House", {"count": 2, "confidence": "estimated"}) == "Multi-Family"

    def test_single_house_is_left_for_the_user(self):
        assert self._t("Single Family", "House", {"count": 1, "confidence": "assumed"}) is None

    def test_assumed_unit_count_is_not_enough(self):
        assert self._t("Single Family", "House", {"count": 2, "confidence": "assumed"}) is None

    def test_storefront_with_described_apartments_is_mixed_use(self):
        units = {"count": 2, "confidence": "stated",
                 "unit_mix": [{"count": 2, "bedrooms": "1-bedroom"}]}
        assert self._t("Retail", "", units) == "Mixed-Use"

    def test_description_calling_it_mixed(self):
        assert self._t("Office", "", {}, "A mixed-use building downtown.") == "Mixed-Use"
        assert self._t("Retail", "", {}, "Residential & commercial income.") == "Mixed-Use"

    def test_commercial_without_dwellings_stays_commercial(self):
        assert self._t("Retail", "", {"count": 3, "confidence": "stated"},
                       "Three commercial units, fully leased.") == "Retail"

    def test_a_hotel_is_not_turned_into_mixed_use_by_its_rooms(self):
        assert self._t("Hospitality", "", {"count": 20, "confidence": "stated"},
                       "20 bedroom inn with commercial and residential zoning.") == "Hotel"

    def test_vacant_land_is_left_blank(self):
        assert self._t("Vacant Land") is None


class TestUnitMix:
    def test_bedroom_types_map_to_the_app_fields(self):
        units = {"count": 6, "unit_mix": [
            {"count": 1, "bedrooms": "studio"}, {"count": 2, "bedrooms": "1-bedroom"},
            {"count": 1, "bedrooms": "2-bedroom"}, {"count": 1, "bedrooms": "3-bedroom"},
            {"count": 1, "bedrooms": "5-bedroom"}]}
        assert lr.map_unit_mix(units) == {"bachelor": 1, "one_br": 2, "two_br": 1,
                                          "three_br": 1, "four_br": 1, "unknown": 0}

    def test_a_den_counts_as_its_bedroom_number(self):
        assert lr.map_unit_mix({"count": 1, "unit_mix": [{"count": 1, "bedrooms": "1+1-bedroom"}]})["one_br"] == 1

    def test_undescribed_units_fill_unknown_up_to_the_count(self):
        mix = lr.map_unit_mix({"count": 5, "unit_mix": [{"count": 2, "bedrooms": "2-bedroom"},
                                                        {"count": 1, "bedrooms": None}]})
        assert mix["two_br"] == 2 and mix["unknown"] == 3 and sum(mix.values()) == 5

    def test_no_units(self):
        assert sum(lr.map_unit_mix({}).values()) == 0
        assert sum(lr.map_unit_mix(None).values()) == 0


# ── Reading a page ────────────────────────────────────────────────────────────

class _FakeScrapeError(ValueError):
    def __init__(self, msg, blocked=False):
        super().__init__(msg)
        self.blocked = blocked


class _FakeRx:
    """Stands in for the realtor_extractor module."""
    ScrapeError = _FakeScrapeError

    def __init__(self, result=None, error=None):
        self._result, self._error = result, error
        self.opened, self.closed, self.challenge_wait = 0, 0, "unset"
        outer = self

        class RealtorExtractor:
            def __init__(self, challenge_wait=None):
                outer.opened += 1
                outer.challenge_wait = challenge_wait

            def scrape(self, url):
                if outer._error:
                    raise outer._error
                return dict(outer._result, source_url=url)

            def close(self):
                outer.closed += 1
        self.RealtorExtractor = RealtorExtractor

    def normalize_url(self, url):
        if "realtor.ca/real-estate/" not in url or url.startswith("https://evil"):
            raise _FakeScrapeError("That isn't a realtor.ca URL")
        return url

    def parse_html(self, html, url=None):
        if self._error:
            raise self._error
        return dict(self._result)


@pytest.fixture
def fake_rx(monkeypatch):
    def install(result=None, error=None):
        rx = _FakeRx(result if result is not None else _extract(), error)
        monkeypatch.setattr(lr, "_extractor", lambda: rx)
        return rx
    return install


class TestListingReader:
    def test_reads_and_maps_a_listing(self, fake_rx):
        fake_rx()
        with lr.ListingReader() as reader:
            listing = reader.read(URL, TODAY)
        assert listing.found and listing.asking_price == 3_800_000 and listing.city == "Sampletown"

    def test_one_browser_is_shared_and_closed(self, fake_rx):
        rx = fake_rx()
        with lr.ListingReader() as reader:
            reader.read(URL); reader.read(URL); reader.read(URL)
        assert rx.opened == 1 and rx.closed == 1

    def test_no_browser_is_started_until_a_page_is_read(self, fake_rx):
        rx = fake_rx()
        with lr.ListingReader():
            pass
        assert rx.opened == 0 and rx.closed == 0

    def test_challenge_wait_is_passed_to_the_extractor(self, fake_rx):
        rx = fake_rx()
        with lr.ListingReader(challenge_wait=30) as reader:
            reader.read(URL)
        assert rx.challenge_wait == 30

    def test_blocked_by_the_site(self, fake_rx):
        fake_rx(error=_FakeScrapeError("realtor.ca blocked the automated browser (HTTP 403).", blocked=True))
        listing = lr.read_listing(URL)
        assert listing.outcome == OUTCOME_BLOCKED and "blocked" in listing.reason
        assert listing.listing_url == URL and not listing.found

    def test_page_that_is_not_a_listing_is_not_found(self, fake_rx):
        fake_rx(error=_FakeScrapeError("No listing appeared on the page (REALTOR.ca)."))
        assert lr.read_listing(URL).outcome == OUTCOME_NOT_FOUND

    def test_other_failures_cannot_be_checked(self, fake_rx):
        fake_rx(error=RuntimeError("Could not start a browser."))
        listing = lr.read_listing(URL)
        assert listing.outcome == OUTCOME_BLOCKED and "Could not start a browser" in listing.reason

    def test_pasted_page_source(self, fake_rx):
        fake_rx()
        assert lr.read_listing_html("<html>…</html>", URL).found

    def test_pasted_text_that_is_not_a_listing(self, fake_rx):
        fake_rx(error=_FakeScrapeError("This doesn't look like a realtor.ca listing page."))
        assert lr.read_listing_html("hello").outcome == OUTCOME_NOT_FOUND

    def test_url_check(self, fake_rx):
        fake_rx()
        assert lr.check_listing_url(URL) == (URL, "")
        clean, why = lr.check_listing_url("https://evil.example/?x=realtor.ca/real-estate/1/a")
        assert clean == "" and "realtor.ca" in why

    def test_missing_module_says_how_to_install_it(self, monkeypatch):
        import builtins
        real_import = builtins.__import__

        def no_rx(name, *a, **kw):
            if name == "realtor_extractor":
                raise ImportError("No module named 'realtor_extractor'")
            return real_import(name, *a, **kw)
        monkeypatch.setattr(builtins, "__import__", no_rx)
        with pytest.raises(RuntimeError) as err:
            lr.check_listing_url(URL)
        assert "pip install -e" in str(err.value)
        assert lr.read_listing(URL).outcome == OUTCOME_BLOCKED     # read() itself never raises


# ── With the real realtor_extractor parser ────────────────────────────────────

_PAGE = """<html><head><link rel="canonical" href="{url}"></head><body>
<div id="listingAddress">77 Sample ROAD<br>Belleville, Ontario K8N1A1</div>
<div id="MLNumberVal">X9999999</div><div id="listingPriceValue">$649,900</div>
<span class="timeOnRealtorTag">12 days</span>
<div id="propertyDescriptionCon">Legal triplex with 3 self-contained units. Two 2-bedroom
units and one 1-bedroom unit. Rents are 1,500, 1,600, 1,200.</div>
<div class="propertyDetailsSectionCon"><h2 class="propertyDetailsSectionHeader">Property Summary</h2>
 <div class="propertyDetailsSectionContent">
  <div class="propertyDetailsSectionContentSubCon"><div class="propertyDetailsSectionContentLabel">Property Type</div><div class="propertyDetailsSectionContentValue">Multi-family</div></div>
  <div class="propertyDetailsSectionContentSubCon"><div class="propertyDetailsSectionContentLabel">Storeys</div><div class="propertyDetailsSectionContentValue">2</div></div>
  <div class="propertyDetailsSectionContentSubCon"><div class="propertyDetailsSectionContentLabel">Square Footage</div><div class="propertyDetailsSectionContentValue">2,400 sqft</div></div>
  <div class="propertyDetailsSectionContentSubCon"><div class="propertyDetailsSectionContentLabel">Annual Property Taxes</div><div class="propertyDetailsSectionContentValue">$4,321.00 (CAD)</div></div>
 </div></div></body></html>"""


class TestWithTheRealModule:
    @pytest.fixture(autouse=True)
    def _need_module(self):
        pytest.importorskip("realtor_extractor")

    def test_page_source_through_the_real_parser(self):
        listing = lr.read_listing_html(_PAGE.format(url=URL), URL)
        assert listing.found
        assert (listing.address, listing.city, listing.province) == ("77 Sample Rd", "Belleville", "ON")
        assert listing.asking_price == 650_000 and listing.price_posted == 649_900   # rounded up
        assert listing.mls_number == "X9999999"
        assert listing.floors == 2 and listing.total_sq_ft == 2400.0 and listing.sqft_posted
        assert listing.property_taxes == 4321.0
        assert listing.property_type == "Multi-Family"
        assert listing.units == 3
        assert listing.income_summary                     # the stated rents are reported

    def test_real_url_validation_parses_the_host(self):
        assert lr.check_listing_url("www.realtor.ca/real-estate/123/x")[0] == \
            "https://www.realtor.ca/real-estate/123/x"
        assert lr.check_listing_url("https://evil.example/?x=realtor.ca/real-estate/1/a")[0] == ""
        assert lr.check_listing_url("https://www.realtor.ca/map")[0] == ""

    def test_real_parser_rejects_a_page_that_is_not_a_listing(self):
        assert lr.read_listing_html("<html><body>hello</body></html>").outcome == OUTCOME_NOT_FOUND


# ── The import record ─────────────────────────────────────────────────────────

def _resolver(comm_rate=20.0, res_rates=None):
    from analysis.rent_resolver import RentResolver
    comm = MagicMock(); comm.get_rent_per_sqft.return_value = comm_rate
    res = MagicMock(); res.get_rates.return_value = res_rates
    return RentResolver(comm, res, MagicMock())


def _office_listing(**over):
    base = dict(outcome=OUTCOME_FOUND, listing_url=URL, address="10 Example Street West",
                city="Sampletown", province="ON", asking_price=900_000.0, mls_number="26000001",
                floors=2, property_taxes=9_000.0, total_sq_ft=4_000.0, sqft_posted=True,
                listing_date="2026-12-08", property_type="Office", type_basis="Office")
    base.update(over)
    return ListingData(**base)


class TestImportRecord:
    def test_typed_listing_is_analysed_on_import(self):
        record, analysed = lr.build_import_record(_office_listing(), _resolver(), TODAY)
        assert analysed is True
        assert any(r["metric"] == "NOI" for r in record["results"])
        assert record["property_type"] == "Office" and record["analyzed_on"]

    def test_record_carries_the_listing_fields(self):
        record, _ = lr.build_import_record(_office_listing(), _resolver(), TODAY)
        assert (record["address"], record["city"], record["province"]) == \
            ("10 Example Street West", "Sampletown", "ON")
        assert record["asking_price"] == record["original_price"] == 900_000.0
        assert record["mls_number"] == "26000001" and record["property_taxes"] == 9_000.0
        assert record["total_sq_ft"] == 4_000.0 and record["listing_date"] == "2026-12-08"
        assert record["unit_mix"]["floors"] == 2 and record["status"] == "active"
        assert record["listing_url"] == URL

    def test_no_override_is_frozen_on_the_record(self):
        record, _ = lr.build_import_record(_office_listing(), _resolver(), TODAY)
        assert record["expense_ratio"] is None and record["vacancy_rate"] is None

    def test_listing_without_a_type_is_saved_incomplete(self):
        record, analysed = lr.build_import_record(
            _office_listing(property_type=None, type_basis=""), _resolver(), TODAY)
        assert analysed is False and record["results"] == [] and record["analyzed_on"] is None
        assert record["property_type"] is None and record["listing_url"] == URL

    def test_city_without_market_rent_is_not_called_analysed(self):
        record, analysed = lr.build_import_record(_office_listing(), _resolver(comm_rate=None), TODAY)
        assert analysed is False
        assert not any(r["metric"] == "NOI" for r in record["results"])

    def test_multi_family_units_reach_the_record(self):
        listing = _office_listing(property_type="Multi-Family", type_basis="Triplex", units=3,
                                  unit_mix={"two_br": 2, "one_br": 1}, units_confidence="stated",
                                  units_summary="3 units")
        rates = {"bachelor": 900, "one_br": 1200, "two_br": 1500, "three_br": 1800,
                 "four_br": 2100, "unknown": 1400}
        record, analysed = lr.build_import_record(listing, _resolver(res_rates=rates), TODAY)
        assert analysed is True
        assert record["unit_mix"]["two_br"] == 2 and record["unit_mix"]["one_br"] == 1

    def test_no_price_is_saved_incomplete_not_crashed(self):
        record, analysed = lr.build_import_record(_office_listing(asking_price=None), _resolver(), TODAY)
        assert analysed is False and record["asking_price"] == 0

    @pytest.mark.parametrize("over", [
        {}, {"property_type": None, "type_basis": ""}, {"asking_price": None},
        {"units_summary": "7 units", "units_confidence": "stated",
         "income_summary": "Rent $5,762/mo from 3 units"},
        {"sqft_posted": False, "listing_date_read": False},
    ])
    def test_no_note_is_written_on_an_imported_record(self, over):
        """Notes are the owner's: an import never fills them in."""
        record, _ = lr.build_import_record(_office_listing(**over), _resolver(), TODAY)
        assert not record.get("notes")
        assert not hasattr(lr, "import_note")

    def test_stated_rents_are_reported_but_not_applied(self):
        """Advertised rents are shown for the user to enter; the import itself still
        prices income at the market rate, like every other listing."""
        plain, _ = lr.build_import_record(_office_listing(), _resolver(), TODAY)
        stated, _ = lr.build_import_record(
            _office_listing(income_summary="Rent $9,999/mo"), _resolver(), TODAY)
        noi = lambda rec: next(r["value"] for r in rec["results"] if r["metric"] == "NOI")
        assert noi(plain) == noi(stated)
        assert stated["commercial_rent_user_entered"] is False


class TestAlreadyInThePortfolio:
    """A property is already stored when the same street address is stored in the
    same city. Nothing else decides it — not the MLS number, not the listing link."""

    def _listing(self, **over):
        base = dict(address="384 Division St", city="Kingston", province="ON")
        base.update(over)
        return _office_listing(**base)

    @pytest.mark.parametrize("stored_address,stored_city", [
        ("384 Division St", "Kingston"), ("384 Division Street", "Kingston"),
        ("384 DIVISION STREET", "kingston"), ("384 Division St.", "Kingston"),
        ("384 Division St, Kingston, ON", "Kingston"),
    ])
    def test_same_address_and_city_is_a_match(self, stored_address, stored_city):
        records = [{"address": "1 A St", "city": "Kingston", "province": "ON"},
                   {"address": stored_address, "city": stored_city, "province": "ON"}]
        assert lr.find_existing(records, self._listing())["address"] == stored_address

    def test_punctuation_in_the_street_or_city_does_not_hide_a_match(self):
        records = [{"address": "89 OLeary Ave", "city": "St Johns", "province": "NL"}]
        listing = self._listing(address="89 O'Leary Ave", city="St. John's", province="NL")
        assert lr.find_existing(records, listing) is records[0]

    def test_an_inactive_record_at_the_address_still_stops_the_import(self):
        records = [{"address": "384 Division St", "city": "Kingston", "province": "ON",
                    "status": "inactive", "mls_number": "OLD1"}]
        assert lr.find_existing(records, self._listing())["status"] == "inactive"

    @pytest.mark.parametrize("stored", [
        {"address": "384 Division St", "city": "Belleville", "province": "ON"},   # another city
        {"address": "386 Division St", "city": "Kingston", "province": "ON"},     # another number
        {"address": "384 Division St", "city": "Kingston", "province": "NS"},     # another province
        {"address": "384 Princess St", "city": "Kingston", "province": "ON"},     # another street
        {"address": "", "city": "Kingston", "province": "ON"},
    ])
    def test_a_different_property_is_not_a_match(self, stored):
        assert lr.find_existing([stored], self._listing()) is None

    def test_the_mls_number_does_not_decide_it(self):
        """Same MLS number at another address is a different property; a different
        MLS number at the same address is the same property."""
        listing = self._listing(mls_number="26000001")
        elsewhere = [{"address": "1 A St", "city": "Kingston", "province": "ON", "mls_number": "26000001"}]
        assert lr.find_existing(elsewhere, listing) is None
        same_place = [{"address": "384 Division St", "city": "Kingston", "province": "ON", "mls_number": "OTHER"}]
        assert lr.find_existing(same_place, listing) is same_place[0]

    def test_the_listing_link_does_not_decide_it(self):
        listing = self._listing(listing_url=URL)
        elsewhere = [{"address": "1 A St", "city": "Kingston", "province": "ON", "listing_url": URL}]
        assert lr.find_existing(elsewhere, listing) is None
        assert not hasattr(lr, "find_existing_by_url") and not hasattr(lr, "existing_match")

    def test_nothing_to_compare(self):
        assert lr.find_existing([], self._listing()) is None
        assert lr.find_existing([{"address": "384 Division St", "city": "Kingston"}],
                                self._listing(address="")) is None
        assert lr.find_existing([{"address": "384 Division St", "city": "Kingston"}],
                                self._listing(city="")) is None

    def test_message_flags_the_stored_record(self):
        msg = lr.already_imported_message({"address": "384 Division St", "city": "Kingston",
                                           "mls_number": "26000001", "status": "inactive"})
        assert msg.startswith("ALREADY IN THE PORTFOLIO: 384 Division St, Kingston, inactive — same address")
        assert "Import stopped; nothing saved" in msg and "MLS" not in msg


class TestListingUrlPersists:
    def test_survives_reanalysis(self, tmp_path):
        from analysis.analyzer import CommercialPropertyAnalyzer
        from analysis.report_builder import reanalyze_properties
        from data.store import DataStore
        store = DataStore(properties_path=str(tmp_path / "t.db"))
        record, _ = lr.build_import_record(_office_listing(), _resolver(), TODAY)
        store.save_property(record)
        reanalyze_properties(store, _resolver(), CommercialPropertyAnalyzer)
        after = store.load_properties()[0]
        assert after["listing_url"] == URL and not after.get("notes")

    def test_hand_entered_record_has_an_empty_link(self):
        from analysis.analyzer import build_partial_record
        from models.property_input import PropertyInput
        prop = PropertyInput(original_price=1, asking_price=1, total_sq_ft=1, property_taxes=0,
                             down_payment_pct=0.2, interest_rate=0.05, term_years=25)
        assert build_partial_record(prop)["listing_url"] == ""
        assert build_partial_record(prop, existing={"listing_url": URL})["listing_url"] == URL


# ── The price check reads listing pages through the reader ────────────────────

class _FakeReader:
    def __init__(self, by_url):
        self.by_url, self.read_urls, self.closed = by_url, [], False

    def read(self, url):
        self.read_urls.append(url)
        return self.by_url.get(url, ListingData(outcome=OUTCOME_NOT_FOUND, listing_url=url))

    def close(self):
        self.closed = True


def _scraper(reader, candidates=(), search_outcome=OUTCOME_FOUND, search_reason=""):
    from scraping.realtor_scraper import RealtorScraper
    s = RealtorScraper(min_delay=0, max_delay=0, recycle_every=0, listing_reader=reader)
    s.searches = []

    def find(address, city="", province=""):
        s.searches.append(address)
        return list(candidates), (search_outcome if candidates else search_outcome), search_reason
    s.find_listing_urls = find
    return s


A, B, C = (f"https://www.realtor.ca/real-estate/{n}/1-main-st-ottawa" for n in (300, 200, 100))


class TestPriceCheck:
    def _found(self, url, price):
        return ListingData(outcome=OUTCOME_FOUND, listing_url=url, asking_price=price)

    def test_price_comes_from_the_reader(self):
        reader = _FakeReader({A: self._found(A, 450_000.0)})
        res = _scraper(reader, [A]).fetch_price("1 Main St", "Ottawa", "ON")
        assert (res.outcome, res.price, res.listing_url) == (OUTCOME_FOUND, 450_000.0, A)

    def test_stale_relistings_fall_through_to_the_next_candidate(self):
        reader = _FakeReader({B: self._found(B, 399_000.0)})          # A is gone
        res = _scraper(reader, [A, B, C]).fetch_price("1 Main St", "Ottawa", "ON")
        assert res.price == 399_000.0 and res.listing_url == B
        assert reader.read_urls == [A, B]

    def test_only_the_first_three_candidates_are_tried(self):
        urls = [f"https://www.realtor.ca/real-estate/{n}/1-main-st-ottawa" for n in range(9, 4, -1)]
        reader = _FakeReader({})
        res = _scraper(reader, urls).fetch_price("1 Main St", "Ottawa", "ON")
        assert res.outcome == OUTCOME_NOT_FOUND and len(reader.read_urls) == 3
        assert "no longer show a listing" in res.reason

    def test_blocked_stops_the_lookup(self):
        reader = _FakeReader({A: ListingData(outcome=OUTCOME_BLOCKED, reason="blocked (HTTP 403)")})
        res = _scraper(reader, [A, B]).fetch_price("1 Main St", "Ottawa", "ON")
        assert res.outcome == OUTCOME_BLOCKED and res.reason == "blocked (HTTP 403)"
        assert reader.read_urls == [A]

    def test_listing_without_a_price_cannot_be_compared(self):
        reader = _FakeReader({A: self._found(A, None)})
        res = _scraper(reader, [A]).fetch_price("1 Main St", "Ottawa", "ON")
        assert res.outcome == OUTCOME_BLOCKED and "no price was read" in res.reason

    def test_search_finding_nothing_is_passed_through(self):
        reader = _FakeReader({})
        s = _scraper(reader, [], OUTCOME_NOT_FOUND, "search returned no realtor.ca links")
        res = s.fetch_price("1 Main St", "Ottawa", "ON")
        assert res.outcome == OUTCOME_NOT_FOUND and "no realtor.ca links" in res.reason
        assert reader.read_urls == []

    def test_stored_link_is_read_without_searching(self):
        reader = _FakeReader({A: self._found(A, 500_000.0)})
        s = _scraper(reader, [B])
        res = s.fetch_price("1 Main St", "Ottawa", "ON", listing_url=A)
        assert res.price == 500_000.0 and s.searches == [] and reader.read_urls == [A]

    def test_dead_stored_link_falls_back_to_the_search(self):
        reader = _FakeReader({B: self._found(B, 480_000.0)})          # stored link A is gone
        s = _scraper(reader, [A, B])
        res = s.fetch_price("1 Main St", "Ottawa", "ON", listing_url=A)
        assert res.price == 480_000.0 and res.listing_url == B
        assert s.searches == ["1 Main St"] and reader.read_urls == [A, B]   # A not read twice

    def test_result_feeds_the_price_comparison(self):
        from scraping.price_comparator import compare, STATUS_DROPPED
        reader = _FakeReader({A: self._found(A, 450_000.0)})
        row = compare(500_000, _scraper(reader, [A]).fetch_price("1 Main St", "Ottawa", "ON"))
        assert row["status"] == STATUS_DROPPED and row["delta"] == -50_000

    def test_scraper_no_longer_reads_listing_pages_itself(self):
        from scraping import realtor_scraper as rs
        for gone in ("fetch_listing", "_read_price", "_read_address", "_is_blocked"):
            assert not hasattr(rs.RealtorScraper, gone)
        for gone in ("PRICE_SELECTORS", "ADDRESS_SELECTORS", "ListingData", "_parse_price"):
            assert not hasattr(rs, gone)
