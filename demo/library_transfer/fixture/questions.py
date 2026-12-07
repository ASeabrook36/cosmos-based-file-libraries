"""Independent source questions. Numbers are one-based lines in preserved reading copies."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SOURCES = {
    "em": "emma",
    "pe": "persuasion",
    "ia": "iowa-storm",
    "vt": "vermont-storm",
    "al": "annual-leave",
    "tr": "travel-time",
    "ja": "uk-prices-january",
    "fe": "uk-prices-february",
    "pp": "packaging-projects",
    "tp": "using-testpypi",
    "reg": "registering-a-work",
    "pre": "preregistration",
}
GENRES = dict(F="fiction", I="incident", P="policy", E="economics", G="guide", A="application")
QUESTIONS = []


def coordinates(addresses):
    result = []
    for address in addresses.split():
        key, numbers = address.split(":")
        doc = SOURCES[key] + ".md"
        lines = (ROOT / "corpus" / doc).read_text().splitlines()
        for number in numbers.split(","):
            n = int(number)
            assert lines[n - 1].strip(), address
            result.append(dict(document=doc, start_line=n, end_line=n, quote=lines[n - 1]))
    return result


def fact(text, witnesses, *alternatives):
    result = dict(text=text, evidence=coordinates(witnesses))
    if alternatives:
        result["alternatives"] = [coordinates(alt) for alt in alternatives]
    return result


def q(id, kind, question, *facts):
    QUESTIONS.append(
        dict(
            id=id,
            genre=GENRES[id[0]],
            kind=kind,
            question=question,
            answer=" ".join(f["text"] for f in facts),
            facts=list(facts),
        )
    )


q(
    "F01",
    "direct",
    "How long had Miss Taylor lived with the Woodhouses, and what did her relationship with Emma resemble?",
    fact("Sixteen years. They were close like sisters.", "em:9"),
)
q(
    "F02",
    "direct",
    "Which book gives Sir Walter comfort, and what immediate financial worries is he trying to put out of mind "
    "when he reads it?",
    fact(
        "It is the Baronetage. He is trying to forget the tradespeople’s heavy bills and the unwelcome hints from "
        "his agent, Mr. Shepherd.",
        "pe:45",
    ),
)
q(
    "F03",
    "motivation",
    "What little incident made Emma decide Mr. Weston should marry Miss Taylor, and what was Mr. Knightley’s "
    "objection to her taking credit?",
    fact(
        "When it began to drizzle on Broadway Lane, Weston borrowed two umbrellas from Farmer Mitchell for them.",
        "em:83",
    ),
    fact(
        "Knightley distinguishes planning or predicting a match from actually making an effort to bring it about.",
        "em:85",
    ),
)
q(
    "F04",
    "motivation",
    "When the Elliots have to move, where does Anne want to go, and why does Mr. Shepherd favor the eventual "
    "choice over London?",
    fact(
        "Anne wants a small house near Kellynch so she can remain close to Lady Russell, Mary and the estate.", "pe:69"
    ),
    fact("Shepherd favors Bath, where Sir Walter can still seem important at less expense.", "pe:71"),
)
q(
    "F05",
    "sequence",
    "Why is Mr. Weston’s son known as Frank Churchill? Trace who raised him and when he took the surname.",
    fact(
        "After his mother died, her brother and his wife, Mr. and Mrs. Churchill, took Frank into their care.",
        "em:103,107",
    ),
    fact(
        "His status as his uncle’s adopted heir was acknowledged, and he assumed the Churchill name when he came "
        "of age.",
        "em:113",
    ),
)
q(
    "F06",
    "cross_document",
    "In Emma, what did buying Randalls allow Mr. Weston to do? In Persuasion, how did Sir Walter plan to get "
    "money from Kellynch without selling it?",
    fact("Weston waited until he could buy Randalls before settling down with Miss Taylor.", "em:111"),
    fact("Sir Walter would move out and let Kellynch Hall to tenants while keeping the estate.", "pe:77"),
)

q(
    "I01",
    "direct",
    "Before the tornadoes on May 21, how much rain did the slow-moving Iowa storms bring overnight, and where did "
    "the resulting flooding occur?",
    fact("They dropped 2 to 4 inches of rain, causing flash flooding in northern and central Iowa.", "ia:5"),
)
q(
    "I02",
    "historical_comparison",
    "How close did the December 2022 gust at Burlington International Airport come to its station record, and "
    "when was that earlier gust?",
    fact("The December 2022 gust was 71 mph, 1 mph shy of the 72 mph record set November 26, 1950.", "vt:27"),
)
q(
    "I03",
    "table_comparison",
    "Of the Greenfield and northwest Adams County tornadoes, which traveled farther and which was wider? Give "
    "both path lengths and maximum widths.",
    fact("Greenfield traveled farther at about 44 miles. Its maximum width was 1,000 yards.", "ia:41,51,53"),
    fact("The northwest Adams County tornado traveled 32 miles but was wider at 1,300 yards.", "ia:63,73,75"),
)
q(
    "I04",
    "mechanism",
    "Why could the map of December 2022 wind gusts understate how strong winds were away from Burlington, and "
    "what observation was different at the airport?",
    fact(
        "Many observing sites lost power and stopped reporting. Burlington retained power throughout the event.",
        "vt:29",
    ),
)
q(
    "I05",
    "sequence",
    "During the December cold-front passage, did the change to snow wait for the surface to freeze in Vermont? "
    "Explain the timing and how much snow accumulated in three hours in the north.",
    fact(
        "Snow arrived before the surface temperature fell below freezing because mid-level air cooled faster than "
        "the surface.",
        "vt:61",
    ),
    fact("Northern Vermont received 2 to 6 inches in three hours.", "vt:77"),
)
q(
    "I06",
    "cross_document",
    "What brought damaging winds to Iowa in the afternoon of May 21 versus the North Country on December 23, and "
    "which two kinds of disruption did both reports record?",
    fact(
        "In Iowa, a line of thunderstorms formed along an approaching cold front and brought damaging winds, tree "
        "damage and power outages.",
        "ia:7",
    ),
    fact(
        "The powerful winter storm produced strong southeast to east winds across the North Country, also causing "
        "tree damage and power outages.",
        "vt:23,27",
    ),
)
q(
    "P01",
    "direct",
    "When an employee asks to take vacation on particular dates, which decision belongs to the employee and which "
    "to the supervisor under the OPM fact sheet?",
    fact(
        "The employee has a right to take annual leave. The supervisor has the right to schedule when it may be taken.",
        "al:5",
    ),
)
q(
    "P02",
    "table",
    "A full-time employee has eight years of service and does not hold a special senior position. How much annual "
    "leave accrues in an ordinary pay period and in the last one?",
    fact(
        "For three to under fifteen years of service, the full-time rate is six hours per pay period, except ten "
        "hours in the last pay period.",
        "al:9,11",
    ),
)
q(
    "P03",
    "rule_application",
    "Outside regular hours, how does OPM treat travel from home to a terminal outside the official duty station "
    "versus travel from the worksite to that terminal?",
    fact("For home to the outside terminal, credit the travel time after deducting the normal commute.", "tr:29"),
    fact("For worksite to terminal, the travel is creditable with no commuting offset.", "tr:31"),
)
q(
    "P04",
    "direct",
    "Who decides how much of an airport wait is usual for official travel, and does an unusually long interval "
    "free for personal use count?",
    fact(
        "The employing agency has sole discretion over usual waiting time. An extended wait free for personal use "
        "does not count as travel status.",
        "tr:25",
    ),
)
q(
    "P05",
    "exception",
    "For the usual restoration rule covering agency business needs or an employee’s sickness, when and how must "
    "use-or-lose leave have been scheduled? What does OPM say about a later request that goes unused?",
    fact(
        "Schedule the leave in writing before the start of the third biweekly pay period before the end of the "
        "leave year. Leave scheduled after that date is forfeited if unused by the last day of the leave year.",
        "al:65",
    ),
)
q(
    "P06",
    "cross_document",
    "When someone leaves federal service, can unused annual leave and unused compensatory time earned for travel "
    "both turn into a cash payment?",
    fact("Accumulated and accrued annual leave is paid as a lump sum at separation.", "al:5"),
    fact("Unused compensatory time for travel can never be paid out.", "tr:51"),
)
q(
    "E01",
    "direct",
    "What happened to private school fees in January 2025, and what did ONS suggest might explain the change?",
    fact(
        "Fees rose 12.7% that month. ONS said applying the standard 20% VAT rate to private school education and "
        "boarding might have contributed.",
        "ja:199",
    ),
)
q(
    "E02",
    "interpretation",
    "In the February UK inflation bulletin, what was unusual about that month’s movement in clothing and footwear "
    "prices relative to usual spring pricing, and what did the data suggest was behind it?",
    fact(
        "Prices fell 0.3% when they normally rise as spring ranges arrive. Discounting became more frequent "
        "between January and February, when it usually becomes less frequent.",
        "fe:155,157",
    ),
)
q(
    "E03",
    "table",
    "In the February 2025 bulletin’s CPIH breakdown for communication, what were the twelve-month rates for "
    "January and February, and how much did prices move in February alone?",
    fact(
        "The twelve-month communication rate went from 5.9% in January to 7.3% in February. Prices rose 0.2% in "
        "February alone.",
        "fe:79,81,101",
    ),
)
q(
    "E04",
    "interpretation",
    "Air fares fell in January 2025. How could that still push up their contribution to the change in annual CPIH "
    "inflation, and how big were the two January price drops?",
    fact(
        "Fares fell 19.0% in January 2025 versus 38.9% a year earlier. The much smaller fall raised their "
        "contribution to the change in the annual rate.",
        "ja:163",
    ),
)
q(
    "E05",
    "direct",
    "According to the February UK release, what happened to annual owner occupiers’ housing cost inflation and "
    "when had it last slowed?",
    fact("It eased to 7.5% in February from 8.0% in January, its first slowdown since November 2023.", "fe:67"),
)
q(
    "E06",
    "cross_document",
    "What categories did the January 2025 UK inflation bulletin credit with the largest upward push on the change "
    "in both headline annual rates, and which category gave the largest downward push the following month?",
    fact(
        "In January the largest upward contributions came from transport and from food and non-alcoholic beverages.",
        "ja:13",
    ),
    fact(
        "In February the largest downward contribution to both headline annual rates came from clothing.",
        "fe:13",
        "fe:137,331",
    ),
)

q(
    "G01",
    "direct",
    "Can someone with an account on the live Python package index use the same registration for the test index, "
    "and is a test account guaranteed to stay around?",
    fact("A separate TestPyPI account is needed because the indices have separate databases.", "tp:7", "pp:367"),
    fact("Test accounts can be deleted during periodic pruning.", "tp:11", "pp:353"),
)
q(
    "G02",
    "direct",
    "I see a .tar.gz and a .whl after building the tutorial project. What is each for, and which does a recent "
    "pip prefer?",
    fact(
        "The .tar.gz is a source distribution, the wheel is a built distribution, and pip prefers the built one "
        "but can fall back to source.",
        "pp:265",
    ),
)
q(
    "G03",
    "implementation",
    "In pyproject.toml, what is the difference between requires in the build-system settings and build-backend? "
    "Why could an undeclared build dependency matter even when it is installed on my machine?",
    fact(
        "The requires list names packages needed to build, including the backend. Frontends normally build in "
        "isolated environments, so an omitted dependency can cause the build to fail.",
        "pp:113",
    ),
    fact("build-backend identifies the Python object the frontend uses to perform the build.", "pp:115"),
)
q(
    "G04",
    "workflow",
    "What does the dedicated TestPyPI guide tell me to do if my test package needs dependencies, and which two "
    "install flags deal with runtime dependencies and building from source?",
    fact(
        "Install the dependencies separately from PyPI first. Use --no-deps to skip runtime dependencies and "
        "--only-binary=:all: to require a wheel and avoid installing build dependencies.",
        "tp:29",
    ),
)
q(
    "G05",
    "direct",
    "In the packaging tutorial, do I have to put Python code inside __init__.py just to make the directory "
    "importable as a regular package?",
    fact(
        "No. An empty __init__.py is sufficient for the directory to be imported as a regular package.",
        "pp:33",
        "pp:383",
    ),
)
q(
    "G06",
    "cross_document",
    "I uploaded a package to the test index. Where can I check whether it appeared and how soon? When I later "
    "upload manually to production, what changes about the repository switch?",
    fact(
        "Check https://test.pypi.org/project/<project-name>. The project may take a minute or two to appear.", "tp:19"
    ),
    fact(
        "On the test upload specify --repository testpypi. For the production upload omit the repository switch, "
        "since twine defaults to the live PyPI.",
        "tp:17 pp:369",
        "pp:283,369",
        "pp:285,369",
    ),
)

q(
    "A01",
    "direct",
    "Can I pay for U.S. copyright registration with a credit card if I file online, through the mail, or in person?",
    fact("Credit cards may be used for online and in-person registration, but not mail-in registrations.", "reg:41"),
)
q(
    "A02",
    "rule_application",
    "For a U.S. registration record, is “Untitled” a good fallback name, and could I enter a name in Cyrillic instead?",
    fact(
        "The Office discourages generic names such as Untitled because they are hard to find in the public record.",
        "reg:27",
    ),
    fact(
        "The system accepts Roman letters or Arabic numerals, so it does not accept a Cyrillic title.",
        "reg:29",
        "reg:21",
    ),
)
q(
    "A03",
    "direct",
    "I am writing the description for a U.S. preregistration. How long may it be, will it be public, and do I "
    "have to reveal confidential details?",
    fact(
        "Use no more than 2,000 characters (about 330 words). It will be part of the online public record, and "
        "confidential details are unnecessary.",
        "pre:77",
    ),
)
q(
    "A04",
    "deadlines",
    "A novelist has preregistered and then learns of infringement shortly after first publication. What two "
    "timing limits does the Copyright Office give for completing registration?",
    fact(
        "Register within one month of the copyright owner becoming aware of infringement and no later than three "
        "months after first publication.",
        "pre:51",
        "pre:55",
        "pre:59",
    ),
)
q(
    "A05",
    "sequence",
    "When does a U.S. preregistration take effect and what does the applicant receive as confirmation instead of "
    "a certificate?",
    fact(
        "It is effective the day the Copyright Office receives the completed application and fee for an eligible work.",
        "pre:67",
    ),
    fact(
        "The Office sends an official email with application information and the preregistration number and date, "
        "rather than a certificate.",
        "pre:79,81",
    ),
)
q(
    "A06",
    "cross_document",
    "Should a creator send the Copyright Office a copy of the work when preregistering and when registering it "
    "normally? If filing the regular application online, what if the Library of Congress requires a physical "
    "deposit?",
    fact(
        "For preregistration, do not send the work. Provide a description in the online application and pay the fee.",
        "pre:63",
    ),
    fact(
        "Regular registration requires a copy or copies. Even for an online application, send the best edition "
        "when the Library requires a hard copy.",
        "reg:45",
    ),
)


def main(verify=False):
    from collections import Counter

    assert len({q["id"] for q in QUESTIONS}) == 36
    assert set(Counter(q["genre"] for q in QUESTIONS).values()) == {6}
    assert all(q["facts"] for q in QUESTIONS)
    serialized = (json.dumps(QUESTIONS, indent=2, ensure_ascii=False) + "\n").encode()
    path = ROOT / "gold.json"
    if verify:
        assert path.read_bytes() == serialized
    else:
        path.write_bytes(serialized)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    main(parser.parse_args().verify)
