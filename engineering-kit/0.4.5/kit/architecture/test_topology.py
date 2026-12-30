"""Local invariants for the shareable template. All identities are synthetic."""
import json
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import roles

def text(path):
    return (ROOT/path).read_text("utf-8-sig")

def read(path):
    return json.loads(text(path))

W=read("workflow.json")
C=read("contract.json")
T=read(C["artifacts"]["conversations"])
H=C["hierarchy"]
NAME=read("credit.json")["by"]
VIEWS=("01-collaboration","02-research","03-conversation-topology")

class Topology(unittest.TestCase):
    def test_shared_version(self):
        self.assertEqual(W["contract"],C)
        for key in ("hierarchy","kit","edition","binding","checkpoint"):
            self.assertEqual(T[key],C[key])
        self.assertFalse(T["installed"] or T["live_threads"] or T["dispatch"])
        self.assertEqual(H["label"],"Always On Agent")
        self.assertFalse(any(H[k] for k in ("requires_product","grants_authority","direct_worker_to_owner")))

    def test_return_channel(self):
        self.assertEqual(H["workers_report_to"],"parent")
        self.assertEqual(H["project_lead"],"P0")
        self.assertEqual({r["id"]:r["escalate"] for r in W["roles"]},
                         {"P0":H["display_zh"],**{"P"+str(i):"P0" for i in range(1,10)}})
        via={e["id"]:e["via"] for e in W["edges"] if "via" in e}
        self.assertEqual(via,dict.fromkeys(["A01","A09","A10","A11","A26","A28","A29"],H["entry"]))
        for role in ("P0","P3"):
            doc=roles.load()
            row=next(r for r in doc["roles"] if r["id"]==role)
            row["escalate"]=row["face"][-1]="机主"
            self.assertRaises(ValueError,roles.validate,doc)

    def test_overview(self):
        items={n["id"]:n for n in T["overview"]["nodes"]}
        relations={(e["src"],e["dst"]) for e in T["overview"]["edges"]}
        self.assertEqual(relations,{("owner","entry"),("entry","A0"),("entry","B0"),("A0","A1"),("B0","B1")})
        self.assertEqual(items["entry"]["role"],H["entry"])
        self.assertEqual(items["entry"]["title"],H["label"])
        for key in ("A","B"):
            self.assertEqual(items[key+"0"]["role"],H["project_lead"])
            for suffix in ("0","1"):
                self.assertEqual(items[key+suffix]["project"],key)

    def test_project_scope(self):
        case=roles.example("P9")
        permit=case["permit"]
        self.assertEqual(roles.owner_scope(permit,case),"covered")
        self.assertEqual(roles.owner_scope(dict(permit,project="other"),case),"stop")
        self.assertEqual(roles.owner_scope(dict(permit,revoked=True),case),"stop")
        for source in (H["entry"],H["project_lead"],NAME):
            self.assertEqual(roles.owner_scope(dict(permit,source=source),case),"stop")
        self.assertTrue(roles.bound(case["review"],case))
        self.assertFalse(roles.bound(dict(case["review"],project="other"),case))

    def test_roles_steps_and_edges(self):
        nodes={n["id"]:n for n in T["nodes"]}
        self.assertEqual(len(nodes),len(T["nodes"]))
        self.assertEqual(len({x["id"] for x in T["edges"]}),len(T["edges"]))
        for item in nodes.values():
            self.assertTrue(set(item["posts"]) <= {r["id"] for r in W["roles"]})
            self.assertTrue(set(item["steps"]) <= {n["id"] for n in W["nodes"]})
        keys=set(nodes)|set(T["hubs"])
        for e in T["edges"]:
            self.assertIn(e["src"],keys)
            self.assertIn(e["dst"],keys)
        for way in ("in","out"):
            self.assertEqual(nodes["entry_"+way]["role"],H["entry"])
            self.assertEqual(nodes["lead_"+way]["conversation"],"C0")
        self.assertEqual(nodes["c2"]["posts"],["P2","P3"])
        self.assertEqual(nodes["audit"]["posts"],["P7"])
        self.assertNotIn(nodes["audit"]["conversation"],[n["conversation"] for k,n in nodes.items() if k!="audit"])

    def test_credit(self):
        self.assertEqual(read("credit.json")["scope"],"template_only")
        homepage=read("credit.json")["homepage"]
        self.assertEqual(homepage,"https://github.com/"+NAME)
        self.assertIn(f"[{NAME}]({homepage})",text("CREDITS.md"))
        for stem in VIEWS:
            svg=text(stem+".svg")
            self.assertEqual(svg.count(NAME),1)
            self.assertIn(svg,text(stem+".html"))
        for doc in (T,C,W,roles.load()):
            self.assertNotIn(NAME,json.dumps(doc,ensure_ascii=False))
        self.assertNotIn(NAME,text("../COMMON.md"))

    def test_drawn_topology(self):
        svg=ET.fromstring(text("03-conversation-topology.svg"))
        def elements(attr):
            return {g.get(attr):g for g in svg.iter() if g.get(attr)}
        nodes=elements("data-node")
        edges=elements("data-edge")
        self.assertEqual(set(nodes),{n["id"] for n in T["nodes"]})
        self.assertEqual(set(edges),{n["id"] for n in T["edges"]})
        self.assertEqual(set(elements("data-overview")),{n["id"] for n in T["overview"]["nodes"]})
        self.assertEqual(set(elements("data-overview-edge")),{e["id"] for e in T["overview"]["edges"]})
        for n in T["nodes"]:
            self.assertIn(n["title"],list(nodes[n["id"]].itertext()))
        for e in T["edges"]:
            g=edges[e["id"]]
            self.assertEqual((g.get("data-from"),g.get("data-to")),(e["src"],e["dst"]))

    def test_local_viewport_contract(self):
        # No stored screenshots are taken as evidence. Run topology.cjs for real rendering.
        page=text("03-conversation-topology.html")
        for mode in ["light","eng","study","audit","all"]:
            self.assertIn('id="'+mode+'"',page)
        self.assertIn('viewport',page)

if __name__=="__main__":
    unittest.main()
