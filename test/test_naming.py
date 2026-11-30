"""Naming rule: feed names become slugs (article names are uuids now)."""

import pytest

from src.naming import normalised_title, slug


class TestSlug:
    def test_simple_name_is_lowercased(self):
        assert slug("Tagesschau") == "tagesschau"
        assert slug("NDR") == "ndr"
        assert slug("ComputerBase") == "computerbase"

    def test_spaces_and_hyphens_become_underscores(self):
        assert slug("Spiegel Online") == "spiegel_online"
        assert slug("Der-Spiegel") == "der_spiegel"

    def test_accents_are_dropped_and_sharp_s_is_expanded(self):
        assert slug("Süddeutsche Zeitung") == "suddeutsche_zeitung"
        assert slug("Grüße") == "grusse"

    def test_punctuation_collapses_to_one_underscore(self):
        assert slug("  France!!  Info  ") == "france_info"

    def test_a_name_without_any_letter_or_digit_is_rejected(self):
        with pytest.raises(ValueError):
            slug("?!-")
        assert slug("12345") == "12345"


class TestNormalisedTitle:
    def test_collapses_inner_whitespace(self):
        assert normalised_title(" Verschiebung   wegen\n Unwetters ") == "Verschiebung wegen Unwetters"

    def test_handles_missing_title(self):
        assert normalised_title(None) == ""
