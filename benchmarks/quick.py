"""Measure complete CLI startup, conversion, XML checks and file output."""
from pathlib import Path
from statistics import median
from subprocess import run
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

CLI = Path(__file__).resolve().parents[1] / "cli.py"


def measure(size, markdown):
    paragraph = ("## 排版验证\n**重点**" if markdown else "一、排版验证\n内容") + "正文" * 45 + "\n"
    text = (paragraph * (size // len(paragraph) + 1))[:size]
    samples = []
    with TemporaryDirectory() as directory:
        for _ in range(5):
            start = perf_counter()
            run([sys.executable, str(CLI), "quick", "--json"], cwd=directory,
                input=text, text=True, check=True, capture_output=True)
            samples.append((perf_counter()-start)*1000)
    return median(samples)


if __name__ == "__main__":
    for count, goal in [(1000, 100), (10000, 300), (50000, 1000)]:
        for md in (False, True):
            print(count, "Markdown" if md else "Text", f"{measure(count, md):.1f} ms (goal < {goal})")
