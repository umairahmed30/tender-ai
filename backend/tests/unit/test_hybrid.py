"""Test the hybrid extraction with invented pages and a pretend model. Nothing here uses the network."""

import json
import os
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tender_ai.core.settings import load_settings
from tender_ai.database.pages import replace_pages
from tender_ai.evaluation import hybrid as measure
from tender_ai.evaluation.label_check import BACKEND_DIR, SETS, labels
from tender_ai.hybrid.client import Client, LLMError
from tender_ai.hybrid.merge import merge
from tender_ai.hybrid.pages import MAX_CHARACTERS, excerpt, relevant_pages
from tender_ai.hybrid.pipeline import run_tender
from tender_ai.hybrid.schema import FIELDS, GROUPS, answer_schema, instructions, same, to_label
from tender_ai.hybrid.validate import check, find_quote, numbers, proves

TURNOVER = "Fatturato globale maturato nei migliori tre anni non inferiore a € 1.800.000,00 IVA esclusa."
PENALTY = "Per ogni giorno di ritardo si applica una penale pari all’1,5 per mille dell’ammontare netto."
CAP = "Le penali non possono superare complessivamente il dieci per cento dell’importo contrattuale."
NOTICE = (
    "Codice CPV principale: 90910000-9. Valore globale stimato dell’appalto € 2.500.000,00. "
    "Le offerte devono pervenire entro e non oltre le ore 12:00 del giorno 25 gennaio 2027."
)


def answer(field, value, unit, quote, page=1):
    return dict(requirement_type=field, value=value, unit=unit, exact_quote=quote, page=page)


class Response:
    def __init__(self, data=None, status=200, text="", headers=None):
        self.data, self.status_code, self.text, self.headers = data, status, text, headers or {}

    def json(self):
        return self.data


def reply(items, **more):
    message = {"message": {"content": json.dumps({"items": items})}, "finish_reason": "stop", **more}
    return Response({"model": "pretend-1", "choices": [message], "usage": {"prompt_tokens": 10}})


class SchemaTests(unittest.TestCase):
    def test_answers_become_labels(self):
        for field, value, unit, label in (
            ("turnover", "1800000.00", "EUR", "1800000"),
            ("turnover", "0.30", "times", "x0.3"),
            ("turnover", "none", "not_required", "none"),
            ("similar_work", "2", "contracts", "2 contracts"),
            ("penalty_rate", "0.5-1.5", "per_mille", "0.5–1.5‰"),
            ("penalty_rate", "250", "EUR", "€250"),
            ("penalty_cap", "10", "percent", "10%"),
            ("deadline", "2027-01-25 12:00", "datetime", "2027-01-25 12:00"),
        ):
            with self.subTest(label=label):
                self.assertEqual(to_label(answer(field, value, unit, "x")), label)

    def test_answers_in_another_form_are_refused(self):
        good = answer("turnover", "5", "EUR", "x")
        for bad in (
            {**good, "extra": 1},
            {key: good[key] for key in good if key != "page"},
            {**good, "value": 5},
            {**good, "value": "1.800.000"},
            {**good, "value": "-5"},
            {**good, "value": "NaN"},
            {**good, "unit": "percent"},
            {**good, "page": "1"},
            {**good, "page": True},
            {**good, "requirement_type": "price"},
            answer("deadline", "25/01/2027", "datetime", "x"),
            "text",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                to_label(bad)

    def test_equal_values_are_recognised(self):
        for field, left, right in (
            ("contract_value", "2500000.00", "2500000"),
            ("cpv", "90910000-9", "90910000"),
            ("penalty_rate", "0.1%", "1‰"),
            ("penalty_rate", "0.5-1.5‰", "0.5–1.5‰"),
            ("turnover", "x0.30", "x0.3"),
        ):
            self.assertTrue(same(field, left, right), (left, right))
        self.assertFalse(same("penalty_rate", "€1", "1‰"))
        self.assertFalse(same("turnover", "x2", "2"))

    def test_the_schema_has_exactly_five_keys(self):
        for group, fields in GROUPS.items():
            item = answer_schema(group)["properties"]["items"]["items"]
            self.assertEqual(
                set(item["properties"]), {"requirement_type", "value", "unit", "exact_quote", "page"}
            )
            self.assertEqual(item["properties"]["requirement_type"]["enum"], list(fields))
            for field in fields:
                self.assertIn(f"- {field} (", instructions(group))
        self.assertEqual({field for fields in GROUPS.values() for field in fields}, set(FIELDS))


class ValidationTests(unittest.TestCase):
    def page(self, text, number=1):
        return dict(source="disciplinare.pdf", page=number, text=text)

    def test_a_proven_answer_is_accepted_with_its_file(self):
        for item, text in (
            (answer("turnover", "1800000", "EUR", TURNOVER), TURNOVER),
            (answer("penalty_rate", "1.5", "per_mille", "una penale pari all'1,5 per mille"), PENALTY),
            (answer("penalty_cap", "10", "percent", "superare complessivamente il dieci per cento"), CAP),
            (answer("deadline", "2027-01-25 12:00", "datetime", "entro e non oltre le ore 12:00 del giorno 25 gennaio 2027"), NOTICE),
            (answer("cpv", "90910000-9", "cpv", "90910000-9"), NOTICE),
        ):  # fmt: skip
            with self.subTest(item=item["requirement_type"]):
                found, reasons = check(item, [self.page(text)])
                self.assertEqual(reasons, [])
                self.assertEqual((found["source"], found["page"]), ("disciplinare.pdf", 1))
                self.assertIn(find_quote(item["exact_quote"], text), found["quote"])

    def test_line_breaks_and_quotation_marks_do_not_matter_but_words_do(self):
        text = "una  penale pari\nall’1,5 per mille \uf0b7 per ogni giorno"
        self.assertEqual(
            find_quote("pari all'1,5 per mille per ogni", text), "pari all’1,5 per mille per ogni"
        )
        self.assertIsNone(find_quote("pari all'1,5 per cento", text))
        self.assertIsNone(find_quote("", text))

    def test_answers_without_proof_are_rejected(self):
        pages = [self.page(TURNOVER, 1), self.page(PENALTY, 2)]
        for item, reason in (
            (answer("turnover", "1900000", "EUR", TURNOVER), "value is not in the quote"),
            (answer("turnover", "1800000", "EUR", TURNOVER, 2), "It stands on page 1"),
            (answer("turnover", "1800000", "EUR", TURNOVER, 9), "was not sent"),
            (answer("turnover", "1800000", "EUR", "Il fatturato deve essere di 1.800.000 euro"), "not on the cited"),
            (answer("turnover", "1800000", "EUR", "1.800.000,00"), "too short"),
            (answer("turnover", "none", "not_required", TURNOVER), "does not say that nothing"),
            (answer("penalty_rate", "1.5", "percent", PENALTY, 2), "rate is not in the quote"),
            (answer("turnover", "2", "times", TURNOVER), "multiple is not in the quote"),
        ):  # fmt: skip
            with self.subTest(reason=reason):
                found, reasons = check(item, pages)
                self.assertIsNone(found)
                self.assertIn(reason, reasons[0])

    def test_a_number_needs_its_unit(self):
        quote = "penali: entro 10 giorni dalla contestazione, fino al 5% del totale"
        self.assertIsNotNone(proves(answer("penalty_cap", "10", "percent", quote), quote))
        self.assertIsNone(proves(answer("penalty_cap", "5", "percent", quote), quote))

    def test_numbers_are_read_the_italian_way(self):
        self.assertEqual({str(n) for n in numbers("€ 1.442.457,32 e 0,5")}, {"1442457.32", "0.5"})
        self.assertIn(2, numbers("almeno pari al doppio"))

    def test_the_answer_key_passes_the_same_check(self):
        """Every quote of the key must contain its value, and every quote needs a translation."""
        units = {"%": "percent", "‰": "per_mille"}
        for name in SETS:
            for case in json.loads((BACKEND_DIR / f"benchmarks/labels/{name}.json").read_text("utf-8")):
                for field, label in labels(case):
                    corrected = case.get("checks", {}).get(field, {}).get("result") == "corrected"
                    if not label or field not in FIELDS or corrected:
                        continue
                    quote, problems = case["quotes"][field], []
                    self.assertTrue(case["quotes_en"][field] and case["files"][field])
                    for part in label[0].split(" or "):
                        if part in ("none", "stated"):
                            item = (part, "not_required" if part == "none" else "no_figure")
                        elif field in ("deadline", "cpv"):
                            item = (part, "datetime" if field == "deadline" else "cpv")
                        elif part.endswith("contracts"):
                            item = (part.split()[0], "contracts")
                        elif part.startswith("x"):
                            item = (part[1:], "times")
                        elif part[-1] in units:
                            item = (part[:-1], units[part[-1]])
                        else:
                            item = (part.strip("€"), "EUR")
                        problems.append(proves(answer(field, *item, quote), quote))
                    self.assertIn(None, problems, (case["tender_id"], field, quote))


class MergeTests(unittest.TestCase):
    def side(self, *values):
        return [dict(value=value, quote="q", source="a.pdf", page=1) for value in values]

    def test_every_difference_is_flagged(self):
        for rules, llm, status, values, review in (
            (["1800000"], ["1800000.00"], "agree", ["1800000.00"], False),
            (["1800000"], ["500000"], "disagree", ["1800000"], True),
            (["1800000"], [], "rules_only", ["1800000"], True),
            ([], ["500000"], "llm_only", ["500000"], True),
            ([], [], "not_found", [], False),
        ):
            with self.subTest(status=status):
                found = merge("turnover", self.side(*rules), self.side(*llm))
                self.assertEqual(
                    (found["status"], found["values"], found["review"]), (status, values, review)
                )

    def test_a_later_candidate_confirmed_by_the_llm_moves_up_but_stays_flagged(self):
        found = merge("contract_value", self.side("100.00", "250.00"), self.side("250"))
        self.assertEqual((found["status"], found["values"]), ("disagree", ["250.00"]))

    def test_a_date_with_a_time_completes_a_bare_date(self):
        found = merge("deadline", self.side("2027-01-25"), self.side("2027-01-25 12:00"))
        self.assertEqual((found["status"], found["values"]), ("agree", ["2027-01-25 12:00"]))
        found = merge("deadline", self.side("2027-01-25 10:00"), self.side("2027-01-25 12:00"))
        self.assertEqual(found["status"], "disagree")

    def test_a_failed_model_never_counts_as_agreement(self):
        found = merge("turnover", self.side("5"), [], "llm_failed")
        self.assertEqual((found["status"], found["values"], found["review"]), ("llm_failed", ["5"], True))


class ClientTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        patcher = patch.dict(os.environ, {"TENDER_LLM_API_KEY": "very-secret", "TENDER_LLM_MODEL": "m"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.sent, self.waits = [], []

    def client(self, *responses):
        waiting = list(responses)

        def post(url, headers, json, timeout):
            self.sent.append(json)
            return waiting.pop(0)

        return Client(post=post, cache=self.folder, sleep=self.waits.append)

    def test_the_same_question_is_paid_for_once_and_the_key_is_never_saved(self):
        client = self.client(reply([]))
        first, second = client.ask("s", "u", {}), client.ask("s", "u", {})
        self.assertEqual((first["cached"], second["cached"], len(self.sent)), (False, True, 1))
        self.assertEqual(self.sent[0]["response_format"]["type"], "json_schema")
        self.assertEqual(self.sent[0]["temperature"], 0)
        self.assertNotIn("very-secret", "".join(file.read_text() for file in self.folder.iterdir()))

    def test_a_busy_service_is_asked_again(self):
        client = self.client(
            Response(status=429, headers={"Retry-After": "7"}), Response(status=503), reply([])
        )
        client.ask("s", "u", {})
        self.assertEqual(self.waits, [7, 4])

    def test_simpler_requests_for_services_without_a_fixed_schema(self):
        client = self.client(
            Response(status=400, text="Unsupported value: temperature"),
            Response(status=400, text="response_format json_schema is unknown"),
            reply([]),
        )
        client.ask("s", "u", {})
        self.assertNotIn("temperature", self.sent[-1])
        self.assertEqual(self.sent[-1]["response_format"], {"type": "json_object"})

    def test_unusable_answers_are_errors_and_are_not_saved(self):
        for response in (
            Response(status=401, text="very-secret"),
            Response({"choices": []}),
            reply([], finish_reason="length"),
            Response({"choices": [{"message": {"content": "no JSON"}}]}),
        ):
            with self.assertRaises(LLMError) as problem:
                self.client(response).ask("s", "u", {})
            self.assertNotIn("very-secret", str(problem.exception))
        self.assertEqual(list(self.folder.iterdir()), [])


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        rows = [
            ("d/disciplinare.pdf", 1, NOTICE),
            ("d/disciplinare.pdf", 2, TURNOVER),
            ("d/capitolato.pdf", 2, PENALTY),
        ]
        rows += [
            ("d/capitolato.pdf", 3, CAP),
            ("d/ted-notice.txt", 1, NOTICE),
            ("d/capitolato.pdf", 4, "Altro testo."),
        ]
        replace_pages(self.db, "1-2026", [("1-2026", *row) for row in rows])

    def model(self, items):
        class Model:
            model = "pretend"
            questions = []

            def ask(self, system, user, schema):
                self.questions.append(user)
                wanted = schema["properties"]["items"]["items"]["properties"]["requirement_type"]["enum"]
                chosen = [item for item in items if item["requirement_type"] in wanted]
                content = json.dumps({"items": chosen})
                return dict(
                    request="r", model="pretend", content=content, usage={}, cached=False, settings={}
                )

        return Model()

    def test_pages_are_chosen_from_buyer_documents(self):
        pages = relevant_pages(self.db, "1-2026")
        self.assertEqual(
            [(p["source"], p["page"]) for p in pages["requirements"]], [("d/disciplinare.pdf", 2)]
        )
        self.assertEqual({p["page"] for p in pages["penalties"]}, {2, 3})
        self.assertNotIn("ted-notice", str(pages))

    def test_the_multilingual_model_finds_pages_with_other_words(self):
        class Encoder:
            model_id = "pretend"

            def encode(self, texts):
                money = ("fatturato", "volume", "incassi")
                return [[1.0, 0.0] if any(w in t.lower() for w in money) else [0.0, 1.0] for t in texts]

        replace_pages(
            self.db,
            "2-2026",
            [("2-2026", "d/a.pdf", 1, "Altro."), ("2-2026", "d/a.pdf", 2, "Incassi minimi.")],
        )
        self.assertEqual(relevant_pages(self.db, "2-2026")["requirements"], [])
        page = relevant_pages(self.db, "2-2026", Encoder())["requirements"][0]
        self.assertEqual((page["page"], page["found_for"]["turnover"]["similarity"]), (2, 1.0))
        self.assertFalse(self.db.in_transaction)

    def test_a_very_long_page_is_shortened_around_the_facts(self):
        text = "x " * 20000 + TURNOVER + " y" * 20000
        short = excerpt(text, ("turnover",))
        self.assertLessEqual(len(short), MAX_CHARACTERS + 200)
        self.assertIn(TURNOVER, short)

    def test_one_tender_from_pages_to_record(self):
        model = self.model(
            [
                answer("turnover", "1800000", "EUR", TURNOVER, 2),
                answer(
                    "contract_value", "2600000", "EUR", "Valore globale stimato dell’appalto € 2.500.000,00"
                ),
                answer("cpv", "90910000-9", "cpv", "Codice CPV principale: 90910000-9"),
            ]
        )
        result = run_tender(self.db, "1-2026", client=model)
        fields = result["fields"]
        self.assertEqual((fields["turnover"]["status"], fields["turnover"]["values"]), ("agree", ["1800000"]))
        self.assertEqual(fields["cpv"]["status"], "agree")
        # A wrong value is rejected, so the rules stand alone and are flagged.
        self.assertEqual(
            (fields["contract_value"]["status"], fields["contract_value"]["review"]), ("rules_only", True)
        )
        self.assertEqual(result["rejected"][0]["answer"]["value"], "2600000")
        self.assertEqual({call["group"] for call in result["calls"]}, set(GROUPS))
        self.assertEqual(result["versions"]["model"], "pretend")
        json.dumps(result)

    def test_rules_alone_need_no_model(self):
        result = run_tender(self.db, "1-2026")
        self.assertEqual({found["status"] for found in result["fields"].values()}, {"not_run"})
        self.assertEqual(result["fields"]["deadline"]["values"], ["2027-01-25 12:00"])
        self.assertEqual(result["calls"], [])


class MeasureTests(unittest.TestCase):
    def rows(self, *pairs):
        return [
            dict(
                tender_id=str(i), set="unseen", field="turnover", expected="5", rules=rules, llm=hybrid, hybrid=hybrid,
                review=hybrid != "correct", values=dict(rules=["5"], llm=["5"], hybrid=["5"]),
            )
            for i, (rules, hybrid) in enumerate(pairs)
        ]  # fmt: skip

    def report(self, *pairs, failures=0, checked=None):
        rows = self.rows(*pairs)
        return dict(
            llm_run=True, failures=failures, labels=len(rows), checked=len(rows) if checked is None else checked,
            independent=measure.section(rows, True),
        )  # fmt: skip

    def test_no_claim_without_evidence(self):
        gain, loss, equal = ("wrong", "correct"), ("correct", "wrong"), ("correct", "correct")
        self.assertIn("was not run", measure.verdict(dict(llm_run=False)))
        self.assertIn("incomplete", measure.verdict(self.report(gain, failures=1)))
        self.assertIn("not better", measure.verdict(self.report(gain, loss, equal)))
        self.assertIn("can be chance", measure.verdict(self.report(*[gain] * 3, equal)))
        self.assertIn("is better", measure.verdict(self.report(*[gain] * 8)))
        self.assertIn("provisional", measure.verdict(self.report(*[gain] * 8, checked=2)))

    def test_statistics(self):
        self.assertAlmostEqual(measure.sign_test(5, 0), 0.0625)
        self.assertEqual(measure.sign_test(0, 0), 1.0)
        low, high = measure.interval(9, 10)
        self.assertTrue(0.59 < low < 0.60 and 0.98 < high < 0.99)

    def test_outcomes(self):
        for field, label, values, expected in (
            ("turnover", ["266000 or x1", 1], ["x1"], "correct"),
            ("turnover", ["stated", 1], ["5000"], "correct"),
            ("turnover", ["stated", 1], ["none"], "wrong"),
            ("turnover", ["5", 1], [], "missing"),
            ("turnover", None, ["5"], "unexpected"),
            ("turnover", None, [], "correct absence"),
        ):
            self.assertEqual(measure.outcome(field, label, values), expected)

    def test_a_label_for_one_file_is_not_used_for_the_whole_tender(self):
        case = {
            "file": "a.pdf",
            "expected": {"cpv": None, "deadline": ["2026-11-24 12:00", 2]},
            "requirements": {"turnover": None},
            "later": {"deadline": {"label": ["2026-12-15 12:00", 1], "file": "b.pdf"}},
        }
        found = measure.tender_labels(case)
        self.assertEqual(set(found), {"deadline", "turnover"})
        self.assertEqual(found["deadline"], (["2026-12-15 12:00", 1], "b.pdf"))

    def test_the_key_has_fifty_different_tenders(self):
        cases = measure.load_cases(SETS)
        self.assertEqual(len(cases), 50)
        self.assertNotIn("900905-2026", {case["tender_id"] for case in cases})


class SettingsTests(unittest.TestCase):
    def test_private_file(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"TENDER_LLM_MODEL": "terminal"}):
            os.environ.pop("TENDER_LLM_API_KEY", None)
            file = Path(folder) / ".env"
            file.write_text(
                "# note\nexport TENDER_LLM_API_KEY='abc#1'\nTENDER_LLM_MODEL=file\nPATH=/bad\nTENDER_LLM_BASE_URL= # empty\n"
            )
            self.assertEqual(load_settings(file), ["TENDER_LLM_API_KEY"])
            self.assertEqual(
                (os.environ["TENDER_LLM_API_KEY"], os.environ["TENDER_LLM_MODEL"]), ("abc#1", "terminal")
            )
            self.assertEqual(load_settings(Path(folder) / "missing"), [])


if __name__ == "__main__":
    unittest.main()
