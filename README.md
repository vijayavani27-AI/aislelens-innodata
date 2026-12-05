# AisleLens

A reproducible Visual Task Factory for the Innodata AI Hackathon. AisleLens generates warehouse aisle diagrams and evaluates whether a system can detect when a single blocked aisle changes a valid route.

## Run locally

```sh
python -m pip install -r requirements.txt
python aislelens.py generate output --seed 42 --pairs 4
python aislelens.py validate output
python aislelens.py evaluate output --model pixel --output output/pixel-report.json
python aislelens.py evaluate output --model blind --output output/blind-report.json
python -m unittest -v
```

The Dockerfile provides an isolated Python environment. Run `docker build -t aislelens .` and `docker run --rm aislelens` to execute the test suite.

## Design

- The generator makes matched pairs for route existence, shortest route length, and shortest routes that visit a scan station before the destination.
- Each pair shares a question and differs by exactly one aisle closure. The generator keeps the pair only when that change flips the answer. For shortest-route questions, both versions stay reachable and the closure forces a detour.
- A graph solver generates the reference answer. A separate algorithm decodes the saved PNG's cell colors and performs state-augmented wavefront expansion. Validation checks its answer against the graph reference and confirms each pair changes one walkable aisle into a closure.
- The API evaluator gives the candidate only the PNG and question. Answer keys, pair IDs and hashes stay local. Each image is sent in an independent request. The scorer reports exact-match accuracy by task family and the number of pairs in which both answers are correct.

`sample/` contains a fixed seed-42 set with 24 PNGs, 12 paired scenarios, reference keys, and detailed scoring reports. No sample images or labels were manually corrected.

## Run a vision model

Set `AISLELENS_API_KEY` in the environment. Use a vision-capable model you have access to and an API that supports image inputs in the OpenAI Chat Completions format.

```sh
python aislelens.py evaluate output --model YOUR_MODEL_ID --base-url YOUR_API_BASE_URL --output output/model-report.json
```

For model interfaces without an API, collect answers independently and save them as a JSON object mapping task ID to raw answer string. Pass `--predictions model-answers.json` and a descriptive `--model` label to the same command. Missing responses count as incorrect.

## Validation and limitations

The pixel solver answered 24/24 on the sample and solved both sides of 12/12 pairs. The question-only control answered 7/24 and solved both sides of 0/12 pairs. These are controls for validating the task construction and scoring. The mutation test changes a rendered marker, recomputes the image hash, and checks that validation still rejects the image.

The layouts are synthetic and top-down. Results cover diagram interpretation and discrete routing. Real warehouse photographs, continuous motion, safety compliance, and general model performance are outside this evaluation. Sample IDs are public, so use unpublished seeds when comparing models.

Built with Codex assistance. Image rendering uses Pillow, and graph generation, validation, and scoring use the Python standard library.
