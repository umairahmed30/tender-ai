"""Optional end-to-end check against local buyer instructions, without downloading."""

import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from PIL import Image, ImageFilter

from tender_ai.document_processing.document_text import run
from tender_ai.extraction.extract import extract

SOURCE = ROOT / "data/docs/857524-2026/disciplinare-di-gara-rev.01.pdf"


@unittest.skipUnless(SOURCE.is_file(), "Local demo document unavailable")
class ScanDemo(unittest.TestCase):
    def test_photographed_pages(self):
        with TemporaryDirectory() as folder:
            paths = []
            for page, angle in [(7, 90), (13, 3), (18, 0)]:
                png = run(
                    [
                        "pdftoppm",
                        "-f",
                        str(page),
                        "-l",
                        str(page),
                        "-singlefile",
                        "-scale-to",
                        "1800",
                        "-png",
                        str(SOURCE),
                    ]
                )
                image = Image.open(BytesIO(png)).rotate(angle, expand=True, fillcolor="white")
                paths.append(Path(folder) / f"page-{page}.jpg")
                image.save(paths[-1], quality=60)
            fields = extract(paths)["fields"]
            for key, value in [
                ("deadline", "2027-01-11 12:00"),
                ("cpv", "79620000-6"),
                ("contract_value", "€ 695.250,01"),
            ]:
                self.assertEqual(fields[key][0]["value"], value)
                self.assertTrue(fields[key][0]["review"])
            self.assertTrue(any("695.250,01" in x["value"] for x in fields["eligibility"]))
            with Image.open(paths[-1]) as image:
                image.thumbnail((400, 550))
                blurred = Path(folder) / "blur.jpg"
                image.filter(ImageFilter.GaussianBlur(1.5)).save(blurred, quality=35)
            report = extract([blurred])
            self.assertTrue(report["documents"][0]["pages"][0]["review"])
            self.assertEqual(report["fields"]["deadline"], [])


SECOND_SOURCE = ROOT / "data/docs/861354-2026/buyer-9b806052675cae23.pdf"


@unittest.skipUnless(SECOND_SOURCE.is_file(), "Local scan example unavailable")
class ShadedPdfDemo(unittest.TestCase):
    def test_blurred_shadowed_pdf(self):
        from PIL import ImageChops

        scans = []
        for number in (10, 21):
            png = run(
                [
                    "pdftoppm",
                    "-f",
                    str(number),
                    "-l",
                    str(number),
                    "-singlefile",
                    "-scale-to",
                    "2000",
                    "-png",
                    str(SECOND_SOURCE),
                ]
            )
            image = Image.open(BytesIO(png)).convert("L").filter(ImageFilter.GaussianBlur(1.1))
            shadow = Image.linear_gradient("L").resize(image.size).point(lambda x: 60 + int(x * 0.66))
            scans.append(ImageChops.multiply(image.point(lambda x: 118 + int(x * 0.52)), shadow))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "scan.pdf"
            scans[0].save(path, save_all=True, append_images=scans[1:], resolution=170, quality=80)
            result = extract([path])
        for key, value, page in (
            ("contract_value", "€ 5.660.755,02", 1),
            ("deadline", "2027-01-25 12:00", 2),
        ):
            first = result["fields"][key][0]
            self.assertEqual(first["value"], value)
            self.assertEqual(first["page"], page)
            self.assertEqual(first["method"], "ocr")
            self.assertTrue(first["citation_checked"])
            self.assertTrue(first["review"])
