#!/usr/bin/env python3
"""Export a pair of committed revisions. The real index, refs and worktree are never changed."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "XMUOJ-AI/"
PRIVATE = re.compile(
    rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    rb"(?:sk-(?:proj-)?[A-Za-z0-9_-]{30,}|gh[pousr]_[0-9a-zA-Z]{30,}|github_pat_[a-zA-Z0-9_]{30,})|"
    rb"(?m:^(?:export )?(?:OJ_DB_ROOT|OJ_DB_PASSWORD|OJ_JUDGE_TOKEN|OJ_PROVIDER_KEY|DJANGO_SUPERUSER_PASSWORD|AGENT_MODEL_API_KEY)=[A-Za-z0-9_-]{24,}$)"
)


def git(*args, root=ROOT, env=None):
    return subprocess.check_output(["git", *args], cwd=root, env=env)


def revision(name):
    return git("rev-parse", "--verify", "--end-of-options", name+"^{commit}").strip().decode("ascii")


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            result.update(block)
    return result.hexdigest()


def check_path(name):
    item = PurePosixPath(name)
    if (item.is_absolute() or any(part in (".git", ".local", "..", "node_modules", "__pycache__", "user_credentials") for part in item.parts)
            or item.name in ("secret.key", ".env", "id_rsa", "id_ed25519") or item.name.startswith(".env.")
            or item.suffix.lower() in (".key", ".pem", ".p12", ".pfx", ".sqlite", ".sqlite3", ".gguf", ".onnx", ".safetensors", ".rdb", ".dump")
            or (name.startswith("backend/data/") and item.name not in (".gitkeep", "default.png", "favicon.ico"))):
        raise ValueError(f"Unexpected private or runtime file in Git tree: {name}")


def verify_source(path, target):
    algorithm = git("rev-parse", "--show-object-format").strip().decode("ascii")
    expected = {}
    for entry in git("ls-tree", "-rz", "--full-tree", target).split(b"\0"):
        if not entry:
            continue
        attrs, raw = entry.split(b"\t", 1)
        mode, kind, oid = attrs.decode().split()
        if kind != "blob" or mode not in ("100644", "100755"):
            raise ValueError("Unexpected file mode in release")
        name = raw.decode("utf-8")
        check_path(name)
        expected[PREFIX + name] = (mode, oid)
    with ZipFile(path) as archive:
        files = [item for item in archive.infolist() if not item.is_dir()]
        if len(files) != len(expected) or {item.filename for item in files} != set(expected):
            raise ValueError("Archive file list differs from the target commit")
        for item in files:
            data = archive.read(item)
            mode, oid = expected[item.filename]
            calculated = hashlib.new(algorithm, b"blob %d\0" % len(data) + data).hexdigest()
            if calculated != oid or bool((item.external_attr >> 16) & 0o111) != (mode == "100755"):
                raise ValueError(f"Archive content or mode mismatch: {item.filename}")
            if PRIVATE.search(data):
                raise ValueError(f"Possible credential in {item.filename}. Inspect locally before releasing.")
    return len(expected)


def verify_patch(patch, base, tree, directory):
    env = dict(os.environ, GIT_INDEX_FILE=str(directory/"verify-index"))
    git("read-tree", base, env=env)
    git("apply", "--cached", "--check", str(patch), env=env)
    git("apply", "--cached", str(patch), env=env)
    if git("write-tree", env=env).strip().decode() != tree:
        raise ValueError("Applied patch differs from the target tree")


def bundle_history(filename, base, target, directory):
    # A temporary bare repository supplies a named ref even for detached or historical targets.
    bare = directory/"refs.git"
    git("init", "--quiet", "--bare", str(bare))
    objects = git("rev-parse", "--path-format=absolute", "--git-path", "objects").decode().strip()
    (bare/"objects/info/alternates").write_text(objects+"\n", encoding="utf-8")
    branch = "refs/heads/delivery"
    git("update-ref", branch, target, root=bare)
    git("bundle", "create", str(filename), base+".."+branch, root=bare)
    git("bundle", "verify", str(filename))
    if git("bundle", "list-heads", str(filename)).decode().strip() != target+" "+branch:
        raise ValueError("Bundle head mismatch")


def verify_app_image(filename, target):
    """Check the Docker save metadata in the staged copy, without extracting any layers."""
    # Docker may write manifest.json after its config. Keep only small JSON candidates.
    configs = {}
    manifest = None
    with tarfile.open(filename, "r|gz") as archive:
        for item in archive:
            if not item.isfile() or item.size > 1024 * 1024:
                continue
            if item.name == "manifest.json":
                if manifest is not None:
                    raise ValueError("Duplicate Docker manifest")
                manifest = json.load(archive.extractfile(item))
            elif re.fullmatch(r"(?:blobs/sha256/[0-9a-f]{64}|[0-9a-f]{64}\.json)", item.name):
                data = archive.extractfile(item).read()
                if not data.startswith(b"{"):
                    continue
                config = json.loads(data)
                if "architecture" in config and "os" in config:
                    oid = hashlib.sha256(data).hexdigest()
                    if oid != PurePosixPath(item.name).stem:
                        raise ValueError("Docker image configuration digest mismatch")
                    configs[item.name] = config, oid
    if not isinstance(manifest, list) or len(manifest) != 1 or manifest[0].get("Config") not in configs:
        raise ValueError("Provide one Docker save image for the application")
    config, oid = configs[manifest[0]["Config"]]
    labels = config.get("config", {}).get("Labels") or {}
    if labels.get("org.opencontainers.image.revision") != target:
        raise ValueError("Application image revision differs from target")
    platform = config["os"] + "-" + config["architecture"]
    if filename.name != f"xmuoj-app-{platform}.tar.gz":
        raise ValueError("Application image platform differs from filename")
    return {"id": "sha256:"+oid, "platform": platform, "revision": target, "tags": manifest[0].get("RepoTags") or []}


def export(args):
    out = args.destination.expanduser().resolve()
    if out.exists() or out.is_relative_to(ROOT):
        raise ValueError("Choose a new directory outside the source checkout")
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Save outstanding work before exporting a committed release")
    base, target = revision(args.base), revision(args.target)
    if base == target:
        raise ValueError("Base and target must be different commits")
    git("merge-base", "--is-ancestor", base, target)
    git("diff", "--check", base, target)
    tree = git("rev-parse", target+"^{tree}").decode().strip()
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temporary:
        temp = Path(temporary)
        stage = temp/"release"
        stage.mkdir()
        patch = stage/"phase2.patch"
        patch.write_bytes(git("diff", "--binary", "--full-index", "--no-color", "--no-ext-diff", "--no-textconv", base, target))
        verify_patch(patch, base, tree, temp)
        source = stage/"XMUOJ-AI-phase2.zip"
        git("archive", "--format=zip", "--prefix="+PREFIX, "--output="+str(source), target)
        count = verify_source(source, target)
        bundle_history(stage/"phase2.bundle", base, target, temp)
        history = git("log", "--reverse", "--format=%H%x09%s", base+".."+target)
        (stage/"commits.tsv").write_bytes(history)
        (stage/"starter-20.zip").write_bytes(git("show", target+":docs/examples/starter-20.zip"))
        for extra in ("starter-readings.json", "starter-errors.json", "prerequisites-5.zip", "prerequisites-errors.json"):
            name = "docs/examples/" + extra
            if git("ls-tree", target, "--", name):
                (stage/extra).write_bytes(git("show", target+":"+name))
        if git("ls-tree", target, "--", "tools/retrieval/review.html"):
            from retrieval.review import form
            html = form(*(git("show", target+":tools/retrieval/"+name) for name in ("review.html", "graph.json", "graph-labels.json")))
            (stage/"graph-review.html").write_text(html, encoding="utf-8")
        base_path = "docs/reviews/phase2/load/"
        if git("ls-tree", target, "--", base_path+"expanded/mixed.json"):
            from acceptance.compact.timeline import page, SCENARIOS
            template = git("show", target+":tools/acceptance/compact/timeline.html")
            reports = {k: json.loads(git("show", target+":"+base_path+"expanded/"+k+".json")) for k in SCENARIOS}
            comparison = json.loads(git("show", target+":"+base_path+"contended/base.json"))
            (stage/"load-review.html").write_text(page(template, reports, comparison), encoding="utf-8")
        (stage/"compose.yaml").write_bytes(git("show", target+":deploy/compact/compose.yaml"))
        (stage/"init-env.py").write_bytes(git("show", target+":deploy/compact/init-env.py"))
        manifest = {"base": base, "target": target, "tree": tree, "commits": len(history.splitlines()), "files": count,
                    "bundle_ref": "refs/heads/delivery", "images": []}
        for image in args.image:
            if not re.fullmatch(r"xmuoj-[a-z0-9-]+\.tar\.gz", image.name) or not image.is_file() or (stage/image.name).exists():
                raise ValueError("Supply distinct, pre-verified xmuoj-*.tar.gz Docker archives")
            shutil.copyfile(image, stage/image.name)
            if image.name.startswith("xmuoj-app-"):
                manifest.setdefault("application_images", {})[image.name] = verify_app_image(stage/image.name, target)
            manifest["images"].append(image.name)
        if args.readme:
            body = args.readme.read_bytes()
            if PRIVATE.search(body):
                raise ValueError("Possible credential in the release notes")
            (stage/"README.md").write_bytes(body.replace(b"@BASE@", base.encode()).replace(b"@TARGET@", target.encode()))
        (stage/"release.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
        sums = {p.name: digest(p) for p in sorted(stage.iterdir())}
        (stage/"SHA256SUMS").write_text("".join(f"{value}  {name}\n" for name, value in sums.items()), encoding="utf-8")
        if any(digest(stage/name) != checksum for name, checksum in sums.items()):
            raise ValueError("Release changed during hashing")
        if out.exists():
            raise FileExistsError(out)
        stage.rename(out)
        print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--base", default=os.getenv("BASE_COMMIT", "8c2072c"))
    parser.add_argument("--target", default=os.getenv("TARGET_COMMIT", "HEAD"))
    parser.add_argument("--image", type=Path, action="append", default=[])
    parser.add_argument("--readme", type=Path)
    export(parser.parse_args())
