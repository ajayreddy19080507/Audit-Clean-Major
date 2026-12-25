import json

with open('results/llm_local_full/runs.jsonl', encoding='utf-8') as f:
    runs = [json.loads(line) for line in f]

for i, r in enumerate(runs):
    issues = r.get('plan', {}).get('issues', [])
    if issues:
        print(f"line {i:3d}: {r['dataset']} r{r['repeat']} {r['system']}: {issues}")

