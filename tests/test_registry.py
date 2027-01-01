"""registry.py on a tiny made-up extract of the aircraft database."""
import gzip

import pytest

import registry
from online import Answer

ROWS = """\
89900E;B-16740;B77W;00;BOEING 777-300ER;;;
8880E6;VN-A888;A359;00;AIRBUS A-350-900;;;
000001;D-ELTA;C172;00;CESSNA 172 Skyhawk;;;
000002;D-CONF;C172;00;CESSNA 172 Skyhawk;;;
000003;D-CONF;P28A;00;PIPER PA-28;;;
000004;N123AB;C172;00;CESSNA 172 Skyhawk;;;
000005;C172;C172;00;CESSNA 172 Skyhawk;;;
000006;2-SAJD;A320;00;AIRBUS A-320;;;
000007;ZS-AJD;B738;00;BOEING 737-800;;;
000008;16740;C172;00;;;;
000009;N08LE;C172;00;;;;
00000A;OO-ABC;A321;00;AIRBUS A-321neo;;;
00000B;D-AXYZ;A359;00;AIRBUS A-350-900;;;
00000C;B-7378;B738;00;BOEING 737-800;;;
00000D;A350;ZZZZ;00;;;;
00000E;;A359;00;;;;
00000F;VN-A999;;00;;;;
000010;TWR;GND;00;;;;
000011;B-18740;A333;00;AIRBUS A-330-300;;;
"""


def make_database(folder, rows=ROWS):
    source, target = folder / "aircraft.csv.gz", folder / "aircraft.sqlite"
    with gzip.open(source, "wt", encoding="utf-8") as out:
        out.write(rows)
    registry.build(str(source), str(target), minimum=1)
    return target


class FakeOnline:
    def __init__(self, **answers):
        self.answers = {k.replace("_", "-"): v for k, v in answers.items()}
        self.asked = []

    def lookup(self, registration):
        self.asked.append(registration)
        return self.answers.get(registration)


@pytest.fixture(scope="module")
def database(tmp_path_factory):
    opened = registry.Registry(str(make_database(tmp_path_factory.mktemp("db"))))
    yield opened
    opened.close()


def match(database, *readings, online=None):
    readings = [r if isinstance(r, tuple) else (r, 0.99) for r in readings]
    return registry.match(database, readings, online)


def found(result):
    return result.status, result.registration, result.type


def test_match_and_official_spelling(database):
    for text in ("VN-A888", "vn a888", "VNA888", "VN - A888", "VN–A888"):
        result = match(database, text)
        assert found(result) == ("found", "VN-A888", "A359"), text
        assert result.name == "Airbus A350-900" and result.reason == ""


def test_registration_among_other_words_and_artwork(database):
    result = match(database, "HELLO KITTY", "AIRBUS A350 VN-A888", "A350", "EVA AIR")
    assert found(result) == ("found", "VN-A888", "A359")


def test_not_inside_a_word(database):
    assert match(database, "XXVNA888XX").reason == registry.NOT_FOUND


def test_the_first_character_read_as_8(database):
    assert found(match(database, "8-16740")) == ("found", "B-16740", "B77W")
    assert found(match(database, "8-16740", online=FakeOnline())) == ("found", "B-16740", "B77W")


@pytest.mark.parametrize("text", ["16740", "DELTA", "C172", "C-172", "A350", "B77", "XYZ"])
def test_never_accepted(database, text):
    online = FakeOnline()
    result = match(database, text, online=online)
    assert (result.status, result.reason) == ("review", registry.NOT_FOUND)
    assert online.asked == []


def test_all_letters_need_the_dash(database):
    assert found(match(database, "D-ELTA")) == ("found", "D-ELTA", "C172")
    assert match(database, "DEL-TA").status == "review"  # dash in the wrong place


def test_a_plain_word_is_not_turned_into_a_number(database):
    assert match(database, "NOBLE").reason == registry.NOT_FOUND


def test_the_dash_tells_look_alikes_apart(database):
    assert found(match(database, "2-SAJD")) == ("found", "2-SAJD", "A320")
    assert found(match(database, "ZS-AJD")) == ("found", "ZS-AJD", "B738")
    assert found(match(database, "25-AJD")) == ("found", "ZS-AJD", "B738")


def test_look_alike_needs_a_high_score_without_a_dash(database):
    assert match(database, ("2SAJD", 0.89)).reason == registry.UNCLEAR  # or ZS-AJD
    assert found(match(database, ("2SAJD", 0.99))) == ("found", "2-SAJD", "A320")


def test_two_candidates_for_a_misread_are_unclear(database):
    assert match(database, "25AJD").reason == registry.UNCLEAR


def test_dashed_digits_are_never_looked_up_online(database):
    online = FakeOnline()
    assert match(database, "08-0001", online=online).reason == registry.NOT_FOUND
    assert online.asked == []


def test_low_score(database):
    assert match(database, ("VN-A888", 0.6)).reason == registry.UNCLEAR
    assert match(database, ("8-16740", 0.6)).reason == registry.UNCLEAR
    assert match(database, ("VN-A888", 0.5)).reason == registry.UNCLEAR
    assert match(database, ("VN-A888", 0.3)).reason == registry.UNCLEAR


@pytest.mark.parametrize("text", ["B.16740", "B=16740"])
def test_a_dot_or_equals_sign_is_a_dash(database, text):
    assert found(match(database, text)) == ("found", "B-16740", "B77W")
    assert registry.candidate(database, text, 1).text == "B-16740"


@pytest.mark.parametrize("text", ["8.16740", "1234.5", "B.167.40", "B..16740", "VN-A8.88"])
def test_a_dot_in_a_number_or_junk_is_not_a_dash(database, text):
    assert registry.candidate(database, text, 1) is None


def test_a_model_name_is_not_a_chinese_registration(database):
    assert found(match(database, "B-7378")) == ("found", "B-7378", "B738")
    assert match(database, "B7378").status == "review"


def test_the_same_one_twice_counts_once(database):
    result = match(database, ("VN-A888", 0.6), ("VNA888", 0.97))
    assert found(result) == ("found", "VN-A888", "A359")


def test_several_registrations(database):
    assert match(database, "VN-A888", "B-16740").reason == registry.SEVERAL
    assert match(database, "VN-A888", ("B-16740", 0.6)).reason == registry.SEVERAL
    assert match(database, "VN-A888", ("B-16740", 0.3)).status == "found"


@pytest.mark.parametrize("agreeing", [3, 4, 5])
def test_a_weak_reading_confirmed_by_its_ending(database, agreeing):
    result = match(database, ("VN-A888", 0.45, agreeing), ("888", 1.0, None))
    assert found(result) == ("found", "VN-A888", "A359")
    assert found(match(database, ("VN-A888", 0.35, agreeing), "888")) == found(result)


def test_a_doubtful_reading_above_the_other_score_confirmed(database):
    assert match(database, ("VN-A888", 0.6, 4), ("888", 1.0)).status == "found"


@pytest.mark.parametrize("readings", [
    [("VN-A888", 0.45, 2), ("888", 1.0)],                      # too few agree
    [("VN-A888", 0.45, None), ("888", 1.0)],
    [("VN-A888", 0.45), ("888", 1.0)],
    [("VN-A888", 0.45, 4), ("888", 0.89)],                     # the ending is doubtful
    [("VN-A888", 0.45, 4), ("88", 1.0)],                       # too short
    [("VN-A888", 0.45, 4), ("889", 1.0)],                      # not its end
    [("VN-A888", 0.45, 4), ("B-16740", 0.45, 4), ("888", 1.0)],  # two candidates
    [("VN-A888", 0.45, 4), ("B-16740", 0.3), ("888", 1.0)],
    [("888", 1.0, 7)],                                         # the ending alone
    [("VN-A888", 0.45, 4), ("888", 1.0), ("VN-A123", 0.95, 7)],  # another, not listed
])
def test_a_weak_reading_that_is_not_confirmed(database, readings):
    assert match(database, *readings).status == "review"


@pytest.mark.parametrize("registration,end", [
    ("VN-A321", "321"), ("VN-A320", "320"), ("VN-A350", "350"), ("VN-B787", "787"),
    ("VN-A321", "A321"), ("VN-A900", "900")])
def test_a_model_number_does_not_confirm(tmp_path, registration, end):
    opened = registry.Registry(str(make_database(
        tmp_path, f"000001;{registration};A321;00;AIRBUS A-321;;;\n")))
    result = match(opened, (registration, 0.45, 4), (end, 1.0))
    opened.close()
    assert result.status == "review"


def test_a_look_alike_is_not_confirmed(database):
    assert match(database, ("2SAJD", 0.45, 4), ("AJD", 1.0)).reason == registry.UNCLEAR
    assert match(database, ("8-16740", 0.45, 4), ("740", 1.0)).reason == registry.UNCLEAR


def test_an_ending_leaves_several_registrations(database):
    result = match(database, "VN-A888", "B-16740", "888")
    assert result.reason == registry.SEVERAL


def matches(database, *readings):
    readings = [r if isinstance(r, tuple) else (r, 0.99) for r in readings]
    return registry.matches(database, readings)


def test_matches_takes_several_sure_registrations(database):
    assert [found(r) for r in matches(database, "VN-A888", "B-16740")] == [
        ("found", "VN-A888", "A359"), ("found", "B-16740", "B77W")]
    result, = matches(database, "VN-A888", ("B-16740", 0.6))  # one is doubtful
    assert result.reason == registry.SEVERAL
    assert matches(database, "VN-A888") == [match(database, "VN-A888")]
    assert matches(database, "HELLO") == [match(database, "HELLO")]
    both = matches(database, "VN-A888", "D-CONF")  # one of them has several types
    assert [(r.status, r.reason) for r in both] == [
        ("found", ""), ("review", registry.SEVERAL_TYPES)]


def test_several_types_for_one_registration(database):
    assert match(database, "D-CONF").reason == registry.SEVERAL_TYPES
    online = FakeOnline(D_CONF=Answer("D-CONF", "P28A", "Piper"))
    assert found(match(database, "D-CONF", online=online)) == ("found", "D-CONF", "P28A")


def test_online_for_a_registration_that_is_not_local(database):
    online = FakeOnline(VN_A123=Answer("VN-A123", "A21N", "Airbus A321neo"))
    result = match(database, "VN-A123", online=online)
    assert found(result) == ("found", "VN-A123", "A21N") and result.name == "Airbus A321neo"
    assert match(database, "VN-A123").reason == registry.NOT_LISTED
    assert match(database, "VN-A124", online=online).reason == registry.NOT_LISTED


def test_a_readable_unlisted_registration_is_not_called_missing(database):
    # else the photo could take the registration of a similar one
    assert match(database, ("N301DN", 0.89)).reason == registry.NOT_LISTED
    assert match(database, ("N301DN", 0.40)).reason == registry.NOT_FOUND


def test_no_online_search_for_a_doubtful_reading_or_without_the_dash(database):
    online = FakeOnline()
    match(database, ("VN-A123", 0.85), "VNA123", "HELLO", online=online)
    assert online.asked == []


def test_known_registration(database):
    assert found(registry.known(database, "b16740")) == ("found", "B-16740", "B77W")
    assert found(registry.known(database, "16740")) == ("found", "16740", "C172")
    assert registry.known(database, "XX-YYY").reason == registry.KEYWORD_UNKNOWN
    assert registry.known(database, "D-CONF").reason == registry.SEVERAL_TYPES
    online = FakeOnline(XX_YYY=Answer("XX-YYY", "B738", "Boeing 737-800"))
    result = registry.known(database, "XX-YYY", online)
    assert found(result) == ("found", "XX-YYY", "B738") and result.name == "Boeing 737-800"


@pytest.mark.parametrize("description,name", [
    ("AIRBUS A-350-900", "Airbus A350-900"),
    ("AIRBUS A-321neo", "Airbus A321neo"),
    ("BOEING 737 MAX 8", "Boeing 737 MAX 8"),
    ("ATR-72-600", "ATR-72-600"),
    ("EMBRAER ERJ-190-100", "Embraer ERJ-190-100"),
    ("DE HAVILLAND CANADA DHC-8-400", "De Havilland Canada DHC-8-400"),
    ("MCDONNELL DOUGLAS MD-11", "McDonnell Douglas MD-11"),
])
def test_tidy_names(description, name):
    assert registry.tidy_name(description) == name


def test_build(database, tmp_path):
    assert database.name("B77W") == "Boeing 777-300ER" and database.name("GND") == ""
    assert database.exact("TWR") == {} and database.exact("VNA999") == {}
    with pytest.raises(ValueError):
        make_database_minimum(tmp_path)
    assert not (tmp_path / "aircraft.sqlite").exists()
    assert not (tmp_path / "aircraft.sqlite.part").exists()


def make_database_minimum(folder):
    source = folder / "aircraft.csv.gz"
    with gzip.open(source, "wt", encoding="utf-8") as out:
        out.write(ROWS)
    registry.build(str(source), str(folder / "aircraft.sqlite"))


def test_a_missing_database_says_so(tmp_path):
    with pytest.raises(FileNotFoundError, match="setup.ps1"):
        registry.Registry(str(tmp_path / "none.sqlite"))


# 20 registrations of one form, which makes it a usual one
AIRBUSES = "".join(f"1000{i:02d};VN-A{600 + i};A321;00;AIRBUS A-321;;;\n" for i in range(20))


@pytest.fixture(scope="module")
def fleet(tmp_path_factory):
    rows = (ROWS + AIRBUSES + "200001;B-12DD;A321;00;AIRBUS A-321;;;\n"
            "200002;B-1200;A320;00;AIRBUS A-320;;;\n")
    opened = registry.Registry(str(make_database(tmp_path_factory.mktemp("fleet"), rows)))
    yield opened
    opened.close()


def consensus(database, *groups):
    """registry.consensus() of (text, score, number of readings) groups."""
    readings = [(text, score) for text, score, number in groups for _ in range(number)]
    return registry.consensus(database, readings)


def test_consensus(fleet):
    assert consensus(fleet, ("VN-A888", 0.7, 1), ("VN.A888", 0.2, 9),
                     ("Q4-AO", 0.9, 9)) == "VN-A888"
    assert consensus(fleet, ("VN-A888", 0.8, 10), ("B-16740", 0.9, 2)) == "VN-A888"
    assert consensus(fleet, ("VN-A888", 0.8, 10), ("VN-A889", 0.9, 10)) == "VN-A888"  # a tie


@pytest.mark.parametrize("groups", [
    [("VN-A888", 0.99, 9)],                                # too few
    [("VNA888", 0.99, 20)],                                # no dash was read
    [("VN-A888", 0.69, 20)],                               # never read well
    [("VN-A888", 0.9, 10), ("B-16740", 0.9, 3)],           # another registration
    [("B-12DD", 0.9, 20)],                                 # looks like B-1200
    [("B-1200", 0.9, 20)],                                 # looks like B-12DD
    [("VN-A888", 0.9, 10), ("VN-A889", 0.9, 11)],          # a more common text, not listed
    [("VN-A999", 0.9, 20)],                                # not listed
    [],
], ids=["few", "dash", "score", "second", "D", "0", "common", "unlisted", "nothing"])
def test_no_consensus(fleet, groups):
    assert consensus(fleet, *groups) is None


def test_many_readings_are_made_only_for_a_possible_registration(fleet):
    many = [("VN-A888", 0.8)] * 48
    assert registry.settle(fleet, [("HELLO", 0.9), ("VN-A88", 0.3)], lambda: many) == "VN-A888"

    def never():
        raise AssertionError("not asked")

    assert registry.settle(fleet, [("HELLO", 0.9), ("VNA888", 0.9), ("8.5", 0.9)], never) is None


def unlisted(database, *readings):
    result = match(database, *readings)
    assert (result.status, result.type, result.name) == ("review", "", "")
    assert result.reason == registry.NOT_LISTED
    return result.registration


def test_an_unlisted_registration_is_given_without_a_type(fleet):
    assert unlisted(fleet, "VN-A295") == "VN-A295"
    assert unlisted(fleet, ("VN-A295", 0.90), "VN A295", "vn-a295") == "VN-A295"
    assert unlisted(fleet, "VN-A295", ("VN-A971", 0.89)) == "VN-A295"
    result, = matches(fleet, "VN-A295")
    assert result.registration == "VN-A295"


@pytest.mark.parametrize("readings", [
    ["VN-A97I"], ["VN-M555"], ["07R-25L"], ["VN-ABC"],  # not a usual form
    [("VN-A295", 0.89)],                                 # not read surely
    ["VN-A295", "VN-A971"],                              # two of them
    ["N301DN"],
])
def test_an_unlisted_registration_is_not_given(fleet, readings):
    assert unlisted(fleet, *readings) == ""


def test_a_form_needs_twenty_registrations(tmp_path):
    rows = "".join(AIRBUSES.splitlines(True)[:19])
    opened = registry.Registry(str(make_database(tmp_path, rows)))
    assert unlisted(opened, "VN-A295") == ""
    opened.close()


def test_any_letters_if_no_digit_follows_the_dash(tmp_path):
    rows = "".join(f"1000{i:02d};D-AB{chr(65 + i)};A321;00;AIRBUS A-321;;;\n" for i in range(20))
    opened = registry.Registry(str(make_database(tmp_path, rows)))
    assert unlisted(opened, "D-XYZ") == "D-XYZ"
    assert unlisted(opened, "D-XYZW") == ""
    assert unlisted(opened, "M-XYZ") == ""  # the prefix is not usual
    assert unlisted(opened, "SV-SJA") == ""  # a misread, though AA-AAA is a common shape
    opened.close()


def test_the_prefix_is_kept_as_it_is(tmp_path):
    rows = "".join(f"1000{i:02d};9M-A{100 + i};A320;00;AIRBUS A-320;;;\n" for i in range(20))
    opened = registry.Registry(str(make_database(tmp_path, rows)))
    assert unlisted(opened, "9M-A295") == "9M-A295"
    assert unlisted(opened, "8M-A295") == ""
    opened.close()


def test_a_listed_registration_wins_over_an_unlisted_one(fleet):
    assert found(match(fleet, "VN-A295", "VN-A888")) == ("found", "VN-A888", "A359")
