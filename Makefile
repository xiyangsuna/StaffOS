.PHONY: run test validate
run:
	.venv/bin/uvicorn app.main:app --app-dir backend --port 8801
test:
	.venv/bin/python -m pytest backend/tests -q
validate:
	openspec validate --all --strict
