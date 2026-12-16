"""Optional CPU checks. Run with pytest tests/ml_category.py after installing PyTorch."""

import json
from io import BytesIO

import pytest
import torch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse
from PIL import Image

from accounts.models import User
from ai_engine.classifier import suggest
from ai_engine.network import VERSION, build_model
from ai_engine.samples import DATASET, LABELS
from ai_engine.train import metrics, train


def test_metrics_include_mistakes_and_missing_predictions():
    result = metrics(torch.tensor([0, 0, 1, 2, 3]), torch.tensor([0, 1, 1, 2, 2]))
    assert result["accuracy"] == 0.6
    assert result["classes"]["road_damage"]["precision"] == 1
    assert result["classes"]["road_damage"]["recall"] == 0.5
    assert result["classes"]["road_damage"]["f1"] == pytest.approx(2 / 3)
    assert result["classes"]["streetlight"]["f1"] == 0
    assert result["macro"]["f1"] == pytest.approx(0.5)


def test_weak_incompatible_and_broken_models_give_no_suggestion(tmp_path):
    model = build_model()
    with torch.no_grad():
        for weight in model.parameters():
            weight.zero_()
    jpeg = BytesIO()
    Image.new("RGB", (48, 48)).save(jpeg, "JPEG")
    checkpoint = {"version": VERSION, "labels": LABELS, "weights": model.state_dict()}
    for name, data in [
        ("weak", checkpoint),
        ("wrong", checkpoint | {"labels": LABELS[::-1]}),
    ]:
        path = tmp_path / f"{name}.pt"
        torch.save(data, path)
        assert suggest(jpeg.getvalue(), path) is None
    path = tmp_path / "broken.pt"
    path.write_bytes(b"damaged checkpoint")
    assert suggest(jpeg.getvalue(), path) is None


@pytest.mark.django_db
def test_train_reload_and_classify_a_demo_image(
    tmp_path, monkeypatch, client, settings
):
    monkeypatch.chdir(tmp_path)
    train()
    results = tmp_path / "ai_engine/model_weights"
    settings.CIVIC_CATEGORY_MODEL = results / f"{VERSION}.pt"
    report = json.loads((results / "metrics.json").read_text())
    assert report["dataset"] == DATASET
    assert report["version"] == VERSION
    assert 0 < report["shown"] <= 80
    assert 0 <= report["shown_correct"] <= report["shown"]
    call_command("seed_demo")
    client.force_login(User.objects.get(email="citizen@example.test"))
    path = tmp_path / "dataset" / DATASET / "validation/streetlight/000.png"
    photo = SimpleUploadedFile("fixture.png", path.read_bytes(), "image/png")
    response = client.post(reverse("suggest-category"), {"photo": photo})
    assert response.status_code == 200
    result = response.json()["suggestion"]
    assert result["category"] == "streetlight"
    assert result["model_version"] == VERSION
    assert 0.8 <= result["confidence"] <= 1
