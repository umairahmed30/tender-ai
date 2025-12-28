import sys
import unittest
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tender_ai.document_processing.document_text import Page, correct_lighting, sharpen_soft_text
from tender_ai.extraction.extract import candidates


class ScanQualityTests(unittest.TestCase):
    def test_background_normalization_preserves_text(self):
        sheet = Image.new("L", (500, 700), 240)
        sheet.paste(60, (40, 150, 210, 158))
        shadow = Image.linear_gradient("L").resize(sheet.size).point(lambda v: 60 + int(v * 0.7))
        enhanced = correct_lighting(ImageChops.multiply(sheet, shadow))
        self.assertLess(ImageStat.Stat(enhanced.crop((250, 70, 450, 640))).stddev[0], 10)
        self.assertGreater(enhanced.getpixel((70, 140)) - enhanced.getpixel((70, 155)), 100)

    def test_clear_page_kept(self):
        sheet = Image.new("L", (500, 700), 255)
        sheet.paste(0, (30, 100, 460, 105))
        self.assertIs(correct_lighting(sheet), sheet)
        self.assertIs(sharpen_soft_text(sheet), sheet)

    def test_ocr_label_does_not_rewrite_numbers_or_citation(self):
        text = "Fatturato giobale minimo € 123.456,79"
        self.assertIn(("eligibility", text, text), list(candidates(Page(1, text, "ocr"))))
        self.assertFalse(list(candidates(Page(1, text, "text"))))
