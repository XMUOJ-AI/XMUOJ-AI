"""Compare restored synthetic test data with the two versioned exercise packs."""
import json
from zipfile import ZipFile


def verify_suites(directory, installed, expanded):
    packs = [("starter-20.zip", 20)]
    if expanded:
        packs.append(("prerequisites-5.zip", 5))
    seen = set()
    total = 0
    for name, count in packs:
        with ZipFile(directory / name) as archive:
            for index in range(1, count + 1):
                record = json.loads(archive.read(f"{index}/problem.json"))
                key = record["display_id"]
                if key in seen or key not in installed:
                    raise ValueError("Missing or repeated exercise in the restored bank")
                seen.add(key)
                folder, size = installed[key]
                if size != len(record["test_case_score"]) or size < 1:
                    raise ValueError("Incorrect test count after restart")
                for number in range(1, size + 1):
                    for ext in ("in", "out"):
                        filename = f"{number}.{ext}"
                        target = folder / filename
                        if (target.is_symlink() or not target.is_file()
                                or target.read_bytes() != archive.read(f"{index}/testcase/{filename}")):
                            raise ValueError("Test data differ from the release pack")
                total += size
    if seen != set(installed):
        raise ValueError("Unexpected exercises in the restored bank")
    return total
