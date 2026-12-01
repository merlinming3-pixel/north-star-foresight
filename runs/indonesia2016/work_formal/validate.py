# -*- coding: utf-8 -*-
import json, os, re
from collections import Counter
W = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cards = {c['id']: c for c in json.load(open(os.path.join(W, 'cards_all.json'), encoding='utf-8'))}
POST = {k for k, v in cards.items() if v.get('事后资料') == '是'}
d = json.load(open(os.path.join(W, 'deduction.json'), encoding='utf-8'))
txt = json.dumps(d, ensure_ascii=False)
ids = set(re.findall(r'R\d{3}-\d{3}', txt))
missing = sorted(i for i in ids if i not in cards)
errs = []
def main_check(where, lst):
    for i in lst:
        if i not in cards: errs.append(f'{where}: 不存在 {i}')
        elif i in POST: errs.append(f'{where}: 主依据含事后卡 {i}')
main_check('核心判断', d['核心判断']['依据卡片'])
for p in d['共同前提']['各前提']: main_check(p['id'], p['依据卡片'])
edge_ids = {e['id'] for e in d['补充关系边']}
for e in d['补充关系边']: main_check(e['id'], e['依据卡片'])
for x in d['可能押错的判断']: main_check('押错', x['依据卡片'])
for x in d['外部冲击条件判断']: main_check('冲击', x['依据卡片'])
for x in d['截止前已失败的确认现状']: main_check('现状', x['依据卡片'])
for f in d['形态']:
    main_check(f['id'], f['依据卡片'])
    for i in f['事后资料卡']:
        if i not in POST: errs.append(f"{f['id']}: 事后资料卡列了非事后卡 {i}")
    for e in f['依据关系边']:
        if e not in edge_ids: errs.append(f"{f['id']}: 关系边不存在 {e}")
    # 正文中内联引用的事后卡须带"事后"字样提示
    body = json.dumps({k: v for k, v in f.items() if k != '事后资料卡'}, ensure_ascii=False)
    for i in set(re.findall(r'R\d{3}-\d{3}', body)) & POST:
        ctx = body[max(0, body.find(i) - 30): body.find(i) + 12]
        if '事后' not in ctx: errs.append(f"{f['id']}: 正文内联事后卡 {i} 未标注")
# 其他部分正文中的事后卡
rest = json.dumps({k: v for k, v in d.items() if k != '形态'}, ensure_ascii=False)
for i in set(re.findall(r'R\d{3}-\d{3}', rest)) & POST:
    ctx = rest[max(0, rest.find(i) - 40): rest.find(i) + 12]
    if '事后' not in ctx: errs.append(f'非形态部分内联事后卡 {i} 未标注: {ctx}')
st = Counter(f['成败'] for f in d['形态'])
n = len(d['形态']); fail = st['失败'] + st['先热后冷']
succ = st['成功'] + st['部分成功']
print('形态数', n, dict(st))
print(f'成功(含部分) {succ} / 失败或先热后冷 {fail} / 不确定 {st["不确定"]};失败占比 {fail/n:.2f}(要求≥0.25)')
print('污染自检', dict(Counter(f['污染自检']['评级'] for f in d['形态'])))
print('引用卡片 id 总数', len(ids), '不存在', missing)
print('未达标格子统计', sum(len(f['未达标格子']) for f in d['形态']))
print('错误', errs if errs else '无')
assert not missing and not errs and fail / n >= 0.25 and 12 <= n <= 25
print('校验通过')
