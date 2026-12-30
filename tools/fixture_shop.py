"""虚构的“示例网店”知识库：给 test_kb.py 和检索评测用。内容全是编的，不对应任何真实项目。

make(project_root) 在给定目录里建出：docs/SPEC.md（条目摘录的出处）、knowledge/entries、knowledge/decisions、
knowledge/plans、knowledge/eval/queries.json。返回 knowledge 目录。
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decisions as dec  # noqa: E402

SPEC = '''# 示例网店 · 规格摘录（虚构）

## 结算
用户下单后进入支付，支付成功生成出库单。
订单超过 15 分钟未支付自动关闭。
价格一律按含税价展示。

## 库存
库存按仓扣减，下单时预占 15 分钟。
第一期只开华东一个仓，跑顺了再加仓。
6 月 1 日盘点在架商品 1204 个。

## 优惠
同一订单只能使用一张优惠券。
满 99 元包邮，偏远地区除外。
满 59 元包邮。
春季活动期间首页横幅使用活动图。

## 售后
签收后 7 天内可无理由退款。
电子发票格式待财务确认。

## 通知
通知服务负责发短信和邮件。
短信服务商合同约定日限额 5000 条。

## 运维
发版先灰度 5% 观察 30 分钟，无异常再全量。
回滚用上一个发布包重新部署，并核对数据库版本。
告警 10 分钟内必须有人响应。
数据库每日 02:00 备份，保留 14 天。
配置文件位于 config/app.yaml。
商品搜索默认按销量排序。

## 事故记录
3 月 12 日促销，同一商品卖出数量超过实物：占位超时后没有释放，重复占用。
4 月 20 日出现金额为负的订单：两张券叠加抵扣超过商品价格。
'''


def E(i, kind, title, quote, body, *, heading='规格', aliases=(), scope=('示例网店',), status='confirmed', relations=(), evidence='specification',
      updated='2025-05-01', **extra):
    meta = {'id': i, 'title': title, 'kind': kind, 'status': status, 'scope': list(scope), 'aliases': list(aliases), 'tags': ['虚构示例'],
            'updated': updated, 'sources': [{'path': 'docs/SPEC.md', 'heading': heading, 'quote': quote, 'evidence': evidence}],
            'relations': [{'type': t, 'target': tg, 'reason': r} for t, tg, r in relations]}
    meta.update(extra)
    return i, '---\n' + json.dumps(meta, ensure_ascii=False, indent=2) + '\n---\n' + body.strip() + '\n'


ENTRIES = [
    E('module-checkout', 'module', '结算流程：下单、支付、生成出库单', '用户下单后进入支付，支付成功生成出库单。',
      '# 结论\n结算分三步：下单、支付、生成出库单。\n\n# 适用与例外\n只覆盖普通商品。', heading='结算', aliases=['结算', '下单流程', 'checkout'],
      scope=['示例网店', '结算'], code_refs=[{'path': 'src/checkout.py', 'symbol': 'place_order', 'reason': '下单入口'}]),
    E('module-inventory', 'module', '库存服务：按仓扣减，下单时预占 15 分钟', '库存按仓扣减，下单时预占 15 分钟。',
      '# 结论\n库存按仓扣减；下单时先预占，15 分钟内没支付就释放。', heading='库存', aliases=['库存', '预占', 'inventory'], scope=['示例网店', '库存'],
      relations=[('diagnosed_by', 'incident-oversell-20250312', '预占超时没释放的根因是在这次事故里查明的')]),
    E('module-coupon', 'module', '优惠券引擎：按规则计算抵扣金额', '同一订单只能使用一张优惠券。',
      '# 结论\n优惠券引擎按规则算出这一单能抵多少钱。', heading='优惠', aliases=['优惠券引擎', 'coupon'], scope=['示例网店', '优惠']),
    E('module-notify', 'module', '通知服务：发短信和邮件', '通知服务负责发短信和邮件。',
      '# 结论\n通知服务统一负责对外发短信和邮件，业务模块不直接调服务商。', heading='通知', aliases=['通知服务', '邮件模板'], scope=['示例网店', '通知']),
    E('module-search', 'module', '商品搜索：默认按销量排序', '商品搜索默认按销量排序。',
      '# 结论\n商品搜索不带排序参数时按销量从高到低。', heading='运维', aliases=['商品搜索', '商品检索'], scope=['示例网店', '搜索']),
    E('fact-refund-window', 'fact', '签收后 7 天内可无理由退款', '签收后 7 天内可无理由退款。',
      '# 结论\n从签收那天起 7 天内，买家可以不说明理由申请退款。', heading='售后', aliases=['退款期限', '七天无理由'], scope=['示例网店', '售后'],
      evidence='user_decision'),
    E('fact-free-shipping', 'fact', '满 99 元包邮，偏远地区除外', '满 99 元包邮，偏远地区除外。',
      '# 结论\n订单满 99 元包邮；偏远地区照收运费。\n\n# 历史变更\n原来是满 59 元，后来改成 99 元。', heading='优惠', aliases=['包邮门槛', '运费'],
      scope=['示例网店', '优惠'], relations=[('supersedes', 'fact-old-shipping', '门槛从 59 元改成 99 元')], evidence='user_decision'),
    E('fact-old-shipping', 'fact', '满 59 元包邮', '满 59 元包邮。', '# 结论\n订单满 59 元包邮。', heading='优惠', aliases=['旧包邮门槛'],
      scope=['示例网店', '优惠'], status='superseded'),
    E('fact-config-location', 'fact', '配置文件位于 config/app.yaml', '配置文件位于 config/app.yaml。',
      '# 结论\n所有运行配置都在 config/app.yaml，一个文件。', heading='运维', aliases=['配置位置', '配置文件'], evidence='documentation'),
    E('fact-coupon-no-stack', 'fact', '同一订单只能使用一张优惠券', '同一订单只能使用一张优惠券。',
      '# 结论\n一张订单最多抵扣一张券，不能叠加。\n\n# 为什么\n叠加出过负价订单。', heading='优惠', aliases=['不可叠加', '一单一券'], scope=['示例网店', '优惠'],
      relations=[('constrains', 'module-checkout', '算应付金额时只接受一张券'),
                 ('explains', 'incident-coupon-stack-20250420', '这条规则就是那次负价订单之后定的')], evidence='user_decision'),
    E('fact-payment-timeout', 'fact', '支付超时 15 分钟自动关单', '订单超过 15 分钟未支付自动关闭。',
      '# 结论\n下单后 15 分钟内没有支付，订单自动关闭，预占的货放回去。', heading='结算', aliases=['关单', '支付超时'], scope=['示例网店', '结算']),
    E('fact-sms-quota', 'fact', '短信日限额 5000 条', '短信服务商合同约定日限额 5000 条。',
      '# 结论\n每天最多发 5000 条短信，超过的排到第二天。', heading='通知', aliases=['短信限额'], scope=['示例网店', '通知'],
      relations=[('constrains', 'module-notify', '发送前要先查当天已发数量')]),
    E('fact-backup', 'fact', '数据库每日 02:00 备份，保留 14 天', '数据库每日 02:00 备份，保留 14 天。',
      '# 结论\n每天凌晨 2 点做一次全量备份，留最近 14 份。', heading='运维', aliases=['备份', '备份保留'], scope=['示例网店', '运维']),
    E('fact-price-display', 'fact', '价格按含税价展示', '价格一律按含税价展示。', '# 结论\n页面上的价格都是含税价。', heading='结算', aliases=['含税价'],
      scope=['示例网店', '结算'], durability='stable'),
    E('fact-spring-banner', 'fact', '春季活动期间首页横幅用活动图', '春季活动期间首页横幅使用活动图。',
      '# 结论\n活动期间首页横幅换成活动图，活动结束换回。', heading='优惠', aliases=['首页横幅'], scope=['示例网店', '首页'],
      durability='temporary', expires_at='2099-01-01T00:00:00Z'),
    E('procedure-release', 'procedure', '发版步骤：先灰度 5% 观察 30 分钟，再全量', '发版先灰度 5% 观察 30 分钟，无异常再全量。',
      '# 结论\n1. 先放 5% 流量。\n2. 看 30 分钟。\n3. 没有异常再全量。', heading='运维', aliases=['发版', '上线步骤', '灰度'], scope=['示例网店', '运维'],
      evidence='user_decision'),
    E('procedure-rollback', 'procedure', '回滚步骤：用上一个发布包重新部署并核对数据库版本', '回滚用上一个发布包重新部署，并核对数据库版本。',
      '# 结论\n拿上一个发布包重新部署，然后核对数据库版本是否匹配。', heading='运维', aliases=['回滚'], scope=['示例网店', '运维'],
      relations=[('related_to', 'procedure-release', '发版出问题时用')]),
    E('procedure-oncall', 'procedure', '值班：告警 10 分钟内响应', '告警 10 分钟内必须有人响应。',
      '# 结论\n值班的人收到告警后 10 分钟内要回应。', heading='运维', aliases=['值班', '告警响应'], scope=['示例网店', '运维']),
    E('rationale-single-warehouse', 'rationale', '第一期只开一个仓，跑顺了再加', '第一期只开华东一个仓，跑顺了再加仓。',
      '# 结论\n先只开华东仓。\n\n# 为什么\n多仓调拨复杂，先把单仓流程跑顺。', heading='库存', aliases=['单仓', '只开一个仓'], scope=['示例网店', '库存'],
      relations=[('explains', 'module-inventory', '所以库存服务暂时不做跨仓调拨')]),
    E('gap-invoice', 'gap', '电子发票格式还没定', '电子发票格式待财务确认。', '# 结论\n电子发票用哪种格式还没定，等财务。', heading='售后',
      aliases=['发票'], scope=['示例网店', '售后'], status='unresolved', review_by='2099-01-01'),
    E('snapshot-stock-20250601', 'snapshot', '6 月 1 日盘点：在架商品 1204 个', '6 月 1 日盘点在架商品 1204 个。',
      '# 结论\n2025-06-01 盘点时在架商品 1204 个。这是那天的数。', heading='库存', aliases=['盘点', '在架数量'], scope=['示例网店', '库存'],
      status='snapshot', observed_at='2025-06-01T08:00:00Z', expires_at='2025-06-08T00:00:00Z', evidence='observation'),
    E('incident-oversell-20250312', 'incident', '促销日同一商品卖出数量超过实物', '3 月 12 日促销，同一商品卖出数量超过实物：占位超时后没有释放，重复占用。',
      '# 现象\n促销当天有商品卖出的数量比实物多。\n\n# 根因\n占位超时后没有释放，被重复占用。\n\n# 修法\n超时任务补上释放。\n\n# 怎么防\n每小时对一次账。',
      heading='事故记录', aliases=['超卖'], scope=['示例网店', '事故'], evidence='observation', updated='2025-03-13'),
    E('incident-coupon-stack-20250420', 'incident', '两张券叠加抵扣后出现金额为负的订单', '4 月 20 日出现金额为负的订单：两张券叠加抵扣超过商品价格。',
      '# 现象\n出现应付金额为负的订单。\n\n# 根因\n两张券叠加抵扣，超过了商品价格。\n\n# 修法\n应付金额下限设为 0。\n\n# 怎么防\n限制一单一券。',
      heading='事故记录', aliases=['负价订单'], scope=['示例网店', '事故'], evidence='observation', updated='2025-04-21'),
]

QUERIES = [
    {'q': '包邮门槛是多少', 'expect': ['fact-free-shipping'], 'note': '别名直接命中'},
    {'q': '七天无理由', 'expect': ['fact-refund-window']},
    {'q': '配置文件在哪', 'expect': ['fact-config-location']},
    {'q': '发版要先灰度吗', 'expect': ['procedure-release']},
    {'q': '回滚怎么做', 'expect': ['procedure-rollback']},
    {'q': '超卖是怎么回事', 'expect': ['incident-oversell-20250312']},
    {'q': '优惠券能不能叠加用', 'expect': ['fact-coupon-no-stack']},
    {'q': '短信一天最多发多少', 'expect': ['fact-sms-quota']},
    {'q': '数据库备份保留几天', 'expect': ['fact-backup']},
    {'q': '那个，呃，我想问一下，就是咱们这个要是一直不付钱，对吧，订单多久会自动关闭', 'expect': ['fact-payment-timeout'], 'note': '口语长句'},
    {'q': 'checkout', 'expect': ['module-checkout'], 'note': '英文别名'},
    {'q': '为什么只开一个仓', 'expect': ['rationale-single-warehouse']},
    {'q': '告警多久要响应', 'expect': ['procedure-oncall']},
    {'q': '满 59 包邮', 'expect': ['fact-free-shipping'], 'note': '旧值被覆盖，应该给现行的'},
    {'q': '结算流程', 'expect': ['fact-coupon-no-stack'], 'note': '要靠外扩：约束结算的规则，字面不含“结算”'},
    {'q': '通知服务', 'expect': ['fact-sms-quota'], 'note': '要靠外扩：约束通知服务的限额，字面不含“通知”'},
    {'q': '库存服务 inventory', 'expect': ['incident-oversell-20250312'], 'note': '要靠外扩：库存出过的事故，字面不含“库存”'},
    {'q': '跨境清关税率', 'expect': [], 'note': '知识库里没有，应未命中'},
    {'q': '机器人对战排行榜', 'expect': [], 'note': '知识库里没有，应未命中'},
]


def make(project_root):
    project_root = Path(project_root)
    root = project_root / 'knowledge'
    (project_root / 'docs').mkdir(parents=True, exist_ok=True)
    (project_root / 'docs' / 'SPEC.md').write_text(SPEC, encoding='utf-8', newline='\n')
    (project_root / 'src').mkdir(exist_ok=True)
    (project_root / 'src' / 'checkout.py').write_text('"""下单入口。"""\n\n\ndef place_order(cart):\n    return cart\n', encoding='utf-8', newline='\n')
    for sub in ('entries', 'decisions', 'plans/release', 'runbook', 'handover', 'generated', 'eval'):
        (root / sub).mkdir(parents=True, exist_ok=True)
    (root / 'kb-config.json').write_text(json.dumps({'project': '示例网店'}, ensure_ascii=False), encoding='utf-8')
    for entry_id, text in ENTRIES:
        (root / 'entries' / f'{entry_id}.md').write_text(text, encoding='utf-8', newline='\n')
    (root / 'plans' / 'release' / 'PLAN_gray_release.md').write_text('# 灰度发版方案\n\n## 流量比例\n\n## 观察指标\n', encoding='utf-8', newline='\n')
    (root / 'eval' / 'queries.json').write_text(json.dumps(QUERIES, ensure_ascii=False, indent=1), encoding='utf-8')
    ids = {}
    ids['ship59'] = dec.decide(root, topic='pricing/shipping', new_topic='包邮门槛', topic_aliases=['包邮'], title='满 59 元包邮', authority='user', statement='订单满 59 元包邮。', values='包邮门槛 59 元；适用全部订单',
                               quote='先定五十九包邮吧')['id']
    ids['ship99'] = dec.decide(root, topic='pricing/shipping', title='包邮门槛改成满 99 元，偏远地区除外', authority='user', statement='包邮门槛提高到满 99 元，偏远地区除外。', values='包邮门槛 99 元；偏远地区不包邮',
                               quote='包邮改成九十九吧，五十九亏运费', supersedes=[ids['ship59']], entries=['fact-free-shipping'])['id']
    ids['coupon'] = dec.decide(root, topic='coupon/stacking', new_topic='优惠券能否叠加', title='同一订单只能用一张券，不叠加', authority='user', statement='同一订单只能使用一张优惠券，不能叠加。', values='每单 1 张券',
                               quote='一单只能用一张券，别叠加', entries=['fact-coupon-no-stack'])['id']
    ids['gray'] = dec.decide(root, topic='release/gray', new_topic='发版方式', title='发版一律先灰度 5%', authority='user', statement='所有发版先灰度 5% 流量。', values='灰度比例 5%；适用全部发版',
                             quote='以后发版都先灰度百分之五', entries=['procedure-release'])['id']
    ids['refund'] = dec.decide(root, topic='refund/window', new_topic='退款期限', title='签收后 7 天内无理由退款', authority='user', statement='签收后 7 天内可无理由退款。', values='退款期限 7 天，从签收起算',
                               quote='七天无理由就行', entries=['fact-refund-window'])['id']
    ids['sms'] = dec.decide(root, topic='notify/sms-quota', new_topic='短信限额', title='短信每天最多发 5000 条', authority='coordinator', statement='短信每天最多发送 5000 条。', values='日限额 5000 条',
                            basis='服务商合同约定的日限额')['id']
    ids['night'] = dec.decide(root, topic='release/window', new_topic='发版时间窗', title='只在夜里发版', authority='user', statement='发版只在夜间进行。', values='无', quote='以后只在夜里发')['id']
    dec.withdraw(root, ids['night'], reason='白天也要能发紧急修复', authority='user', quote='算了，白天也可以发')
    return root, ids
