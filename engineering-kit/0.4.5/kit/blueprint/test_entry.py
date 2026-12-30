"""End-to-end synthetic task event checks. Deliberately no live approvals."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json,sys,shutil,unittest,subprocess
from unittest.mock import patch
KIT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(KIT))
from blueprint import entry,policy,render
class TestEntry(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp=Path(tmp.name).resolve()
        self.job=self.temp/"input"
        self.dest=self.temp/"output"
        shutil.copytree(KIT/"examples"/"refactor",self.job)
    def get(self,k):
        return policy.read(self.job,k)
    def put(self,k,v):
        (self.job/(k+".json")).write_text(entry.pretty(v),encoding="utf8")
    def change(self,k,**edit):
        obj=self.get(k);obj.update(edit);self.put(k,obj)
    def fail_closed(self):
        with self.assertRaises((ValueError,OSError)):entry.design(self.job,self.dest)
        self.assertFalse(self.dest.exists())
    def cli(self,*args,expected=0):
        p=subprocess.run([sys.executable,"-I","-B","-X","utf8",str(KIT/"kit.py"),*map(str,args)],
                         timeout=15,capture_output=True,encoding="utf8",cwd=self.temp)
        self.assertEqual(p.returncode,expected,p.stderr)
        if not expected:return json.loads(p.stdout)
    def test_task_entry_and_user_summary(self):
        r=self.cli("work","input","output")
        self.assertEqual(r,json.loads((self.dest/"receipt.json").read_text("utf8")))
        self.assertEqual((r["verified"],r["total"]),(2,6))
        self.assertTrue(r["reference_match"])
        self.assertFalse(any(r[k] for k in ("approved","sent","dispatch","published","executed")))
        self.assertEqual(r["attention"],dict(groups=1,items=2,covered=1,blocked=2,duplicates=1,internal_groups=1))
        table=(self.dest/"decisions.md").read_text("utf8")
        for item in ("ref-one","ref-two"):self.assertEqual(table.count(item),1)
        for hidden in ("ref-three","ref-four","ref-five","ref-six"):self.assertNotIn(hidden,table)
        view=policy.read(self.dest,"projection")
        self.assertEqual(view["rounds"][0],dict(round=1,verified=2,total=3))
        self.assertEqual(view["focus"]["merge"]["waiting"],["sample"])
        self.assertEqual(view["focus"]["merge"]["gates"],["adapter","sample"])
        self.assertEqual(len(list(self.dest.glob("*.svg"))),4)
        self.assertNotIn("<script",(self.dest/"index.html").read_text("utf8"))
    def test_same_data_same_result(self):
        entry.design(self.job,self.dest)
        obj=self.temp/"again";entry.design(self.job,obj)
        self.assertEqual({p.name:p.read_bytes() for p in self.dest.iterdir()},
                         {p.name:p.read_bytes() for p in obj.iterdir()})
    def test_second_example(self):
        r=entry.design(KIT/"examples"/"catalog",self.dest)
        self.assertEqual((r["verified"],r["total"],r["reference_match"]),(4,6,True))
        self.assertEqual(r["attention"]["groups"],0)
    def test_generated_planner(self):
        self.cli("init","astra","new","--role","planner")
        instructions=(self.temp/"new"/"AGENTS.md").read_text("utf8")
        self.assertEqual(instructions.count("kit.py work JOB DEST"),1)
        self.assertIn("子线只回直属上级",instructions)
    def test_no_host(self):
        (self.job/"host.json").rename(self.job/"not-host.json")
        self.cli("work","input","output",expected=2)
        self.assertFalse(self.dest.exists())
    def test_read_only(self):
        self.change("brief",kind="read-only")
        (self.job/"host.json").rename(self.job/"not-host.json")
        self.assertFalse(self.cli("work","input","output")["rendered"])
        self.assertFalse(self.dest.exists())
    def test_scholar(self):
        self.change("brief",kind="scholar")
        with self.assertRaisesRegex(ValueError,"selection"):entry.design(self.job,self.dest)
        self.assertFalse(self.dest.exists())
    def test_unapproved_tool(self):
        self.change("host",tool="unknown");self.fail_closed()
    def test_wrong_lead(self):
        self.change("host",lead="verify");self.fail_closed()
    def test_delegation_bypass(self):
        host=self.get("host");host["requests"][2]["to"]="owner"
        self.put("host",host);self.fail_closed()
    def test_auth_expired(self):
        self.change("host",expires_at=self.get("host")["clock"]);self.fail_closed()
    def test_no_local_grant(self):
        self.change("host",allow_local_render=False);self.fail_closed()
    def test_not_simulation(self):
        self.change("host",example=False);self.fail_closed()
    def test_version(self):
        self.change("brief",version="stale");self.fail_closed()
    def test_plan_shape(self):
        self.change("plan",theme="night");self.fail_closed()
    def test_no_custom_style(self):
        self.change("brief",palette="black");self.fail_closed()
    def test_malformed_json(self):
        for raw in ['{"version":1,"version":2}','{"version":NaN}']:
            (self.job/"brief.json").write_text(raw,encoding="utf8");self.fail_closed()
    def test_no_overwrite(self):
        self.dest.mkdir();marker=self.dest/"marker";marker.write_bytes(b"keep")
        with self.assertRaises(ValueError):entry.design(self.job,self.dest)
        self.assertEqual([marker],list(self.dest.iterdir()))
    def test_reference_drift(self):
        with patch.object(render,"sheet",lambda *args:"<svg/>"):self.fail_closed()
    def test_style_changes(self):
        test=self.temp/"copy";test.mkdir()
        for name in (*policy.FILES,"baseline.json"):
            shutil.copyfile(policy.BASE/name,test/name)
        policy.edition(test)
        for name,src,dst in [("layout.json","#145D4D","#148D4D"),("layout.json","Noto Sans SC","Other"),
                             ("layout.json",'"gap": 24','"gap": 25'),("render.py","cols=1","cols=2"),
                             ("profiles.json","experiment","approved"),("baseline.json","false","true")]:
            with self.subTest(name=name,old=src):
                file=test/name;raw=file.read_bytes();self.assertIn(src.encode(),raw)
                file.write_bytes(raw.replace(src.encode(),dst.encode(),1))
                with self.assertRaises(ValueError):policy.edition(test)
                file.write_bytes(raw)
if __name__=="__main__":
    unittest.main(verbosity=2)
