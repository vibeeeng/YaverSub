.PHONY: dev test

dev:
	.venv/bin/uvicorn app.main:app --reload

test:
	.venv/bin/pytest -q
