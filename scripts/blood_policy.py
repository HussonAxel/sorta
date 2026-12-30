"""Review any change to the preview's local-only dependency and capability graph."""

from hashlib import sha256
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1] / "blood"
MEMBERS = ("sorta_core", "sorta_cli", "sorta_app", "sorta_os", "sorta_words", "sorta_parsers")


def approved():
    # Omitted caps give local packages full host access. Require explicit caps
    # and allow only the pinned YAML dependency, without FFI or extra grants.
    members = ", ".join(f'"{name}"' for name in MEMBERS)
    yield "workspace.blood", f'Workspace {{ toolchain: "0.0.28" members: [{members}] }}'
    for name in MEMBERS:
        permissions = "caps: []"
        if name == "sorta_os": permissions = "caps: [.Fs]"
        if name == "sorta_cli":
            permissions = """
                caps: [.Env, .Stdio, .Fs]
                entry: "sorta_cli.main"
                deps: [Dep { name: "sorta_core", caps: [] }, Dep { name: "sorta_parsers", caps: [] }, Dep { name: "sorta_os", caps: [.Fs] }]
            """
        if name == "sorta_parsers":
            permissions += ' deps: [Dep { name: "sorta_core", caps: [] }, Dep { name: "yaml", source: .Blood, caps: [] }]'
        yield f"{name}/package.blood", f'Package {{ name: "{name}" src: "src" {permissions} }}'


def normalize(text):
    return " ".join(text.split())


def check(manifests):
    expected = dict(approved())
    for path in sorted(manifests.keys() | expected.keys()):
        if normalize(manifests.get(path, "")) != normalize(expected.get(path, "")) or path not in expected:
            raise ValueError(f"{path}: unapproved Blood manifest. Review the capability graph.")


class ManifestPolicy(unittest.TestCase):
    def test_yaml_lock(self):
        # Review the source, commit and content digest before changing the pin.
        self.assertEqual(
            sha256((ROOT / "package.lock").read_bytes()).hexdigest(),
            "ff9a93d1eff01051964b5b107a40af4b1c1f2fe58e77fef59f4c3cb2a35cb12e",
        )

    def test_workspace(self):
        actual = {
            str(path.relative_to(ROOT)): path.read_text()
            for path in ROOT.rglob("*.blood")
            if path.name in ("package.blood", "workspace.blood")
        }
        check(actual)

    def test_forbidden_changes(self):
        for change in ("", "caps: [.Net]", "caps: [] test_caps: [.Net]", "caps: [] ffi: Ffi {}"):
            manifests = dict(approved())
            key = "sorta_cli/package.blood"
            manifests[key] = manifests[key].replace("caps: [.Env, .Stdio, .Fs]", change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                check(manifests)


if __name__ == "__main__":
    unittest.main()
