import json
from collections import Counter

with open('results/llm_local_full/runs.jsonl', encoding='utf-8') as f:
    runs = [json.loads(line) for line in f]

for ds in ['synthetic', 'flights', 'beers', 'hospital']:
    print(f"\n==================== {ds} ====================")
    seen_reps = set()
    unique_issues = Counter()
    for r in runs:
        if r['dataset'] != ds:
            continue
        rep = r['repeat']
        if rep in seen_reps:
            continue
        seen_reps.add(rep)
        plan = r.get('plan', {})
        issues = plan.get('issues', [])
        for iss in issues:
            unique_issues[iss] += 1
        steps = plan.get('steps', [])
        print(f"Repeat {rep}:")
        print(f"  issues: {issues}")
        print(f"  steps count: {len(steps)}")
        if not steps and 'raw' in plan:
            print(f"  raw preview: {repr(plan['raw'][:200])}")
    print(f"Unique Planner Issues (per plan, 5 plans total): {dict(unique_issues)}")

