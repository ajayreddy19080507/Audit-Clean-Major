import json
from collections import defaultdict

with open('results/llm_local_full/runs.jsonl', encoding='utf-8') as f:
    runs = [json.loads(line) for line in f]

print(f"Total runs: {len(runs)}")

# 1. First planner call prompt tokens per dataset
first_tokens = {}
for r in runs:
    ds = r['dataset']
    if ds not in first_tokens and r.get('tokens_prompt'):
        first_tokens[ds] = r['tokens_prompt']

print("\n--- First Planner Call Prompt Tokens ---")
for ds, tok in first_tokens.items():
    flag = " [FLAGGED > 7000 tokens: may have been truncated]" if tok > 7000 else ""
    print(f"  {ds:10s}: {tok} tokens{flag}")

# 2. Inspect plan errors and issues per dataset
print("\n--- Planner Issues Breakdown per Dataset ---")
for ds in ['synthetic', 'flights', 'beers', 'hospital']:
    ds_runs = [r for r in runs if r['dataset'] == ds]
    by_rep = defaultdict(dict)
    for r in ds_runs:
        by_rep[r['repeat']][r['system']] = r
    
    invalid_json_count = 0
    rejected_code_count = 0
    unknown_cols_count = 0
    total_steps = 0
    
    for rep, sys_dict in by_rep.items():
        # Get one representative run for the plan
        sample_r = sys_dict.get('codegen_contracts') or list(sys_dict.values())[0]
        plan = sample_r.get('plan') or {}
        if plan.get('invalid_json') or 'error' in plan:
            invalid_json_count += 1
            print(f"  {ds} rep {rep} planner error: {plan.get('error') or 'invalid_json'}")
        
        # Check unknown columns or rejected code across all steps
        for sys_name, r in sys_dict.items():
            info = r.get('info') or {}
            for s in info.get('steps', []):
                if sys_name == 'codegen_contracts':
                    total_steps += 1
                    rej = s.get('rejected') or s.get('rejection_reason')
                    if rej:
                        rejected_code_count += 1
                        print(f"  {ds} rep {rep} step {s.get('id')} rejected: {rej}")
                if 'unknown_column' in s.get('flags', []):
                    unknown_cols_count += 1

    print(f"{ds:10s}: invalid_json={invalid_json_count}/5, rejected_code={rejected_code_count}, unknown_columns={unknown_cols_count}")

# 3. Guard and review flags
print("\n--- Guard and Review Flag Breakdown ---")
for ds in ['synthetic', 'flights', 'beers', 'hospital']:
    ds_runs = [r for r in runs if r['dataset'] == ds]
    guard_flags = defaultdict(int)
    review_flags = defaultdict(int)
    guard_steps_flagged = 0
    review_steps_flagged = 0
    
    for r in ds_runs:
        sys_name = r['system']
        info = r.get('info') or {}
        steps = info.get('steps', [])
        for s in steps:
            fls = s.get('flags', [])
            if sys_name == 'guard':
                if fls:
                    guard_steps_flagged += 1
                for fl in fls:
                    guard_flags[fl] += 1
            elif sys_name == 'review':
                if fls:
                    review_steps_flagged += 1
                for fl in fls:
                    review_flags[fl] += 1
                    
    print(f"{ds:10s}:")
    print(f"  Guard:  {guard_steps_flagged} steps flagged. Guardrails: {dict(guard_flags)}")
    print(f"  Review: {review_steps_flagged} steps flagged. Guardrails: {dict(review_flags)}")

