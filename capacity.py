"""Conservative cgroup memory headroom for adaptive memory-work admission."""
from pathlib import Path

def memory_headroom(root=Path("/sys/fs/cgroup")):
    try:
        cap=(root/"memory.max").read_text().strip()
        if cap=="max":
            return None
        return max(0,int(cap)-int((root/"memory.current").read_text()))
    except (OSError,ValueError):
        return None
