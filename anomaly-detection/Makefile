.PHONY: sync data train report test lint typecheck all clean

sync:
	uv sync

data:
	uv run python -m data.generator --config configs/data.yaml --out data/synthetic/

train:
	uv run python -m models.train --model baseline         --config configs/baseline.yaml
	uv run python -m models.train --model isolation_forest --config configs/isoforest.yaml
	uv run python -m models.train --model residual         --config configs/residual.yaml
	uv run python -m models.train --model tcn              --config configs/tcn.yaml

report:
	uv run python -m eval.report --out docs/RESULTS.md

test:
	uv run pytest

lint:
	uv run ruff check .

typecheck:
	uv run mypy .

all: data train report test

clean:
	rm -rf data/synthetic runs docs/figs/*.png docs/results_metrics.json
