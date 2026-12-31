"""Optional offline account-capacity test. No server or external network."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from test_public_release import PublicMemory
from public_smem.intelligence import Book, Details


def run(count=1000):
    with tempfile.TemporaryDirectory() as tmp:
        store = PublicMemory(tmp, "https://issuer.example/", "ab"*32, max_users=count)
        def write(i):
            with store.open(str(i)) as m, m._conn:
                Book(m, "demo").save(f"synthetic:{i}", "fact", Details(key="label"))

        def verify(i):
            with store.open(str(i), read_only=True) as m:
                values = [r["text"] for r in Book(m, "demo").live]
                if values != [f"synthetic:{i}"]:
                    raise AssertionError(i)

        with ThreadPoolExecutor(2) as pool:
            list(pool.map(write,range(count)))
            list(pool.map(verify,range(count)))
        files = list(Path(tmp).glob("*.sqlite3"))
        if len(files) != count:
            raise AssertionError(len(files))
        print("Synthetic stores verified",count,"bytes",sum(f.stat().st_size for f in files))


if __name__ == "__main__":
    run()
