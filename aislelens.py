"""Generate and evaluate paired visual tasks about warehouse aisle routing."""

import argparse
import base64
from collections import defaultdict, deque
from hashlib import sha256
import json
import os
from pathlib import Path
import random
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

SIZE, TILE = 7, 62
CELLS = tuple((x, y) for y in range(SIZE) for x in range(SIZE))
COLORS = {
    ".": "#ffffff", "#": "#34435a", "X": "#f9a078",
    "S": "#aee5f4", "G": "#b4e7bd", "C": "#f7dfa0",
}
NAMES = {"S": "Start", "G": "Goal", "C": "Scan station", "X": "Closure", "#": "Rack"}
RULES = ("Move one square at a time, horizontally or vertically. "
         "White squares and lettered markers are walkable. Dark racks and orange X closures "
         "are blocked. Use the image. Reply with only the requested answer.")
QUESTIONS = {
    "reachability": "Can you reach G from S? Reply YES or NO.",
    "shortest": "What is the fewest moves from S to G? Reply with an integer or UNREACHABLE.",
    "checkpoint": "What is the fewest moves from S to G while visiting C before first reaching G? "
                  "Reply with an integer or UNREACHABLE.",
}


def shortest(open_cells, start, goal):
    queue = deque([(start, 0)])
    visited = {start}
    while queue:
        (x, y), distance = queue.popleft()
        if (x, y) == goal:
            return distance
        for cell in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if cell in open_cells and cell not in visited:
                visited.add(cell)
                queue.append((cell, distance + 1))
    return None


def reference(board, kind):
    marks = {value: cell for cell, value in board.items() if value in "SGC"}
    open_cells = {cell for cell, value in board.items() if value not in "#X"}
    start, goal, checkpoint = (marks[key] for key in "SGC")
    if kind == "checkpoint":
        first = shortest(open_cells - {goal}, start, checkpoint)
        last = shortest(open_cells, checkpoint, goal)
        distance = None if first is None or last is None else first + last
    else:
        distance = shortest(open_cells, start, goal)
    if kind == "reachability":
        return "YES" if distance is not None else "NO"
    return "UNREACHABLE" if distance is None else str(distance)


def render(board):
    image = Image.new("RGB", (530, 600), "#ebf1f7")
    draw = ImageDraw.Draw(image)
    large = ImageFont.load_default(size=32)
    medium = ImageFont.load_default(size=20)
    draw.text((48, 25), "Warehouse aisle map", fill="#18263a", font=large)
    for (x, y), value in board.items():
        left, top = 48 + x * TILE, 80 + y * TILE
        draw.rectangle((left, top, left + TILE - 1, top + TILE - 1),
                       fill=COLORS[value], outline="#a6b3c3", width=1)
        if value in "SGCX":
            draw.text((left + TILE / 2, top + TILE / 2), value, fill="#18263a",
                      font=large, anchor="mm")
        if value == "#":
            for offset in (15, 27, 39):
                draw.line((left + 12, top + offset, left + 49, top + offset),
                          fill="#8798b1", width=2)
    for index, (value, label) in enumerate(NAMES.items()):
        left = (48, 148, 245, 391, 48)[index]
        top = 536 if index < 4 else 566
        draw.rectangle((left, top, left + 18, top + 18), fill=COLORS[value],
                       outline="#a6b3c3")
        draw.text((left + 24, top - 4), label, fill="#18263a", font=medium)
    return image


def raster_answer(image, kind):
    """Recover the map from independent image samples and solve by wavefront expansion."""
    palette = {tuple(bytes.fromhex(color[1:])): mark for mark, color in COLORS.items()}
    markers = defaultdict(list)
    allowed = set()
    for x, y in CELLS:
        mark = palette[image.getpixel((48 + x * TILE + 8, 80 + y * TILE + 8))]
        markers[mark].append((x, y))
        if mark not in "#X":
            allowed.add((x, y))
    if any(len(markers[key]) != 1 for key in "SGC"):
        raise ValueError("Raster must contain exactly one marker of each kind")
    start, goal, checkpoint = (markers[key][0] for key in "SGC")
    require_scan = kind == "checkpoint"
    frontier = {(start, False)}
    seen = frontier.copy()
    distance = 0
    while frontier:
        if (goal, True) in frontier or (not require_scan and (goal, False) in frontier):
            return "YES" if kind == "reachability" else str(distance)
        successors = set()
        for (x, y), scanned in frontier:
            for a, b in allowed:
                if abs(a - x) + abs(b - y) == 1 and ((a, b) != goal or scanned or not require_scan):
                    successors.add(((a, b), scanned or (a, b) == checkpoint))
        frontier = successors - seen
        seen.update(frontier)
        distance += 1
    return "NO" if kind == "reachability" else "UNREACHABLE"


def generate_board(rng, kind):
    for _ in range(5000):
        start, goal, scan = rng.sample(CELLS, 3)
        markers = {start: "S", goal: "G", scan: "C"}
        board = {cell: markers.get(cell) or ("#" if rng.random() < .31 else ".") for cell in CELLS}
        normal = reference(board, kind)
        if normal in {"NO", "UNREACHABLE"}:
            continue
        candidates = [cell for cell in CELLS if board[cell] == "."]
        rng.shuffle(candidates)
        for cell in candidates:
            closed = board | {cell: "X"}
            detour = reference(closed, kind)
            requires_detour = kind == "shortest" or (kind == "checkpoint" and rng.random() < .65)
            if requires_detour and detour == "UNREACHABLE":
                continue
            if detour != normal:
                return board, closed
    raise RuntimeError(f"No usable {kind} pair found")


def jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def read_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def generate(destination, seed, pairs_per_kind):
    rng = random.Random(seed)
    tasks, answers = [], []
    (destination / "images").mkdir(parents=True, exist_ok=True)
    for kind, question in QUESTIONS.items():
        for index in range(pairs_per_kind):
            boards = list(generate_board(rng, kind))
            rng.shuffle(boards)
            pair = f"{kind}-{index + 1:02d}"
            for board in boards:
                # An opaque ID leaves condition names and pair position out of the model input.
                task_id = f"map-{rng.getrandbits(64):016x}"
                path = Path("images") / f"{task_id}.png"
                render(board).save(destination / path)
                answer = reference(board, kind)
                image_hash = sha256((destination / path).read_bytes()).hexdigest()
                tasks.append({"id": task_id, "kind": kind, "image": path.as_posix(),
                              "question": f"{RULES}\n{question}", "sha256": image_hash})
                answers.append({"id": task_id, "pair": pair, "answer": answer,
                                "closure": "X" in board.values()})
    rng.shuffle(tasks)
    jsonl(destination / "tasks.jsonl", tasks)
    jsonl(destination / "answers.jsonl", answers)
    return validate(destination)


def validate(dataset):
    tasks = read_rows(dataset / "tasks.jsonl")
    keys = read_rows(dataset / "answers.jsonl")
    answers = {row["id"]: row for row in keys}
    if (len(answers) != len(keys) or len(tasks) != len(answers)
            or {row["id"] for row in tasks} != answers.keys()):
        raise ValueError("Task and answer IDs must match one-to-one")
    pairs = defaultdict(list)
    for task in tasks:
        key = answers[task["id"]]
        path = dataset / task["image"]
        if sha256(path.read_bytes()).hexdigest() != task["sha256"]:
            raise ValueError(f"Image hash mismatch: {path}")
        with Image.open(path) as image:
            picture = image.convert("RGB")
            if raster_answer(picture, task["kind"]) != key["answer"]:
                raise ValueError(f"Image answer mismatch: {path}")
            pairs[key["pair"]].append((task, key, picture))
    for pair, records in pairs.items():
        if len(records) != 2:
            raise ValueError(f"Expected two images for {pair}")
        (task1, key1, image1), (task2, key2, image2) = records
        changes = [cell for cell in CELLS if sample(image1, cell) != sample(image2, cell)]
        if (task1["question"] != task2["question"] or key1["answer"] == key2["answer"]
                or key1["closure"] == key2["closure"] or len(changes) != 1):
            raise ValueError(f"Invalid counterfactual: {pair}")
        cell = changes[0]
        for key, image in ((key1, image1), (key2, image2)):
            expected = COLORS["X" if key["closure"] else "."]
            if sample(image, cell) != tuple(bytes.fromhex(expected[1:])):
                raise ValueError(f"Expected one aisle to close: {pair}")
    return {"verified_images": len(tasks), "verified_pairs": len(pairs)}


def sample(image, cell):
    x, y = cell
    return image.getpixel((48 + x * TILE + 8, 80 + y * TILE + 8))


def score(tasks, keys, predictions):
    by_kind = defaultdict(lambda: {"correct": 0, "total": 0})
    pairs = defaultdict(list)
    details = []
    for task in tasks:
        task_id = task["id"]
        answer = keys[task_id]["answer"]
        raw = predictions.get(task_id, "")
        correct = raw.strip().upper() == answer
        by_kind[task["kind"]]["total"] += 1
        by_kind[task["kind"]]["correct"] += correct
        pairs[keys[task_id]["pair"]].append(correct)
        details.append({"id": task_id, "kind": task["kind"], "answer": answer,
                        "prediction": raw, "correct": correct})
    return {"correct": sum(row["correct"] for row in details), "total": len(details),
            "both_pair_members_correct": sum(len(pair) == 2 and all(pair) for pair in pairs.values()),
            "pairs": len(pairs), "by_kind": dict(by_kind), "details": details}


def model_response(task, image, model, base_url, key):
    data_url = "data:image/png;base64," + base64.b64encode(image.read_bytes()).decode("ascii")
    body = {"model": model, "messages": [{"role": "user", "content": [
        {"type": "text", "text": task["question"]},
        {"type": "image_url", "image_url": {"url": data_url}},
    ]}]}
    request = Request(base_url.rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                      {"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urlopen(request, timeout=90) as response:
        return json.load(response)["choices"][0]["message"]["content"]


def evaluate(dataset, model, output, base_url, prediction_file=None):
    validate(dataset)
    tasks = read_rows(dataset / "tasks.jsonl")
    keys = {row["id"]: row for row in read_rows(dataset / "answers.jsonl")}
    predictions = {}
    if prediction_file:
        predictions = json.loads(prediction_file.read_text(encoding="utf-8"))
        if (not isinstance(predictions, dict) or not predictions
                or not all(key in keys and isinstance(value, str)
                           for key, value in predictions.items())):
            raise ValueError("Predictions must map known task IDs to answer strings")
    for task in tasks:
        if prediction_file:
            continue
        if model == "pixel":
            with Image.open(dataset / task["image"]) as image:
                result = raster_answer(image.convert("RGB"), task["kind"])
        elif model == "blind":
            result = "YES" if task["kind"] == "reachability" else "UNREACHABLE"
        else:
            result = model_response(task, dataset / task["image"], model, base_url,
                                    os.environ["AISLELENS_API_KEY"])
        predictions[task["id"]] = result
    report = {"model": model, **score(tasks, keys, predictions)}
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return {key: value for key, value in report.items() if key != "details"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("generate")
    create.add_argument("dataset", type=Path)
    create.add_argument("--seed", type=int, default=42)
    create.add_argument("--pairs", type=int, default=4, help="Pairs per question family")
    check = commands.add_parser("validate")
    check.add_argument("dataset", type=Path)
    run = commands.add_parser("evaluate")
    run.add_argument("dataset", type=Path)
    run.add_argument("--model", required=True, help="'pixel', 'blind', or a vision model ID")
    run.add_argument("--base-url", default="https://api.openai.com/v1")
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--predictions", type=Path, help="Optional JSON map of model answers by task ID")
    args = parser.parse_args()
    if args.command == "generate":
        if args.pairs < 1:
            parser.error("--pairs must be at least 1")
        result = generate(args.dataset, args.seed, args.pairs)
    elif args.command == "validate":
        result = validate(args.dataset)
    else:
        result = evaluate(args.dataset, args.model, args.output, args.base_url, args.predictions)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
