"""图谱页（可选，给人看）：把知识条目和关系嵌进一个可离线双击打开的 HTML。需要可视化分析时手动运行 kb.py render。

只画知识条目之间的关系。代码和空间占用不在这里看：用 code_scan.py --map、storage_scan.py --summary。
"""
import hashlib
from html import escape
import json
from pathlib import Path


def render(root, knowledge):
    root = Path(root)
    vendor = root / 'tools' / 'vendor'
    manifest = json.loads((vendor / 'manifest.json').read_text(encoding='utf-8'))
    script = (vendor / 'cytoscape.min.js').read_bytes()
    if hashlib.sha256(script).hexdigest() != manifest['files']['cytoscape.min.js']['sha256']:
        raise ValueError('CYTOSCAPE_HASH_MISMATCH: vendor/cytoscape.min.js 和 manifest.json 记的哈希不一致')
    payload = {'knowledge': knowledge, 'code': None, 'storage': None}
    data = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    template = (root / 'tools' / 'viewer.html').read_text(encoding='utf-8')
    title = str(knowledge.get('project') or '项目') + ' 知识网络'
    html = (template.replace('项目知识网络', title.replace('<', ''))
            .replace('/*__CYTOSCAPE__*/', script.decode('utf-8').replace('</script', '<\\/script')).replace('/*__PAYLOAD__*/', data))
    attribution = (vendor / 'BUNDLE-NOTICES.txt').read_text(encoding='utf-8')
    footer = '<details style="position:fixed;right:1rem;bottom:1rem;max-width:85vw;max-height:60vh;overflow:auto;background:white;color:black;z-index:20"><summary>第三方许可</summary><pre style="white-space:pre-wrap">' + escape(attribution) + '</pre></details>'
    html = html.rsplit('</body>', 1)[0] + footer + '</body></html>'
    output = root / 'generated' / 'index.html'
    output.parent.mkdir(exist_ok=True)
    temp = output.with_suffix('.html.tmp')
    temp.write_text(html, encoding='utf-8')
    temp.replace(output)
    return output
