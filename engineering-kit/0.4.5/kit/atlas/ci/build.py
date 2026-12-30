from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import atlas
if __name__=="__main__":
    if len(sys.argv)!=2:sys.exit("build.py NEW_FOLDER")
    try:
        target=atlas.output_path(sys.argv[1])
        atlas.style()
        examples=[]
        for file in sorted((atlas.HERE/"examples").glob("*.json")):
            data=atlas.load(file)
            atlas.verify(data)
            examples.append((file.stem,data))
        atlas.require(examples,"No examples found")
        target.mkdir(exist_ok=False)
        for name,data in examples:
            atlas.build(data,target/name)
    except (ValueError,OSError,TypeError,KeyError) as exc:
        print("Atlas rejected:",str(exc) if type(exc) is ValueError else type(exc).__name__,file=sys.stderr)
        sys.exit(2)
