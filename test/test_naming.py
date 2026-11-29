"""Naming rules: feed slugs, article ids and file stems."""

from datetime import datetime, timezone, timedelta

import pytest

from src.naming import article_id, file_stem, normalised_title, slug

CES = timezone(timedelta(hours=2))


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


class TestArticleId:
    def test_worked_example_from_the_vision(self):
        # 'Tagesschau' -> base64 'VGFnZXNzY2hhdQ==' -> first 12 characters.
        assert article_id("Tagesschau") == "VGFnZXNzY2hh"

    def test_slash_in_base64_becomes_zero(self):
        # 'Der Chef?' -> 'RGVyIENoZWY/'
        assert article_id("Der Chef?") == "RGVyIENoZWY0"

    def test_padding_becomes_zero(self):
        # 'a+b=c' -> 'YStiPWM='
        assert article_id("a+b=c") == "YStiPWM0"

    def test_id_stays_short_and_never_path_hostile(self):
        titles = ["Tagesschau", "Köln/Bonn", "ÆØÅ test", "a+b=c", "Überraschung: 50% mehr!",
                  "Ich weiß, was du tust", "Ein sehr langer Titel mit vielen Wörtern und Ziffern 1234",
                  "??", "emoji 🎉 im Titel"]
        for title in titles:
            value = article_id(title)
            assert len(value) <= 12, title
            assert not (set(value) & set("+/= /\\\\")), title

    def test_a_very_short_title_gives_a_shorter_id(self):
        # The rule keeps the first 12 characters, it does not pad.
        assert article_id("Hi") == "SGk0"
        assert article_id("Der Chef?") == "RGVyIENoZWY0"

    def test_an_empty_title_gives_an_empty_id(self):
        # Degenerate feed data: the spec defines the id as a function of the title.
        assert article_id("") == ""
        assert article_id("   ") == ""

    def test_whitespace_variants_share_one_id(self):
        assert article_id("  Titel  A\n") == article_id("Titel A")

    def test_different_titles_differ(self):
        assert article_id("Tagesschau") != article_id("tagesschau")


class TestNormalisedTitle:
    def test_collapses_inner_whitespace(self):
        assert normalised_title(" Verschiebung   wegen\n Unwetters ") == "Verschiebung wegen Unwetters"

    def test_handles_missing_title(self):
        assert normalised_title(None) == ""


class TestFileStem:
    def test_format_uses_a_dash_not_a_colon(self):
        published = datetime(2026, 11, 28, 17, 30, tzinfo=CES)
        assert file_stem(published, "Tagesschau") == "2026-11-28 17-30 VGFnZXNzY2hh"

    def test_the_stem_uses_the_wall_clock_of_the_moment_it_is_given(self):
        # Nothing is converted here: rss_reader keeps the feed offset and main
        # passes item.published straight through, so the feed time reaches the name.
        summer = datetime(2026, 6, 28, 17, 30, tzinfo=CES)
        assert file_stem(summer, "Tagesschau").startswith("2026-06-28 17-30")
        assert file_stem(summer.astimezone(timezone.utc), "Tagesschau").startswith("2026-06-28 15-30")

    def test_no_illegal_windows_characters(self):
        published = datetime(2026, 11, 28, 7, 5, tzinfo=CES)
        stem = file_stem(published, "Der Chef? / Wer?")
        assert not (set(stem) & set(':*?"<>|'))
        assert stem.startswith("2026-11-28 07-05 ")
