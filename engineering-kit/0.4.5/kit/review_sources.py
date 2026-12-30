"""Local source-review records for a native, already prepared ORDER.json."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from assign import engine,evidence
def main():
    cli=argparse.ArgumentParser()
    for key in ("order","scope","artifact","sources"):cli.add_argument(key,type=Path)
    cli.add_argument("--review",type=Path)
    a=cli.parse_args()
    order=engine.get_order(a.order)
    scope=engine.get(a.scope)
    engine.check_record(order,scope)
    data=(order,a.artifact.read_text(encoding="utf-8-sig"),engine.get(a.sources))
    result=evidence.check(*data,engine._bounded_json(a.review,4*1024*1024)) if a.review else evidence.draft(*data)
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":
    try:main()
    except (KeyError,OSError,ValueError,TypeError,RecursionError):sys.exit("Review refused. Check the order, independent reviewer, sources and exact material.")
