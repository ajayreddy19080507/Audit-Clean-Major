import json

with open('results/llm_local_full/runs.jsonl', encoding='utf-8') as f:
    runs = [json.loads(line) for line in f]

for ds in ['synthetic', 'flights', 'beers', 'hospital']:
    print(f"\n==================== {ds} ====================")
    for rep in range(5):
        # find codegen_contracts or codegen_auto
        r = next(r for r in runs if r['dataset'] == ds and r['repeat'] == rep and r['system'] == 'codegen_contracts')
        plan = r.get('plan', {})
        info = r.get('info', {})
        tokens_p = r.get('tokens_prompt')
        tokens_c = r.get('tokens_completion')
        issues = plan.get('issues', [])
        steps = plan.get('steps', [])
        info_steps = info.get('steps', [])
        print(f"Repeat {rep}: tokens={tokens_p}/{tokens_c}, issues={issues}, plan_steps={len(steps)}, info_steps={len(info_steps)}")
        if steps:
            for s in steps:
                print(f"   step: id={s.get('id')}, title={s.get('title')}, targets={s.get('target_columns') or s.get('targets')}")
        if info_steps:
            for s in info_steps:
                print(f"   info_step: id={s.get('id')}, applied={s.get('applied')}, rejected={s.get('rejected')}, flags={s.get('flags')}")

