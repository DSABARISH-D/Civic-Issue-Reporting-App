"""Train and evaluate the demo model with python -m ai_engine.train."""

import csv
import json
from copy import deepcopy
from io import BytesIO
from pathlib import Path

import torch
from PIL import Image
from torch import nn

from .classifier import MIN_SCORE
from .network import VERSION, build_model, pixels
from .samples import DATASET, LABELS, SPLITS, make_dataset

SEED = 2106


def load_split(root, split):
    images, targets = [], []
    with (root / "manifest.csv").open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["split"] != split:
                continue
            # Match the JPEG conversion used for validated RGB uploads.
            data = BytesIO()
            with Image.open(root / row["path"]) as image:
                image.save(data, "JPEG", quality=85)
            images.append(pixels(data.getvalue()))
            targets.append(LABELS.index(row["label"]))
    return torch.stack(images), torch.tensor(targets)


def metrics(targets, predictions):
    results = {}
    for i, label in enumerate(LABELS):
        actual = targets == i
        predicted = predictions == i
        hits = (actual & predicted).sum().item()
        support = actual.sum().item()
        count = predicted.sum().item()
        results[label] = {
            "support": support,
            "precision": hits / count if count else 0,
            "recall": hits / support if support else 0,
            "f1": 2 * hits / (support + count) if support + count else 0,
        }
    return {
        "accuracy": (targets == predictions).sum().item() / len(targets),
        "macro": {
            name: sum(row[name] for row in results.values()) / len(results)
            for name in ("precision", "recall", "f1")
        },
        "classes": results,
    }


def train():
    torch.set_num_threads(1)
    torch.manual_seed(SEED)
    root = make_dataset("dataset")
    inputs, labels = load_split(root, "train")
    validation, answers = load_split(root, "validation")
    model = build_model()
    optimizer = torch.optim.Adam(model.parameters(), lr=0.003)
    loss = nn.CrossEntropyLoss()
    best_loss = float("inf")
    for epoch in range(1, 13):
        model.train()
        for batch in torch.randperm(len(labels)).split(32):
            optimizer.zero_grad()
            loss(model(inputs[batch]), labels[batch]).backward()
            optimizer.step()
        model.eval()
        with torch.inference_mode():
            validation_loss = loss(model(validation), answers).item()
        if validation_loss < best_loss:
            best_loss = validation_loss
            best_epoch = epoch
            weights = deepcopy(model.state_dict())

    model.load_state_dict(weights)
    test, targets = load_split(root, "test")
    with torch.inference_mode():
        scores, predictions = model(test).softmax(dim=1).max(dim=1)
    shown = scores >= MIN_SCORE
    report = {
        "dataset": DATASET,
        "version": VERSION,
        "seed": SEED,
        "per_class": SPLITS,
        "epoch": best_epoch,
        "validation_loss": best_loss,
        "test": metrics(targets, predictions),
        "threshold": MIN_SCORE,
        "shown": shown.sum().item(),
        "shown_correct": ((targets == predictions) & shown).sum().item(),
    }
    directory = Path("ai_engine/model_weights")
    directory.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"version": VERSION, "labels": LABELS, "weights": weights},
        directory / f"{VERSION}.pt",
    )
    output = json.dumps(report, indent=2)
    (directory / "metrics.json").write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    train()
