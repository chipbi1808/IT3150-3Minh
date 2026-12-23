"""Measure CER and WER on the two manual transcriptions and saved OCR runs.

Run with the path to IT3150-3Minh-develop/output/toan as the sole argument.
"""

import argparse
import csv
from pathlib import Path
import re
import sys
import unicodedata


PAPERS = ("toan_1", "toan_2")
STAGES = {
    "hunyuan": "before_hunyuan.md",
    "svtr_with_fallback": "before_svtr.md",
    "before_deepseek": "before_selected.md",
    "after_deepseek": "document.md",
}


def normalize(text):
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"^[ \t]*(?:#{1,6}|[-*+•.])[ \t]+", "", text, flags=re.MULTILINE)
    text = text.replace("**", "").replace("$", "")
    text = re.sub(r"\^(?:\{\\prime\}|\\prime\b)", "'", text)
    text = re.sub(r"([_^])\{([a-zA-Z0-9])\}", r"\1\2", text)
    text = re.sub(r"(?<=\))[^\S\n]+(?=\()", "", text)
    text = re.sub(r"[^\S\n]+(?=[,.:;])", "", text)
    return " ".join(text.split())


def distance(reference, prediction):
    previous = list(range(len(prediction) + 1))
    for row, expected in enumerate(reference, start=1):
        current = [row]
        for col, actual in enumerate(prediction, start=1):
            current.append(min(
                previous[col] + 1,
                current[col - 1] + 1,
                previous[col - 1] + (expected != actual),
            ))
        previous = current
    return previous[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ocr_output", type=Path)
    args = parser.parse_args()
    writer = csv.writer(sys.stdout)
    writer.writerow(("paper", "stage", "character_edits", "reference_characters",
                     "word_edits", "reference_words", "CER (%)", "WER (%)"))
    for stage, filename in STAGES.items():
        totals = [0, 0, 0, 0]
        for paper in PAPERS:
            reference = normalize(Path(__file__).with_name(f"{paper}.md").read_text(encoding="utf-8"))
            path = args.ocr_output / paper / "ocr_run" / filename
            prediction = normalize(path.read_text(encoding="utf-8"))
            words = reference.split()
            counts = (distance(reference, prediction), len(reference),
                      distance(words, prediction.split()), len(words))
            totals = [total + count for total, count in zip(totals, counts)]
            write_row(writer, paper, stage, counts)
        write_row(writer, "micro", stage, totals)


def write_row(writer, paper, stage, counts):
    char_edits, chars, word_edits, words = counts
    writer.writerow((paper, stage, *counts, f"{100 * char_edits / chars:.2f}",
                     f"{100 * word_edits / words:.2f}"))


if __name__ == "__main__":
    main()
