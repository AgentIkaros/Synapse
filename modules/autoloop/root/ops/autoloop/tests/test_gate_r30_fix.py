"""R30 门禁修复回归：G-NUM 依据行不产生判据 ID；G-TIME 按 HEAD 祖先链提交时间判先后。"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.dont_write_bytecode = True

import gate  # noqa: E402

REG = '判定标准_事先登记.md'
REG_TEXT = (
    '# H-X 判定标准（事先登记，第 30 轮）\n\n'
    '依据：项目决定 d-1（C9 准入）、d-2；设计 §2.1。\n\n'
    '依据：\n'
    '- 项目决定 d-1（C9 准入）；\n'
    '- d-2（D20 pivot）。\n\n'
    '- H50.1 附加质量：x ≥ 1\n'
    '- H51.2 扫速与长度：y < 2\n'
)


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestGNumBasisLine(Tmp):
    def _mk(self, verdict_ids):
        d = self.tmp / 'it'
        d.mkdir()
        (d / REG).write_text(REG_TEXT, encoding='utf-8')
        verdicts = [{'criterion_id': c, 'observed_value': 1.0, 'threshold_expr': '>= 0', 'passed': True} for c in verdict_ids]
        (d / 'iter_metrics.json').write_text(json.dumps({'metrics': [], 'verdicts': verdicts}), encoding='utf-8')
        return d

    def test_basis_line_not_criterion(self):
        ids = gate._extract_prereg_criteria(self._mk([]) / REG)
        self.assertNotIn('C9', ids)
        self.assertEqual(ids, ['H50.1', 'H51.2'])

    def test_normal_ids_pass_and_missing_blocks(self):
        d = self._mk(['H50.1', 'H51.2'])
        self.assertFalse(gate.check_g_num(d)['hard'])
        shutil.rmtree(d)
        r = gate.check_g_num(self._mk(['H50.1']))
        self.assertTrue(r['hard'])
        self.assertTrue(any('H51.2' in e for e in r['errors']))
        self.assertFalse(any('C9' in e for e in r['errors']))

    def test_gtime_mtime_anticheat_outside_git(self):
        d = self.tmp / 'it'
        d.mkdir()
        (d / 'results.json').write_text('{}', encoding='utf-8')
        (d / REG).write_text(REG_TEXT, encoding='utf-8')
        now = time.time()
        os.utime(d / 'results.json', (now - 100, now - 100))
        os.utime(d / REG, (now, now))
        orig = gate._git_root_for
        gate._git_root_for = lambda p: None  # 确保走 mtime 分支
        try:
            r = gate.check_g_time(d)
        finally:
            gate._git_root_for = orig
        self.assertTrue(r['hard'])
        self.assertEqual(r['time_sources'][REG]['source'], 'mtime')

    def test_bold_criteria_recognized(self):
        d = self.tmp / 'it'
        d.mkdir()
        (d / REG).write_text('依据：d-1（C9 准入）\n\n- **H51.0 数值**：x\n**H51.3** 幅值：y\n- **H51.4 复现**（r4a）：z\n',
                             encoding='utf-8')
        self.assertEqual(gate._extract_prereg_criteria(d / REG), ['H51.0', 'H51.3', 'H51.4'])


class TestCritIdFormats(Tmp):
    TEXT = (
        '# H-D12-01 判定标准（方向 D12，C5）\n\n'
        '依据：项目决定 d-1（D16 止损；D2 parked；C5 准入）。\n\n'
        '背景：D16 止损后改做 D12；D2 parked，D2.15 仍待定。\n'
        '- D16 止损：不再分配槽位。\n'
        '- D2 parked\n'
        '| D12 | 方向说明 |\n'
        '3. **D12.0 稳态门禁**：漂移 < 2 cm\n'
        '- **D2.15a 成立**：gap ≤ 5°\n'
        '| H23.1a | 占比 | ≥ 75% |\n'
        '| H33.R | 复现 | ≤ 5 |\n'
        '| H19.A1 | 合成偏差 | > 3° |\n'
        '- **D17.R**：复现\n'
        '- 复现容差依据：设计 §2.1 第 7 条 D18.R（|ΔV| ≤ 0.05）。\n'
    )
    IDS = ['D12.0', 'D2.15a', 'H23.1a', 'H33.R', 'H19.A1', 'D17.R']

    def _mk(self, verdict_ids):
        d = self.tmp / 'it'
        d.mkdir()
        (d / REG).write_text(self.TEXT, encoding='utf-8')
        verdicts = [{'criterion_id': c, 'observed_value': 1.0, 'threshold_expr': '>= 0', 'passed': True} for c in verdict_ids]
        (d / 'iter_metrics.json').write_text(json.dumps({'metrics': [], 'verdicts': verdicts}), encoding='utf-8')
        return d

    def test_new_formats_recognized_direction_names_not(self):
        ids = gate._extract_prereg_criteria(self._mk([]) / REG)
        self.assertEqual(ids, self.IDS)
        for bad in ('D16', 'D2', 'D12', 'D2.15', 'C5', 'D18.R'):
            self.assertNotIn(bad, ids)

    def test_missing_new_format_blocks(self):
        self.assertFalse(gate.check_g_num(self._mk(self.IDS))['hard'])
        shutil.rmtree(self.tmp / 'it')
        r = gate.check_g_num(self._mk([x for x in self.IDS if x != 'D2.15a']))
        self.assertTrue(r['hard'])
        self.assertEqual(len(r['errors']), 1)
        self.assertIn('D2.15a', r['errors'][0])


class TestGNumBodyNumbers(Tmp):
    def _run(self, text):
        d = self.tmp / 'it'
        d.mkdir()
        (d / 'iter_metrics.json').write_text(json.dumps({'metrics': [
            {'metric_name': 'f_jump', 'value': 0.921}, {'metric_name': 'f_jump', 'value': 0.976}]}), encoding='utf-8')
        (d / '结论.md').write_text(text, encoding='utf-8')
        return gate.check_g_num(d)

    def test_length_unit_not_value(self):
        r = self._run('- 降扫跳变频率 f_jump：8 m 在扫速 0.08 Hz/s 下为 0.921 Hz。\n')
        self.assertFalse(r['hard'], r['errors'])

    def test_heading_and_filename_not_value(self):
        r = self._run('## f_jump：8 组扫频\n见 f_jump：8.json 与 f_jump: 0.5 m 绳长。\n')
        self.assertFalse(r['hard'], r['errors'])

    def test_real_mismatch_still_blocks(self):
        for bad in ('f_jump：0.95 Hz\n', 'f_jump=8\n', 'f_jump 为 0.95。\n', 'f_jump：8 ms\n'):
            with self.subTest(bad=bad):
                shutil.rmtree(self.tmp / 'it', ignore_errors=True)
                r = self._run(bad)
                self.assertTrue(r['hard'], bad)
        shutil.rmtree(self.tmp / 'it', ignore_errors=True)
        self.assertFalse(self._run('f_jump：0.921 Hz；f_jump=0.976。\n')['hard'])


def _git(repo, *args, t=None):
    env = dict(os.environ)
    if t is not None:
        env['GIT_AUTHOR_DATE'] = env['GIT_COMMITTER_DATE'] = f'{int(t)} +0000'
    subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True, env=env)


class TestGTimeCommit(Tmp):
    T_REG, T_RES = int(time.time()) - 7200, int(time.time()) - 3600

    def setUp(self):
        super().setUp()
        self.repo = self.tmp / 'repo'
        self.it = self.repo / 'auto' / 'it'
        self.it.mkdir(parents=True)
        _git(self.repo, 'init', '-q', '-b', 'main')
        _git(self.repo, 'config', 'user.name', 't')
        _git(self.repo, 'config', 'user.email', 't@t')
        _git(self.repo, 'config', 'core.autocrlf', 'false')

    def _commit(self, rel, t, msg):
        _git(self.repo, 'add', '--', rel)
        _git(self.repo, 'commit', '-q', '-m', msg, t=t)

    def _bump_mtime(self, p):
        now = time.time()
        os.utime(p, (now, now))

    def test_a_same_content_newer_mtime_passes(self):
        (self.it / REG).write_text(REG_TEXT, encoding='utf-8')
        self._commit(f'auto/it/{REG}', self.T_REG, 'reg')
        (self.it / 'results.json').write_text('{}', encoding='utf-8')
        self._commit('auto/it/results.json', self.T_RES, 'res')
        self._bump_mtime(self.it / REG)
        r = gate.check_g_time(self.it)
        self.assertFalse(r['hard'], r)
        self.assertEqual(r['time_sources'][REG]['source'], 'commit')
        self.assertEqual(r['time_sources']['results.json']['source'], 'commit')

    def test_b_modified_reg_newer_mtime_blocks(self):
        (self.it / REG).write_text(REG_TEXT, encoding='utf-8')
        self._commit(f'auto/it/{REG}', self.T_REG, 'reg')
        (self.it / 'results.json').write_text('{}', encoding='utf-8')
        self._commit('auto/it/results.json', self.T_RES, 'res')
        (self.it / REG).write_text(REG_TEXT + '- H50.9 事后补的：z > 0\n', encoding='utf-8')
        self._bump_mtime(self.it / REG)
        r = gate.check_g_time(self.it)
        self.assertTrue(r['hard'], r)
        self.assertEqual(r['time_sources'][REG]['source'], 'mtime')

    def test_c_commit_not_on_head_ancestry_blocks(self):
        (self.it / 'results.json').write_text('{}', encoding='utf-8')
        self._commit('auto/it/results.json', self.T_RES, 'res')
        _git(self.repo, 'checkout', '-q', '-b', 'side')
        (self.it / REG).write_text(REG_TEXT, encoding='utf-8')
        self._commit(f'auto/it/{REG}', self.T_REG, 'reg on side')
        _git(self.repo, 'checkout', '-q', 'main')
        (self.it / REG).write_text(REG_TEXT, encoding='utf-8')  # 内容与 side 上一致，但 side 不在 HEAD 祖先链
        self._bump_mtime(self.it / REG)
        r = gate.check_g_time(self.it)
        self.assertTrue(r['hard'], r)
        self.assertEqual(r['time_sources'][REG]['source'], 'mtime')


class TestUncheckableThreshold(Tmp):
    def _run(self, verdict):
        d = self.tmp / 'it'
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        (d / 'iter_metrics.json').write_text(json.dumps({'metrics': [], 'verdicts': [{'criterion_id': 'H60.1', **verdict}]}),
                                             encoding='utf-8')
        return gate.check_g_num(d)

    def test_fallback_wording_blocked(self):
        for expr in ('都满足', '见正文', '', None, '非判据', '>= 0.75 且二项 p < 0.01', 'abc'):
            with self.subTest(expr=expr):
                r = self._run({'observed_value': 1.0, 'threshold_expr': expr, 'passed': True})
                self.assertTrue(r['hard'])
                self.assertTrue(any('H60.1' in e and '不可机器核对' in e for e in r['errors']), r['errors'])

    def test_numeric_threshold_passes(self):
        for obs, expr, passed in ((8, '>= 8', True), (0.3, '<= 0.35', True), (2.0, '<= 3°', True),
                                  (0.01, '< 0.02 m', True), (-8.0, '< −7.7°', True), (0.5, '[0.4, 0.6]', True),
                                  (0.5, '> 0.9', False)):
            with self.subTest(expr=expr):
                r = self._run({'observed_value': obs, 'threshold_expr': expr, 'passed': passed})
                self.assertFalse(r['hard'], r['errors'])

    def test_wrong_machine_verdict_still_blocked(self):
        self.assertTrue(self._run({'observed_value': 0.5, 'threshold_expr': '<= 3°', 'passed': False})['hard'])

    def test_none_observed_passed_blocked(self):
        r = self._run({'observed_value': None, 'threshold_expr': '>= 8', 'passed': True})
        self.assertTrue(r['hard'])
        self.assertTrue(any('observed_value 为空' in e for e in r['errors']), r['errors'])
        self.assertFalse(self._run({'observed_value': None, 'threshold_expr': '>= 8', 'passed': False})['hard'])
        self.assertTrue(self._run({'observed_value': '1.0', 'threshold_expr': '>= 0', 'passed': True})['hard'])


class TestReportOnly(Tmp):
    def _mk(self, reg, verdicts, report_only, conclusion=None):
        d = self.tmp / 'it'
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        (d / REG).write_text(reg, encoding='utf-8')
        (d / 'iter_metrics.json').write_text(json.dumps({'metrics': [], 'verdicts': verdicts, 'report_only': report_only}),
                                             encoding='utf-8')
        if conclusion:
            (d / '结论.md').write_text(conclusion, encoding='utf-8')
        return gate.check_g_num(d)

    V = {'criterion_id': 'H60.1', 'metric_name': 'x', 'observed_value': 1.0, 'threshold_expr': '>= 0', 'passed': True}

    def test_report_only_not_criteria(self):
        reg = '- H60.1 主判据：x ≥ 0\n- H60.2 只报告：n_gate\n'
        ro = [{'criterion_id': 'H60.2', 'metric_name': 'n_gate', 'observed_value': 12, 'threshold_expr': '只报告'},
              {'criterion_id': 'C5', 'metric_name': 'n', 'observed_value': 3, 'threshold_expr': '非判据', 'passed': True}]
        r = self._mk(reg, [self.V], ro, conclusion='n_gate：12 段过门禁。\n')
        self.assertFalse(r['hard'], r['errors'])

    def test_report_only_wording_in_verdicts_still_blocked(self):
        for expr in ('只报告', '非判据'):
            with self.subTest(expr=expr):
                bad = {'criterion_id': 'C5', 'observed_value': 3, 'threshold_expr': expr, 'passed': True}
                r = self._mk('- H60.1 主判据：x ≥ 0\n', [self.V, bad], [])
                self.assertTrue(any('C5' in e and '不可机器核对' in e for e in r['errors']), r['errors'])

    def test_registered_criterion_missing_everywhere_blocks(self):
        r = self._mk('- H60.1 主判据：x ≥ 0\n- H60.2 只报告：n\n', [self.V], [])
        self.assertTrue(any('H60.2' in e for e in r['errors']), r['errors'])

    def test_marked_report_only_in_table_passes(self):
        reg = '| H60.1 | 主判据 | ≥ 0 |\n| H60.3 | 各类比例 | 只报告 |\n'
        ro = [{'criterion_id': 'H60.3', 'metric_name': 'frac', 'observed_value': 0.4, 'threshold_expr': '只报告'}]
        self.assertFalse(self._mk(reg, [self.V], ro)['hard'])

    def test_normal_criterion_hidden_in_report_only_blocked(self):
        reg = '| H60.1 | 主判据 | ≥ 0 |\n| H60.2 | 复现 | ≤ 0.05 |\n'
        ro = [{'criterion_id': 'H60.2', 'metric_name': 'rep', 'observed_value': 0.2, 'threshold_expr': '只报告', 'passed': False}]
        r = self._mk(reg, [self.V], ro)
        self.assertTrue(r['hard'])
        self.assertTrue(any('H60.2' in e and 'report_only' in e for e in r['errors']), r['errors'])

    def test_report_only_must_be_list(self):
        r = self._mk('- H60.1 主判据：x ≥ 0\n', [self.V], {'criterion_id': 'C5'})
        self.assertTrue(r['hard'])


if __name__ == '__main__':
    unittest.main()
