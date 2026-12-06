import hashlib
import json
from pathlib import Path

import physics_writer as pw


CACHE = Path(__file__).resolve().parents[1] / "extracted_shanghai" / "cache" / "physics"


def build_physics(name, shapes, **options):
    digest = hashlib.sha256()
    digest.update(json.dumps([name, options], sort_keys=True).encode())
    for filename in ("cms.py", "physics_writer.py", "havok_tag.py", "gmod_cache.py"):
        digest.update(Path(__file__).with_name(filename).read_bytes())
    for shape in shapes:
        digest.update(json.dumps([shape.name, shape.material, shape.filter]).encode())
        digest.update(shape.tris.astype("<f8").tobytes())
    CACHE.mkdir(parents=True, exist_ok=True)
    target = CACHE / (digest.hexdigest() + ".physics")
    checksum = target.with_suffix(".sha256")
    if target.exists() and checksum.exists():
        result = target.read_bytes()
        if hashlib.sha256(result).hexdigest() == checksum.read_text():
            print("  cached collision", name, flush=True)
            return result
    result = pw.build_physics(name, shapes, **options)
    temporary = target.with_suffix(".tmp")
    temporary.write_bytes(result)
    temporary.replace(target)
    checksum.write_text(hashlib.sha256(result).hexdigest())
    print("  saved collision", name, flush=True)
    return result
