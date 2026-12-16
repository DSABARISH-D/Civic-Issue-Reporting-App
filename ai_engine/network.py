"""Optional CPU model. Django imports this module only for enabled predictions."""

from io import BytesIO

import torch
from PIL import Image
from torch import nn

from .samples import LABELS

VERSION = "demo-cnn-v1"


def pixels(jpeg):
    with Image.open(BytesIO(jpeg)) as photo:
        rgb = photo.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
    data = torch.frombuffer(bytearray(rgb.tobytes()), dtype=torch.uint8)
    return data.reshape(48, 48, 3).permute(2, 0, 1).float() / 255


def build_model():
    return nn.Sequential(
        nn.Conv2d(3, 8, 3, padding=1),
        nn.ReLU(),
        nn.MaxPool2d(2),
        nn.Conv2d(8, 16, 3, padding=1),
        nn.ReLU(),
        nn.MaxPool2d(2),
        nn.Conv2d(16, 24, 3, padding=1),
        nn.ReLU(),
        nn.AdaptiveAvgPool2d((3, 3)),
        nn.Flatten(),
        nn.Linear(24 * 3 * 3, len(LABELS)),
    )


def load_model(path):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint["version"] != VERSION or checkpoint["labels"] != LABELS:
        raise ValueError("Unexpected category model")
    model = build_model()
    model.load_state_dict(checkpoint["weights"])
    return model.eval()


@torch.inference_mode()
def predict(model, jpeg):
    scores = model(pixels(jpeg).unsqueeze(0)).softmax(dim=1)
    score, index = scores[0].max(0)
    return LABELS[index.item()], score.item(), VERSION
