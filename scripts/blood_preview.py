"""Smoke-test the compiled Blood preview against Sorta's shipped YAML and rule semantics."""

from pathlib import Path
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "crates/sorta-core/src/default_config.yaml"
RULES = """top_rule_wins: true
rules:
  - stay: true
    keywords: [draft]
  - folder: Finance
    keywords: [invoice, .csv]
  - folder: Documents
    keywords: [.pdf, .txt]
"""


class Preview(unittest.TestCase):
    def preview(self, config, *names):
        return subprocess.run(
            [BINARY, "--config-stdin", *names],
            input=config,
            encoding="utf-8",
            capture_output=True,
            timeout=10,
        )

    def expect(self, config, cases):
        result = self.preview(config, *cases)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        expected = "".join(
            f"MOVE {name} -> {folder}/{name}\n" if folder else f"KEEP {name}\n"
            for name, folder in cases.items()
        )
        self.assertEqual(result.stdout, expected)

    def test_scan_is_shallow_ordered_and_read_only(self):
        config = """top_rule_wins: true
ignore: ['skip*']
rules:
  - {folder: Medium, larger_than: 1 KB, smaller_than: 1.5 KB, keywords: [.pdf]}
  - {folder: Tiny, smaller_than: 1 KB}
"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sub").mkdir()
            for name, size in (("sub/child", 10), ("z.pdf", 1499), ("a.pdf", 1000),
                               ("b.pdf", 1500), ("c", 1), ("skip.pdf", 1200),
                               ("d.txt", 1200), (".hidden", 2), ("download.crdownload", 2)):
                (root / name).write_bytes(b"x" * size)
            (root / "link.pdf").symlink_to(root / "z.pdf")

            def snapshot():
                return {p.relative_to(root): (p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                        for p in root.rglob("*")}

            before = snapshot()
            result = subprocess.run([BINARY, "--scan", root], input=config, text=True,
                                    capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "KEEP a.pdf\nKEEP b.pdf\nMOVE c -> Tiny/c\nKEEP d.txt\nMOVE z.pdf -> Medium/z.pdf\n")
            why = subprocess.run([BINARY, "--scan-why", root], input=config, text=True,
                                 capture_output=True, timeout=10, check=True)
            self.assertIn("RULE 1: MOVE z.pdf -> Medium/z.pdf", why.stdout)
            self.assertIn("NO MATCH: KEEP a.pdf", why.stdout)
            self.assertEqual(snapshot(), before)
            with TemporaryDirectory() as other:
                alias = Path(other) / "alias"
                alias.symlink_to(root)
                for path in (str(alias), str(alias) + "/", str(root / "missing")):
                    bad = subprocess.run([BINARY, "--scan", path], input=config, text=True,
                                         capture_output=True, timeout=10)
                    self.assertGreater(bad.returncode, 0)
                    self.assertEqual(bad.stdout, "")

    def test_missing_metadata_cannot_trigger_a_fallback(self):
        result = self.preview("top_rule_wins: true\nrules: [{folder: A, larger_than: 2 MB}, {folder: B, catch_all: true}]", "a")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("--scan", result.stderr)

    def test_ignore_precedes_catch_all(self):
        self.expect("top_rule_wins: true\nignore: ['*.tmp']\nrules: [{folder: A, catch_all: true}]", {"a.txt": "A"})
        result = self.preview("top_rule_wins: true\nignore: ['*.tmp']\nrules: [{folder: A, catch_all: true}]", "a.tmp")
        self.assertEqual((result.returncode, result.stdout), (0, ""))

    def test_input_boundaries(self):
        limit = 256 * 1024
        padded = RULES.encode() + b"#" + b"x" * (limit - len(RULES.encode()) - 1)
        for data, code in ((padded, 0), (padded + b"x", 2), (b"\xff", 2), (b"", 2)):
            with self.subTest(size=len(data)):
                result = subprocess.run(
                    [BINARY, "--config-stdin", "letter.pdf"],
                    input=data, capture_output=True, timeout=10,
                )
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(result.stdout, b"" if code else b"MOVE letter.pdf -> Documents/letter.pdf\n")
                self.assertEqual(bool(result.stderr), bool(code))

    def test_shipped_rust_config(self):
        self.expect(DEFAULT_CONFIG.read_text(encoding="utf-8"), {
            "rapport final.PDF": "Documents",
            "été.HeIc": "Images",
            "clip.mkv": "Videos",
            "track.flac": "Music",
            "backup.tar.gz": "Archives",
            "tool.AppImage": "Installers",
            "photo.jpg.tmp": None,
            "README": None,
        })

    def test_stay_and_first_match_win(self):
        self.expect(RULES, {
            "Draft invoice.pdf": None,
            "2026-INVOICE.pdf": "Finance",
            "myinvoice.bin": "Finance",
            "numbers.CSV": "Finance",
            "letter.pdf": "Documents",
            "plain.txt": "Documents",
            "picture.png": None,
        })

    def test_all_any_and_catch_all_in_priority_order(self):
        config = """top_rule_wins: true
rules:
  - {folder: Tax, keywords: [tax, '2025', .pdf, '!draft'], match: all}
  - {folder: Papers, keywords: [.pdf, invoice], match: any}
  - {folder: Rest, catch_all: true}
"""
        self.expect(config, {
            "Tax-2025.PDF": "Tax",
            "tax-2025-DRAFT.pdf": "Papers",
            "tax-2024.pdf": "Papers",
            "invoice.csv": "Papers",
            "tax-2025.txt": "Rest",
            "README": "Rest",
        })

    def test_every_list_of_words_has_to_fit(self):
        # From config.rs::every_list_of_words_has_to_fit. A label never filters names.
        self.expect("""top_rule_wins: true
rules:
  - {name: Client records, folder: Acme, all_of: [[.pdf, .docx], [invoice, bill], acme, '!draft']}
  - {folder: Old, keywords: [invoice, .pdf]}
""", {
            "Acme invoice.pdf": "Acme",
            "BILL acme.docx": "Acme",
            "Acme invoice draft.pdf": "Old",
            "Acme invoice.txt": "Old",
            "Acme.pdf": "Old",
            "Acme note.txt": None,
        })

    def test_all_of_requires_both_keywords_and_groups(self):
        self.expect("""top_rule_wins: true
rules:
  - {folder: Acme, keywords: [.pdf, .docx], all_of: [[invoice, bill], acme, ['!draft']]}
""", {
            "Acme bill.docx": "Acme",
            "Acme invoice.csv": None,
            "invoice.pdf": None,
            "Acme bill draft.pdf": None,
        })

    def test_wildcard_with_negated_extension(self):
        self.expect("""top_rule_wins: true
rules:
  - {folder: Archive, keywords: ['*', '!.tmp'], match: all}
""", {"report.TMP": None, "file.tmp.txt": "Archive", "README": "Archive"})

    def test_reject_entire_config_before_printing_any_decision(self):
        for invalid in (
            "  - {folder: Lost, keywords: [note], all_of: [['regex(']]}\n",
            "  - {folder: Empty, keywords: [note], all_of: [[]]}\n",
            "  - {folder: Bad, all_of: invoice}\n",
            "  - {folder: Bad, name: [label], keywords: [.png]}\n",
            "  - folder: Bad\n    keywords: [",
            "  - folder: ../outside\n    keywords: [.png]\n",
            "  - folder: Images\n    keywords: [.png]\n    unknown: true\n",
            "  - trash: true\n    keywords: [.png]\n",
            "  - {folder: Images, keywords: [.png], match: unknown}\n",
            "  - {folder: Images, keywords: [.png, '!regex(^draft)'], match: all}\n",
        ):
            with self.subTest(invalid=invalid):
                result = self.preview(RULES + invalid, "letter.pdf", "picture.png")
                self.assertEqual(result.stdout, "")
                self.assertTrue(result.stderr.strip())
                self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 blood_preview.py PATH_TO_SORTA_PREVIEW")
    BINARY = Path(sys.argv.pop()).resolve(strict=True)
    unittest.main()
