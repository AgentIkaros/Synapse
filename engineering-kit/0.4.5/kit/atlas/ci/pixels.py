import sys,struct,json
from pathlib import Path
root=Path(sys.argv[1])
images=sorted(root.glob('*.png'))
assert len(images)==2
frames=[p.read_bytes() for p in images]
assert all(p.startswith(b"\x89PNG\r\n\x1a\n") for p in frames)
assert frames[0]!=frames[1] and frames[0][16:24]==frames[1][16:24]
rows=json.loads((root/"positions.json").read_text("utf8"))
assert rows and all(x["dot"]==x["label"] for x in rows)
print("Frames differ, dimensions and node positions agree",struct.unpack(">II",frames[0][16:24]))
