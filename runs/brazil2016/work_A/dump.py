import json
c=json.load(open('cards_all.json'))
with open('work_A/compact.txt','w') as f:
    for x in c:
        g=';'.join(x.get('格子') or [])
        f.write(f"{x['id']}|{x['可信度初评']}|{'事后' if x['事后资料']=='是' else ''}|{x['发布日期']}|{g[:60]}|{x['事实'][:230]}\n")
