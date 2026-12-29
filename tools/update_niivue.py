"""Vendor NiiVue for the browser review page, as one self-contained ES module.

    python tools/update_niivue.py 1.0.0-rc.368

Checks the npm tarball against the registry checksum, then uses Bun to bundle
the standalone WebGL2 entry and its chunks into one file for offline use.

After an update, point the import at the top of ``static/review.js`` at the new file,
delete the old one, and run the test suite, which checks the two agree.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import re
import subprocess
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REGISTRY = "https://registry.npmjs.org/@niivue/niivue"
VENDOR_DIR = Path(__file__).resolve().parent.parent / "qc_server" / "static" / "vendor"
STANDALONE = "package/dist/standalone/"


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def verify(data: bytes, integrity: str) -> None:
    """Check the tarball against npm's ``sha512-<base64>`` integrity string."""
    algorithm, _, expected = integrity.partition("-")
    if algorithm != "sha512":
        raise SystemExit(f"Unexpected integrity algorithm '{algorithm}'.")
    actual = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
    if actual != expected:
        raise SystemExit("The downloaded package does not match the registry's checksum.")


def check_bundle(code: str) -> None:
    # The page serves this one file and nothing else, so it must not import anything.
    imports = re.findall(r'(?:^|[;}\n])\s*import\s*(?:[\w*{][^;]*?\bfrom\s*)?["\']([^"\']+)["\']', code)
    imports += re.findall(r'\bimport\(\s*["\']([^"\']+)["\']', code)
    if imports:
        raise SystemExit(f"The bundle imports other modules, which the page cannot serve: {sorted(set(imports))}")
    if not re.search(r"export\s*\{[^}]*\bNiiVue\b", code[-5000:]):
        raise SystemExit("The bundle does not export NiiVue.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", help="the NiiVue version to vendor, e.g. 1.0.0-rc.368")
    args = parser.parse_args(argv)

    meta = json.loads(fetch(f"{REGISTRY}/{args.version}"))
    tarball = fetch(meta["dist"]["tarball"])
    verify(tarball, meta["dist"]["integrity"])
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as package:
        scripts = [m for m in package if m.isfile() and m.name.startswith(STANDALONE) and m.name.endswith(".js")]
        package.extractall(tmp, members=scripts, filter="data")
        code = subprocess.check_output(
            ["bun", "build", STANDALONE + "niivue.webgl2.js", "--minify"], cwd=tmp, encoding="utf-8"
        )
        code = re.sub(r"^[ \t]+$", "", code, flags=re.M)  # Blank lines in embedded shaders.
        check_bundle(code)
        licenses = [package.extractfile(f"package/{name}").read() for name in ("LICENSE", "LICENSE.fsleyes-plugin-mrs")]

    VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    target = VENDOR_DIR / f"niivue-{meta['version']}.min.js"
    target.write_text(code, encoding="utf-8", newline="\n")
    (VENDOR_DIR / "LICENSE-niivue.txt").write_bytes(b"\n".join(licenses))
    print(f"Wrote {target} ({len(code.encode('utf-8')) / 1e6:.1f} MB), NiiVue {meta['version']}, {meta.get('license')}.")
    print("Now update the import at the top of static/review.js and remove the previous version.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
