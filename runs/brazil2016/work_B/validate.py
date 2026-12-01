# -*- coding: utf-8 -*-
import json, re, collections
BASE = '/home/claude/tuiyan-agent/runs/brazil2016'
cards = {c['id']: c for c in json.load(open(f'{BASE}/cards_all_base.json'))}
d = json.load(open(f'{BASE}/deduction_B.json'))
errs = []
allids = set(re.findall(r'R\d{3}-\d{3}', json.dumps(d, ensure_ascii=False)))
missing = sorted(i for i in allids if i not in cards)
if missing: errs.append(f'不存在的卡片: {missing}')

def chk_main(where, ids):
    for i in ids:
        if i not in cards: errs.append(f'{where}: {i} 不存在')
        elif cards[i]['事后资料'] == '是': errs.append(f'{where}: 主依据含事后卡 {i}')

chk_main('核心判断', d['核心判断']['依据卡片'])
for p in d['共同前提']['前提']: chk_main(p['id'], p['依据卡片'])
edge_ids = {e['id'] for e in d['补充关系边']}
for e in d['补充关系边']: chk_main(e['id'], e['依据卡片'])
for f in d['形态']:
    chk_main(f['id'], f['依据卡片'])
    for e in f['依据关系边']:
        if e not in edge_ids: errs.append(f"{f['id']}: 关系边 {e} 不存在")
    for i in f['事后资料卡']:
        if cards.get(i, {}).get('事后资料') != '是': errs.append(f"{f['id']}: 事后资料卡 {i} 不是事后卡")
for o in d['观察名单']: chk_main(o['id'], o['依据卡片'])
for x in d['外部冲击条件判断']: chk_main(x['类型'], x['依据卡片'])
for x in d['截止前已失败的确认现状']: chk_main('确认现状', x['依据卡片'])
for x in d['未纳入的方向']: chk_main('未纳入:' + x['方向'], x['依据卡片'])

n = len(d['形态'])
cnt = collections.Counter()
for f in d['形态']:
    s = f['成败']
    k = '成功' if s.startswith(('成功', '部分成功')) else ('失败/先热后冷' if s.startswith(('失败', '先热后冷')) else '不确定')
    cnt[k] += 1
assert 12 <= n <= 25
assert cnt['失败/先热后冷'] >= n / 4
assert len(d['观察名单']) <= 10
assert len(d['可能押错的判断']) >= 3
assert len(d['外部冲击条件判断']) >= 3
print('形态数', n, dict(cnt))
print('污染分布', collections.Counter(f['污染自检']['评级'] for f in d['形态']))
print('可信度分布', collections.Counter(f['可信度'] for f in d['形态']))
print('引用卡片总数', len(allids))
print('错误:', errs if errs else '无')
