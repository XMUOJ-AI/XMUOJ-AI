"""Offline volume copies for the pinned compact stack. Never stops services or replaces a used site."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

MOUNTS = {"oj-postgres": {"/var/lib/postgresql/data": "postgres"}, "oj-redis": {"/data": "redis"},
          "backend": {"/data": "application", "/data/test_case": "cases"}}
RESOURCE = "com.docker.compose."
EMPTY = 'first=$(find /snapshot -mindepth 1 -print -quit) && test -z "$first"'
DATABASE = 'test "$(cat /snapshot/PG_VERSION)" = 16 && test ! -e /snapshot/postmaster.pid'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def field(container, key):
    # Read only the requested field, never Config.Env.
    raw = docker("inspect", "--type", "container", "--format", "{{json ."+key+"}}", container)
    return json.loads(raw)


def check_idle(volume):
    require(not docker("ps", "-q", "--filter", "volume="+volume), "Volume is still mounted by a running container")


def inspect_project(project, restoring):
    require(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", project), "Provide the exact local Compose project name")
    images, volumes = {}, {}
    for role, mounts in MOUNTS.items():
        found = docker("ps", "-aq", "--filter", "label="+RESOURCE+"project="+project,
                       "--filter", "label="+RESOURCE+"service="+role).splitlines()
        require(len(found) == 1, "Expected one local container for "+role)
        container = found[0]
        expected = "created" if restoring else "exited"
        require(field(container, "State.Status") == expected, role+" must be "+expected)
        if not restoring and role != "backend":
            require(field(container, "State.ExitCode") == 0, role+" did not shut down cleanly")
        if role == "oj-postgres":
            require(re.fullmatch(r"pgvector/pgvector:pg16@sha256:[0-9a-f]{64}", field(container, "Config.Image")),
                    "Only the compact PostgreSQL 16 image is supported")
        images[role] = field(container, "Image")
        actual = {m["Destination"]: m.get("Name") for m in field(container, "Mounts") if m["Type"] == "volume"}
        for target, key in mounts.items():
            volume = project+"_"+key
            require(actual.get(target) == volume, "Unexpected volume mapping for "+key)
            labels = json.loads(docker("volume", "inspect", "--format", "{{json .Labels}}", volume)) or {}
            require(labels.get(RESOURCE+"project") == project and labels.get(RESOURCE+"volume") == key,
                    "Require a Compose-owned volume for "+key)
            check_idle(volume)
            volumes[key] = volume
    return images, volumes


def helper(image, volume, command, *, destination=None, source=None):
    check_idle(volume)
    mount = "type=volume,src="+volume+",dst=/snapshot,volume-nocopy"
    if source is None:
        mount += ",readonly"
    subprocess.run(["docker", "run", "--rm", "--pull=never", "-i", "--user", "0:0", "--network", "none",
                    "--read-only", "--security-opt", "no-new-privileges", "--mount", mount, "--entrypoint", "sh",
                    image, "-ec", command], check=True, stdin=source or subprocess.DEVNULL, stdout=destination or subprocess.DEVNULL)


def digest(stream):
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1024*1024), b""):
        value.update(block)
    return value.hexdigest()


def archive(directory, images, volumes):
    require(not directory.exists(), "Choose a new private backup directory")
    with tempfile.TemporaryDirectory(dir=directory.parent) as temporary:
        stage = Path(temporary)/"snapshot"
        stage.mkdir(mode=0o700)
        sums = {}
        for key, volume in volumes.items():
            path = stage/(key+".tar.gz")
            with path.open("xb") as output:
                prefix = DATABASE+" || exit 1; " if key == "postgres" else ""
                helper(images["oj-postgres"], volume, prefix+"tar --numeric-owner -czpf - -C /snapshot .", destination=output)
            with path.open("rb") as stream:
                sums[key] = digest(stream)
        for volume in volumes.values():
            check_idle(volume)
        manifest = {"format": 1, "images": images, "sha256": sums}
        (stage/"manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8")
        require(not directory.exists(), "Destination now exists")
        stage.rename(directory)


def restore(directory, images, volumes):
    # Only for a trusted backup, never third-party archives. Never extract files on the host.
    manifest = json.loads((directory/"manifest.json").read_bytes())
    require(manifest.get("format") == 1 and manifest.get("images") == images, "Restore with the original image IDs")
    sums = manifest.get("sha256", {})
    require(set(sums) == set(volumes), "Incomplete manifest")
    image = images["oj-postgres"]
    for key, volume in volumes.items():
        path = directory/(key+".tar.gz")
        require(not path.is_symlink() and path.is_file(), "Missing or irregular archive for "+key)
        with path.open("rb") as stream:
            require(digest(stream) == sums[key], "Checksum mismatch for "+key)
        try:
            helper(image, volume, EMPTY)
        except subprocess.CalledProcessError:
            raise ValueError("Target volume must be empty and readable: "+key) from None
    # Each target must still be empty at the instant we start writing it.
    for key, volume in volumes.items():
        with (directory/(key+".tar.gz")).open("rb") as stream:
            require(digest(stream) == sums[key], "Archive changed during restore")
            stream.seek(0)
            helper(image, volume, EMPTY+" || exit 1; tar --numeric-owner -xzpf - -C /snapshot", source=stream)
        if key == "postgres":
            helper(image, volume, DATABASE+" || exit 1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("save", "restore-new"))
    parser.add_argument("project", help="Exact Docker Compose project name on the current Docker host")
    parser.add_argument("directory", type=Path, help="Private snapshot outside this checkout")
    options = parser.parse_args()
    os.umask(0o077)
    target = options.directory.expanduser()
    directory = target.resolve()
    require(not target.is_symlink() and not directory.is_relative_to(Path(__file__).resolve().parents[2]),
            "Use a private directory outside the repository")
    restoring = options.action == "restore-new"
    images, volumes = inspect_project(options.project, restoring)
    (restore if restoring else archive)(directory, images, volumes)
    print(json.dumps({"action": options.action, "volumes": sorted(volumes), "services_started": False}))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print("Snapshot stopped.", error, file=sys.stderr)
        sys.exit(1)
