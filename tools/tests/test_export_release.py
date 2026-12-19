"""Regression for releases targeting a historical commit while a newer checkout exists."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.repo = self.root / "project"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "automation@example.invalid")
        self.git("config", "user.name", "Local test")
        self.git("config", "commit.gpgSign", "false")
        for folder in ("tools", "deploy/compact", "docs/examples"):
            (self.repo/folder).mkdir(parents=True)
        shutil.copyfile(Path(__file__).resolve().parents[1]/"export_release.py", self.repo/"tools/export_release.py")
        for name in ("deploy/compact/compose.yaml", "deploy/compact/init-env.py", "docs/examples/starter-20.zip"):
            (self.repo/name).write_bytes(b"fixture")
        self.base = self.commit("base")
        self.extras = ("starter-readings.json", "starter-errors.json", "prerequisites-5.zip", "prerequisites-errors.json")
        for name in self.extras:
            (self.repo/"docs/examples"/name).write_bytes(b"[]")
        self.target = self.commit("release")
        (self.repo/"docs/examples/starter-errors.json").write_bytes(b"[1]")
        self.tip = self.commit("later")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo).strip().decode()

    def commit(self, message):
        self.git("add", ".")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def export(self, revision, platform="arm64"):
        image = self.root/"xmuoj-app-linux-arm64.tar.gz"
        conf = {"os": "linux", "architecture": platform, "config": {"Labels": {"org.opencontainers.image.revision": revision}}}
        cfg = json.dumps(conf).encode()
        name = "blobs/sha256/" + hashlib.sha256(cfg).hexdigest()
        with tarfile.open(image, "w:gz") as output:
            for path, data in [(name, cfg), ("manifest.json", json.dumps([{"Config": name}]).encode())]:
                info = tarfile.TarInfo(path)
                info.size = len(data)
                output.addfile(info, io.BytesIO(data))
        return subprocess.run([sys.executable, "tools/export_release.py", str(self.root/"out"), "--base", self.base,
                               "--target", self.target, "--image", str(image)], cwd=self.repo, capture_output=True, text=True)

    def test_source_sidecars_and_history_share_the_requested_target(self):
        result = self.export(self.target)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = self.root/"out"
        manifest = json.loads((out/"release.json").read_text())
        self.assertEqual(manifest["commits"], 1)
        self.assertEqual(manifest["tree"], self.git("rev-parse", self.target+"^{tree}"))
        with ZipFile(out/"XMUOJ-AI-phase2.zip") as src:
            for name in self.extras:
                self.assertEqual((out/name).read_bytes(), b"[]")
                self.assertEqual(src.read("XMUOJ-AI/docs/examples/"+name), b"[]")
        self.assertEqual(self.git("rev-parse", "HEAD"), self.tip)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_reject_mismatched_image_without_publishing_partial_output(self):
        for revision, platform in ((self.tip, "arm64"), (self.target, "amd64")):
            with self.subTest(revision=revision, platform=platform):
                result = self.export(revision, platform)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Application image", result.stderr)
                self.assertFalse((self.root/"out").exists())
