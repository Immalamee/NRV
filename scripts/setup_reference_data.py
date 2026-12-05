"""Install the official reference tables needed by a clean checkout."""
from hashlib import sha256
from os import getenv
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(getenv("NRV_STORAGE_ROOT", str(Path(__file__).resolve().parents[1] / "app" / "storage"))).expanduser()
TABLES = (
    ("ame2020/mass_1.mas20.txt", "https://www-nds.iaea.org/amdc/ame2020/mass_1.mas20.txt",
     "e8599c6d7f724fac91934e59f1b9de8fb8f63e820f4b39456b790665ed2a3307"),
    ("nubase2020/nubase_3.mas20.txt", "https://www-nds.iaea.org/amdc/ame2020/nubase_3.mas20.txt",
     "87c17e1d7113c68f4fe1c65b5174f36fbc51d8dc7befe105f31df0eaf97b67c4"),
)


def main():
    for relative, url, expected in TABLES:
        path = ROOT / "external" / relative
        if path.exists():
            print(f"Kept existing {relative}")
            continue
        try:
            request = Request(url, headers={"User-Agent": "NRV (scientific reference setup)"})
            with urlopen(request, timeout=25) as source:
                data = source.read(2 << 20)
        except URLError as error:
            raise SystemExit(f"Could not download {relative}: {error}") from error
        if sha256(data).hexdigest() != expected:
            raise SystemExit(f"Checksum mismatch: {relative}")
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
            tmp = Path(temporary.name)
            temporary.write(data)
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        print(f"Installed {relative}")


if __name__ == "__main__":
    main()
