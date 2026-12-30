"""count.py 的测试：口径里的几条规则。"""
from pathlib import Path
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import count  # noqa: E402


class CountTest(unittest.TestCase):
    def test_tex_rules(self):
        tex = ('% 注释不算\n\\section{Intro}\nThe wing span is 31.5 m, see Fig. 3 and Eq. \\ref{eq:a}. '
               'Lift-to-drag ratio $L/D$ is high! Is it?\n\\begin{equation}a=b+c\\end{equation}\n')
        r = count.count(tex)
        self.assertEqual(r['sentences'], 3)
        # Intro The wing span is 31.5 m, see Fig 3 and Eq Lift-to-drag ratio X is high Is it
        self.assertEqual(r['words_W1'], 19)

    def test_cjk_and_md(self):
        r = count.count('第一句话。第二句话！\n```\n代码不算\n```\n', 'md')
        self.assertEqual((r['sentences'], r['cjk_chars']), (2, 8))


if __name__ == '__main__':
    unittest.main()
