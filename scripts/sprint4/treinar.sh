#!/usr/bin/env bash
# Treino reprodutível do I8 (sprint 4). Rodar na raiz do repo i8: bash treinar.sh <caminho da taxonomia defects-a1-1.0.0>
set -euo pipefail
T=$1; R=reports/sprint4-001; A=$R/artefatos; M=dataset/real/manifest.csv
TX="--taxonomy $T/content.json --taxonomy-descriptor $T/descriptor.json --taxonomy-version defects-a1-1.0.0"
N=$A/normal_caixa_papelao_normal-sprint4-001.json
mkdir -p $A
uv run python -m scripts.prepare_dataset $M --inventory $R/inventario.json
uv run python -m scripts.build_normal_model --product caixa_papelao --manifest $M --output $A --model-version normal-sprint4-001 --device cpu --method logistic_conformity
uv run python -m scripts.train_classifier --manifest $M $TX --product caixa_papelao --artifact-version classifier-sprint4-001 --seed 0 --output $A/classifier.json
uv run python -m scripts.predict_manifest --manifest $M --split calibration --normal-model $N --classifier $A/classifier.json $TX --device cpu --output $R/calibration.jsonl
uv run python -m scripts.calibrate_policy --input $R/calibration.jsonl --manifest $M --product caixa_papelao --normal-version normal-sprint4-001 --classifier-version classifier-sprint4-001 --taxonomy-version defects-a1-1.0.0 --policy-version policy-1.0.0 --known-confidence 0.8 --uncertain-margin 0.05 --output $A/policy.json
uv run python -m scripts.predict_manifest --manifest $M --split test --normal-model $N --classifier $A/classifier.json --policy $A/policy.json $TX --device cpu --output $R/test.jsonl
uv run python -m scripts.evaluate $R/test.jsonl --manifest $M --output $R/evaluation.json
