from pathlib import Path
import sys,copy,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import atlas
examples=[atlas.load(f) for f in sorted((atlas.HERE/"examples").glob("*.json"))]
assert len(examples)==5 and len(atlas.export())>=6
for d in examples:
    atlas.verify(d)
    for field in ("duplicate","coverage","endpoint"):
        x=copy.deepcopy(d)
        if field=="duplicate":x["nodes"].append(x["nodes"][0])
        if field=="coverage":x["coverage"]["checked"]+=1
        if field=="endpoint":x["edges"][0]["b"]="none"
        try:atlas.verify(x)
        except ValueError:continue
        raise ValueError(field)
case=copy.deepcopy(examples[0])
case["groups"]+=["第三组","第四组"]
for n in case["nodes"][:2]:n["group"]=3
edge=dict(case["edges"][0],a="f0",b="f1")
case["edges"].append(edge)
atlas.verify(case)
assert 390+218*3+290<1380 and "0 0 1380" in atlas.html([case])
assert atlas.spreadsheet(examples)==(atlas.HERE/"references.csv").read_bytes()
print("5 fixtures + 15 negative checks")
