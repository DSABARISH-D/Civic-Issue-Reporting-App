# Category suggestions for the local demo

A resident can ask for a suggestion from the first attached image, use it or choose any listed category. The default setup uses manual entry. [Try it locally](local-setup.md#optional-category-suggestions) or see the [API](api-design.md#suggest-a-category).

## Data and licence

`illustrations-v1` contains 480 original 96 × 96 PNG drawings. The [generator](../ai_engine/samples.py) draws a pothole, scattered waste by a bin, a leaking pipe or an unlit lamp. Position, colour, rotation, surface texture and orientation vary. The generated illustrations are released under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). This dedication covers only the generated illustration fixtures.

Each label has 80 training, 20 validation and 20 test scenes. A separate seed identifies each scene by dataset version, split, label and index. The generator rejects repeated file hashes. The local `dataset/illustrations-v1/manifest.csv` records each path, label, split, source ID, SHA-256 and licence. No images are copied from reports or external sources.

The same drawing rules produce all three splits. The test measures recognition of new variations of those drawings. A model can learn shortcuts such as lane markings or pipe colours. A drawing of a lamp cannot establish whether a real streetlight works. The model has no examples for eight of the twelve demo categories and can assign high scores to unrelated inputs.

## Training

The [training command](../ai_engine/train.py) generates the data, trains on 320 scenes, selects weights by the lowest cross-entropy loss on 80 validation scenes, then evaluates the selected weights on 80 held-out scenes. Repeating the command regenerates the same sample set.

- Model `demo-cnn-v1` has three convolution layers, pooling and a linear output with four scores. It has 5,740 trainable parameters.
- The training pipeline converts the drawings to JPEG at quality 85, like the upload path. It resizes RGB images to 48 × 48 and scales each channel to the range 0–1.
- This run used Python 3.12.16, Pillow 13.0.0 and PyTorch 2.10.0+cpu with one CPU thread. The seed was 2106. Adam used a learning rate of 0.003 and batches of 32 for 12 epochs. Epoch 12 had the lowest validation loss.
- The model returns no suggestion below a softmax score of 0.80. This fixed cutoff is a demo choice. The scores are uncalibrated.

## Held-out results

Top predictions were correct for **79 of 80 synthetic drawings (98.75%)**. The one error was a water leak classified as road damage. These metrics include all test images before applying the cutoff.

| Category | Test images | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: |
| Road damage | 20 | 0.9524 | 1.0000 | 0.9756 |
| Garbage collection | 20 | 1.0000 | 1.0000 | 1.0000 |
| Water leakage | 20 | 1.0000 | 0.9500 | 0.9744 |
| Streetlight failure | 20 | 1.0000 | 1.0000 | 1.0000 |
| Macro average | 80 total | 0.9881 | 0.9875 | 0.9875 |

At the cutoff, 75 images received suggestions and five received none. All 75 displayed suggestions matched their synthetic labels. The training command writes full values to `ai_engine/model_weights/metrics.json` beside the local weights. Both output directories stay out of Git.

## Limits

Real photo accuracy is unknown. Leave the model off outside the local demo. Evaluation on photographs would require an approved, licensed and independently labelled dataset, with images from each incident kept in the same split. No citizen records, external inference service or live deployment are required here.
