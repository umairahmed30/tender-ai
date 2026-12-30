"""Local, page-preserving text extraction for tender files."""

import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import BadZipFile

from PIL import Image, ImageChops, ImageFilter, ImageMath, ImageOps, ImageStat

from tender_ai.core.config import OCR_ROOT

IMAGES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
OFFICE = {".doc", ".docx", ".rtf", ".odt", ".xls", ".xlsx", ".ods"}
SUPPORTED = IMAGES | OFFICE | {".pdf", ".xml", ".txt", ".csv", ".p7m"}
ERRORS = (
    OSError,
    ValueError,
    RuntimeError,
    subprocess.SubprocessError,
    BadZipFile,
    Image.DecompressionBombError,
    ElementTree.ParseError,
)


@dataclass
class Page:
    """One page of a document. ``method`` says how its text was read, such as "text" or "ocr"."""

    number: int
    text: str
    method: str
    confidence: float | None = None
    review: str = ""


def run(command, timeout=90, **kwargs):
    """Run a document tool and return its output or raise a readable error."""
    result = subprocess.run(command, capture_output=True, timeout=timeout, **kwargs)
    if result.returncode:
        message = result.stderr.decode(errors="replace").strip()
        raise ValueError(message[-300:] or f"{command[0]} failed")
    return result.stdout


def readable(text):
    """Decide whether a page has enough usable text to skip OCR."""
    letters = sum(c.isalpha() for c in text)
    return (
        letters >= 28
        and text.count("\ufffd") < 2
        and "(cid:" not in text
        and len(re.findall(r"[^\W\d_]{2,}", text)) >= 5
    )


def straighten(image):
    # A level text line gives a stronger horizontal projection than a tilted one.
    """Estimate the tilt from rows of text and rotate the image to level them."""
    sample = image.copy()
    sample.thumbnail((700, 900))
    ink = sample.point(lambda x: 255 if x < 155 else 0)

    def score(degrees):
        rows = list(
            ink.rotate(degrees, resample=Image.Resampling.BILINEAR)
            .resize((1, ink.height), Image.Resampling.BOX)
            .get_flattened_data()
        )
        return sum((a - b) ** 2 for a, b in zip(rows, rows[1:]))

    angles = [0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5]
    angle = max(angles, key=score)
    if angle and score(angle) > score(0) * 1.12:
        return image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
    return image


def recognize(image, number, mode):
    """Read a prepared image with Tesseract and record word confidence."""
    local = OCR_ROOT / "bin/tesseract"
    executable = str(local) if local.exists() else shutil.which("tesseract")
    if not executable:
        raise ValueError("Install Tesseract with Italian and English language data")
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    if local.exists():
        env["TESSDATA_PREFIX"] = str(OCR_ROOT / "share/tesseract-ocr/5/tessdata")
    with TemporaryDirectory() as temp:
        source = Path(temp) / "page.png"
        image.save(source, dpi=(300, 300))
        data = run(
            [
                executable,
                str(source),
                "stdout",
                "-l",
                "ita+eng",
                "--psm",
                str(mode),
                "-c",
                "tessedit_create_tsv=1",
            ],
            env=env,
        )
    lines = {}
    total = weight = 0
    for row in data.decode("utf-8", errors="replace").splitlines()[1:]:
        fields = row.split("\t", 11)
        if len(fields) != 12 or fields[0] != "5" or not fields[11].strip():
            continue
        word = fields[11].strip()
        lines.setdefault(tuple(fields[2:5]), []).append(word)
        total += float(fields[10]) * len(word)
        weight += len(word)
    text = "\n".join(" ".join(line) for line in lines.values())
    confidence = round(total / max(weight, 1), 1)
    warning = ""
    if not text:
        warning = "Blank or unreadable page"
    elif confidence < 80 or not readable(text):
        warning = "Low-confidence or sparse OCR. Check the original page."
    return Page(number, text, "ocr", confidence, warning)


def correct_lighting(image):
    """Estimate paper brightness locally so a shadow cannot hide half a page."""
    size = tuple(max(1, round(d / 28)) for d in image.size)
    paper = image.resize(size, Image.Resampling.BOX).filter(ImageFilter.MaxFilter(3))
    if ImageStat.Stat(paper).stddev[0] < 18:
        return image
    paper = paper.filter(ImageFilter.GaussianBlur(1)).resize(image.size, Image.Resampling.BILINEAR)
    return ImageMath.lambda_eval(
        lambda px: px["ink"] * 255 / (px["paper"] + 1), ink=image, paper=paper
    ).convert("L")


def sharpen_soft_text(image):
    """Compare fine and broad edge detail before boosting blurred strokes."""
    sample = image.crop((0, 0, min(image.width, 1400), min(image.height, 1400)))

    def detail(radius):
        soft = sample.filter(ImageFilter.GaussianBlur(radius))
        return ImageStat.Stat(ImageChops.difference(sample, soft)).rms[0]

    if detail(1) < 0.42 * detail(2):
        return image.filter(ImageFilter.UnsharpMask(radius=1.4, percent=230, threshold=2))
    return image


def ocr(image, number):
    """Try different image treatments and keep the best reading for this page."""
    image = ImageOps.exif_transpose(image)
    if "A" in image.getbands():
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.getchannel("A"))
        image = background
    image = image.convert("L")
    stats = ImageStat.Stat(image)
    if stats.stddev[0] < 0.5:
        return Page(number, "", "ocr", 0, "Blank or unreadable page")
    # Dark paper in a dim photo can still have darker ink.
    if stats.median[0] < 100 and stats.mean[0] > stats.median[0]:
        image = ImageOps.invert(image)
    if max(image.size) > 3200:
        image.thumbnail((3200, 3200), Image.Resampling.LANCZOS)
    image = sharpen_soft_text(correct_lighting(image))
    scale = min(3, 3000 / max(image.size))
    if scale > 1.15 or scale < 1:
        image = image.resize(tuple(max(1, round(d * scale)) for d in image.size), Image.Resampling.LANCZOS)
    image = straighten(ImageOps.autocontrast(image, cutoff=(0, 1)))
    best = recognize(image, number, 1)
    if best.review:
        for angle in (0, 90, 270, 180):
            test = recognize(image.rotate(angle, expand=True), number, 6)
            if test.confidence * min(len(test.text), 100) > best.confidence * min(len(best.text), 100):
                best = test
            if not best.review:
                break
    return best


def scan_pages(path):
    """Detect image-heavy pages even when a selectable header looks readable."""
    try:
        listing = run(["pdfimages", "-list", str(path)]).decode(errors="replace")
    except ERRORS:
        return set()
    pages = set()
    for row in listing.splitlines():
        fields = row.split()
        if len(fields) < 14 or fields[2] != "image":
            continue
        try:
            width, height = map(int, fields[3:5])
            xppi, yppi = map(int, fields[-4:-2])
            # At least 25 square inches of raster content, excluding small logos.
            if min(width, height) >= 400 and min(xppi, yppi) > 0 and width * height >= 25 * xppi * yppi:
                pages.add(int(fields[0]))
        except ValueError:
            continue
    return pages


def pdf_pages(path):
    """Read embedded PDF text and use OCR for pages that need it."""
    raw = run(["pdftotext", "-layout", "-enc", "UTF-8", str(path), "-"])
    texts = raw.decode(errors="replace").removesuffix("\f").split("\f")

    mixed = scan_pages(path) if any(readable(t) and len(t.strip()) < 800 for t in texts) else set()

    def extract(pair):
        number, text = pair
        native = readable(text)
        if native and (number not in mixed or len(text.strip()) >= 800):
            return Page(number, text, "text")
        try:
            raster = run(
                [
                    "pdftoppm",
                    "-f",
                    str(number),
                    "-l",
                    str(number),
                    "-singlefile",
                    "-scale-to",
                    "3000",
                    "-gray",
                    "-png",
                    str(path),
                ]
            )
            with Image.open(BytesIO(raster)) as page:
                result = ocr(page, number)
            if native and result.text.strip():
                # Keep exact header text and add only new OCR lines from the image.
                existing = {" ".join(line.split()).casefold() for line in text.splitlines()}
                extra = [
                    line
                    for line in result.text.splitlines()
                    if " ".join(line.split()).casefold() not in existing
                ]
                if extra:
                    result.text = text.rstrip() + "\n" + "\n".join(extra)
                    result.method = "text+ocr"
                    return result
            if result.review and text.strip() and len(text.strip()) >= len(result.text):
                return Page(number, text, "text", review="Sparse text. Check the original page.")
            return result
        except ERRORS as exc:
            return Page(number, text, "text", review=f"OCR failed: {exc}")

    with ThreadPoolExecutor(max_workers=3) as workers:
        return list(workers.map(extract, enumerate(texts, 1)))


def extract_pages(path):
    """Choose a reader based on the file format and return numbered pages."""
    path = Path(path).resolve(strict=True)
    suffix = path.suffix.lower()
    if not suffix:
        with path.open("rb") as stream:
            if stream.read(5) == b"%PDF-":
                return pdf_pages(path)
    if suffix == ".pdf":
        return pdf_pages(path)
    if suffix in IMAGES:
        pages = []
        with Image.open(path) as image:
            for frame in range(getattr(image, "n_frames", 1)):
                image.seek(frame)
                pages.append(ocr(image, frame + 1))
        return pages
    if suffix in OFFICE:
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            profile = (folder / "profile").as_uri()
            run(
                [
                    "libreoffice",
                    "-env:UserInstallation=" + profile,
                    "--headless",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    temp,
                    str(path),
                ],
                env=dict(
                    os.environ, XDG_RUNTIME_DIR=temp, GSETTINGS_BACKEND="memory", SAL_USE_VCLPLUGIN="svp"
                ),
            )
            output = folder / (path.stem + ".pdf")
            if not output.exists():
                raise ValueError("Office file could not be converted to PDF")
            return pdf_pages(output)
    if suffix == ".p7m":
        with TemporaryDirectory() as temp:
            inner = Path(temp) / path.stem
            run(
                [
                    "openssl",
                    "cms",
                    "-verify",
                    "-binary",
                    "-noverify",
                    "-inform",
                    "DER",
                    "-in",
                    str(path),
                    "-out",
                    str(inner),
                ]
            )
            return extract_pages(inner)
    if suffix == ".xml":
        text = "\n".join(t.strip() for t in ElementTree.parse(path).getroot().itertext() if t.strip())
    elif suffix in (".txt", ".csv"):
        text = path.read_text(encoding="utf-8-sig")
    else:
        raise ValueError(f"Unsupported format {suffix}. Extract archives first.")
    return [Page(1, text, "text", review="" if text.strip() else "Empty document")]
