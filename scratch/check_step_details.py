import json

with open('results/llm_local_full/runs.jsonl', encoding='utf-8') as f:
    runs = [json.loads(line) for line in f]

for r in runs:
    if r['system'] in ['codegen_contracts', 'guard', 'review']:
        info = r.get('info', {})
        for s in info.get('steps', []):
            print(f"{r['dataset']} r{r['repeat']} {r['system']} step {s.get('id')}: title={s.get('title')}, targets={s.get('targets')}, applied={s.get('applied')}, contract_ok={s.get('contract_ok')}, flags={s.get('flags')}, changed={s.get('cells_changed')}, fixed={s.get('fixed')}, broken={s.get('broken')}")

