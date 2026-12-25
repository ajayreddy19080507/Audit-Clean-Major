PY = PYTHONPATH=libs:. python3
MODEL ?=
ARGS ?=
DIR ?= results/llm
.PHONY: guarded-edits llm-summary test integrity synthetic sensitivity overhead figures paper reproduce demo-data llm-smoke llm-selftest llm-dry llm-trial llm-run

test:
	$(PY) -m unittest discover -s tests -v

integrity:     # E1 rollback fidelity + E2 ledger attacks (~20 s)
	$(PY) -m experiments.run_integrity

synthetic:     # E3 guardrail study (~60 s)
	$(PY) -m experiments.run_synthetic --trials 300

sensitivity:   # E4-E6 ablation, G2 limit, reviewer accuracy (~100 s)
	$(PY) -m experiments.run_sensitivity

guarded-edits: # E8 direct LLM edits through evidence gate + grouped review (replays the cache, no API key)
	$(PY) -m experiments.run_guarded_edits

overhead:      # E7 timing (machine dependent)
	$(PY) -m experiments.run_overhead

figures:
	python3 paper/make_figures.py

paper:         # rebuilds paper/AuditClean_IEEE_Paper_Draft.docx from results/*.json
	$(PY) paper/build_paper.py

reproduce: integrity synthetic sensitivity overhead figures paper

demo-data:
	PYTHONPATH=libs python3 demo/make_demo.py

llm-smoke:     # offline smoke test of the whole runner (mock provider; never use for the paper)
	$(PY) -m experiments.llm.run_llm --provider mock --datasets synthetic --repeats 2

llm-selftest:
	$(PY) -m experiments.llm.run_llm --provider gemini --model $(MODEL) --selftest $(ARGS)

llm-dry:
	$(PY) -m experiments.llm.run_llm --provider gemini --model $(MODEL) --dry-run $(ARGS)

llm-summary:
	$(PY) -m experiments.llm.summarize $(DIR)

llm-trial:
	$(PY) -m experiments.llm.run_llm --provider gemini --model $(MODEL) --datasets hospital --repeats 1 --max-rows 200 --out results/llm_trial $(ARGS)

llm-run:
	$(PY) -m experiments.llm.run_llm --provider gemini --model $(MODEL) --datasets hospital beers flights synthetic --repeats 5 $(ARGS)
