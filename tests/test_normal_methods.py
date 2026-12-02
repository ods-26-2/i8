"""Sprint 4: métodos knn_cosine e logistic_conformity do modelo normal."""
import json

import numpy as np
import pytest

from normal_model import NormalModel
from normal_model.runtime import distance_to_normal

META = ("caixa_papelao", "normal-test", "resnet18", "IMAGENET1K_V1")


def separable(seed=0, n=20, dim=8):
    rng = np.random.default_rng(seed)
    good = np.abs(rng.normal(size=(n, dim))) + np.r_[3, np.zeros(dim - 1)]
    bad = np.abs(rng.normal(size=(n, dim))) + np.r_[np.zeros(dim - 1), 3]
    return good, bad


def test_logistic_conformity_scores_conforming_higher_and_roundtrips(tmp_path):
    good, bad = separable()
    model = NormalModel.build_logistic(np.vstack([good, bad]), [1] * len(good) + [0] * len(bad), *META)
    path = tmp_path / "normal.json"
    model.save(path)
    loaded = NormalModel.load(path)
    assert loaded.method == "logistic_conformity" and loaded.image_count == 40
    good_score = distance_to_normal(good[0], loaded).score
    bad_score = distance_to_normal(bad[0], loaded).score
    assert 0 <= bad_score < 0.5 < good_score <= 1


def test_logistic_conformity_requires_both_classes_and_valid_coef(tmp_path):
    good, _ = separable()
    with pytest.raises(ValueError, match="conformes e defeitos"):
        NormalModel.build_logistic(good, [1] * len(good), *META)
    good, bad = separable()
    model = NormalModel.build_logistic(np.vstack([good, bad]), [1] * 20 + [0] * 20, *META)
    path = tmp_path / "normal.json"
    model.save(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["coef"] = data["coef"][:-1]
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="coeficientes"):
        NormalModel.load(path)


def test_knn_cosine_is_max_cosine_with_references():
    good, bad = separable()
    model = NormalModel.build(good, *META, method="knn_cosine")
    assert distance_to_normal(good[3], model).score == pytest.approx(1.0, abs=1e-5)
    assert distance_to_normal(bad[0], model).score < distance_to_normal(good[0], model).score


def test_default_method_is_unchanged():
    good, _ = separable()
    model = NormalModel.build(good, *META)
    assert model.method == "std_euclidean" and model.references is None and model.coef is None
