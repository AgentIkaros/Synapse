#!/usr/bin/env python3
"""按派活的计数口径数文本：词数（W1）、句数、汉字数。删减前后各数一次，差就是删减量。只读，只用标准库。

  python -I ops/count.py <文件> [...] [--json]
  python -I ops/count.py --repo <仓库> --rev <提交> <文件> [...]    用 git show 读那个提交里的文件，不碰工作区

口径（任务书和回报照这个写）：
  词数 W1  去掉注释、LaTeX 命令名、行内和行间公式（行内公式算 1 个词）、引用和标签后，按空白分词；连字符词算 1 个；数字算 1 个
  句数     以 . ? ! 。？！ 后接空白或行尾为一句；e.g.、i.e.、Fig.、Eq.、Ref.、p.、pp.、et al.、vs.、No.、cf. 不算句末；小数点不算
  汉字数   中日韩文字的个数（中文稿的“字数”用它，不用 W1）
.md 和 .txt 不做 LaTeX 处理，只去掉 Markdown 的代码块。
"""
import argparse
import json
import re
import subprocess
import sys

ABBR = ['e.g.', 'i.e.', 'Fig.', 'Figs.', 'Eq.', 'Eqs.', 'Ref.', 'Refs.', 'p.', 'pp.', 'et al.', 'vs.', 'No.', 'cf.', 'approx.']
CJK = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')


def strip_tex(s):
    s = re.sub(r'(?<!\\)%.*', '', s)
    s = re.sub(r'\\begin\{(equation|align|gather|multline|displaymath)\*?\}.*?\\end\{\1\*?\}', ' ', s, flags=re.S)
    s = re.sub(r'\$\$.*?\$\$|\\\[.*?\\\]', ' ', s, flags=re.S)
    s = re.sub(r'\$[^$]*\$|\\\(.*?\\\)', ' X ', s, flags=re.S)
    s = re.sub(r'\\(?:label|ref|eqref|cref|cite[a-z]*|includegraphics|input|include|url|href)\*?(?:\[[^\]]*\])*\{[^{}]*\}', ' ', s)
    s = re.sub(r'\\(?:begin|end)\{[^{}]*\}(?:\[[^\]]*\])?', ' ', s)
    s = re.sub(r'\\[A-Za-z@]+\*?', ' ', s)
    return re.sub(r'[{}~&\\]', ' ', s)


def strip_md(s):
    return re.sub(r'```.*?```', ' ', s, flags=re.S)


def count(text, kind='tex'):
    s = strip_tex(text) if kind == 'tex' else strip_md(text)
    words = [w for w in s.split() if re.search(r'[A-Za-z0-9]', w)]
    t = s
    for a in ABBR:
        t = t.replace(a, a.replace('.', ''))
    t = re.sub(r'(\d)\.(\d)', r'\1\2', t)
    sents = [x for x in re.split(r'[.?!](?=\s|$)|[。？！]', t) if re.search(r'[A-Za-z]|' + CJK.pattern, x)]
    return {'words_W1': len(words), 'sentences': len(sents), 'cjk_chars': len(CJK.findall(s))}


def main(argv=None):
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description='按计数口径数词数、句数、汉字数')
    ap.add_argument('files', nargs='+')
    ap.add_argument('--repo')
    ap.add_argument('--rev')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args(argv)
    res = {}
    for f in a.files:
        if a.repo:
            p = subprocess.run(['git', '-C', a.repo, 'show', f'{a.rev or "HEAD"}:{f}'], capture_output=True)
            if p.returncode:
                sys.stderr.write(p.stderr.decode('utf-8', 'replace'))
                return 1
            text = p.stdout.decode('utf-8', 'replace')
        else:
            with open(f, encoding='utf-8', errors='replace') as fh:
                text = fh.read()
        res[f] = count(text, 'md' if f.lower().endswith(('.md', '.txt')) else 'tex')
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for f, r in res.items():
            print(f'{f}：词数（W1）{r["words_W1"]}，句数 {r["sentences"]}，汉字数 {r["cjk_chars"]}')
        if len(res) > 1:
            print(f'合计：词数（W1）{sum(r["words_W1"] for r in res.values())}，句数 {sum(r["sentences"] for r in res.values())}，'
                  f'汉字数 {sum(r["cjk_chars"] for r in res.values())}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
