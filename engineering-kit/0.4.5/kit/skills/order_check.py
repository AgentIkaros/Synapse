"""Lint one local batch of redacted work orders. This is never a dispatch or access check."""
from pathlib import Path
import re,json,sys,unicodedata

FIELDS = ("目标","范围","不做","产出","完成标准","回报","线名","任务号","版本","开工","通知",
          "规则依据","权限","度量","护栏","复述","自审","复查条件")

def canonical(value):
    if not isinstance(value,str) or len(value)>512:
        raise ValueError("path")
    parts = unicodedata.normalize("NFKC",value).replace("\\","/").casefold().split("/")
    if any(not p or p in {".",".."} or p!=p.strip() or p.endswith(".")
           or re.search(r'[:*?"<>|\x00-\x1f]',p)
           or re.fullmatch(r"(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?",p) for p in parts):
        raise ValueError("use explicit project-relative paths")
    return tuple(parts)

def lint(rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=100:
        raise ValueError("expected a nonempty batch")
    errors,seen,paths,inputs = [],set(),{},set()
    for i,row in enumerate(rows):
        def fail(code):
            errors.append([i,code])
        if not isinstance(row,dict):
            fail("object")
            continue
        if set(row)-set(FIELDS)-{"写入集","删减","量化上限","只读","可读输入","冻结输入","直属上级"}:
            fail("unexpected-field")
        if any(not isinstance(row.get(k),str) or not row[k].strip() for k in FIELDS):
            fail("missing-field")
        else:
            identity = tuple(row[k].strip().casefold() for k in ("任务号","版本","线名"))
            if identity in seen: fail("duplicate-order")
            seen.add(identity)
        if any(type(row.get(k)) is not bool for k in ("只读","删减")):
            fail("expected-flags")
        if row.get("删减") is True:
            limit=row.get("量化上限")
            if (not isinstance(limit,dict) or set(limit)!={"值","单位","依据"}
                or type(limit["值"]) is not int or limit["值"]<0
                or any(not isinstance(limit[k],str) or not limit[k].strip() for k in ("单位","依据"))):
                fail("need-measured-limit")
            if row.get("只读") is True: fail("read-only-reduction")
        if any(k in row for k in ("可读输入","冻结输入","直属上级")):
            parent=row.get("直属上级")
            if (not isinstance(parent,str) or not re.fullmatch("[a-z][a-z0-9-]{0,47}",parent)
                or parent in {"owner","user","human","client","end-user",str(row.get("线名")).casefold()}):
                fail("parent-only")
            try:
                rd,fr=row["可读输入"],row["冻结输入"]
                if not all(type(a) is list and len(a)<=100 for a in [rd,fr]):raise ValueError()
                reads={canonical(n) for n in rd}
                frozen={canonical(n) for n in fr}
                if not frozen<=reads or len(reads)!=len(rd) or len(frozen)!=len(fr):raise ValueError()
                inputs.update(reads)
            except (KeyError,ValueError):fail("inputs")
        writes = row.get("写入集")
        if not isinstance(writes,list) or len(writes)>100 or bool(writes)==row.get("只读"):
            fail("write-set")
            continue
        for name in writes:
            try: key=canonical(name)
            except ValueError:
                fail("invalid-relative-path")
                continue
            if key in paths:
                fail("overlap")
            else:
                paths[key]=i
    ordered = sorted(paths)
    for key in ordered:
        if any(r[:len(key)]==key or key[:len(r)]==r for r in inputs):errors.append([paths[key],"input-write"])
    stack=[]
    for key in ordered:
        while stack and key[:len(stack[-1])] != stack[-1]:
            stack.pop()
        if stack:
            errors.append([paths[key],"overlap"])
        stack.append(key)
    return dict(schema_valid=not errors,errors=errors,authority_checked=False,
                grants_authority=False,dispatch=False,executed=False)

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    from select_skills import read_json
    try:
        if len(sys.argv)!=2:raise ValueError()
        result=lint(read_json(Path(sys.argv[1])))
        print(json.dumps(result,separators=(",",":")))
        sys.exit(0 if result["schema_valid"] else 1)
    except (ValueError,KeyError,TypeError,OSError,RecursionError):
        print('{"schema_valid":false,"grants_authority":false,"dispatch":false}')
        sys.exit(2)
