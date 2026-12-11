"""One-job Colab SFT worker for TFAI. Fails closed if the base checkpoint or data gates are missing."""
from __future__ import annotations
import hashlib, json, os, random, subprocess, tempfile, time
from pathlib import Path
import requests
import boto3
import torch
from tokenizers import Tokenizer

API = os.environ["TFAI_STAGING_API"].rstrip("/")
TOKEN = os.environ["TFAI_TRAINING_WORKER_TOKEN"]
BUCKET = os.environ["TFAI_PRIVATE_BUCKET"]
S3_ENDPOINT = os.environ["TFAI_S3_ENDPOINT"]
S3_KEY = os.environ["TFAI_S3_ACCESS_KEY_ID"]
S3_SECRET = os.environ["TFAI_S3_SECRET_ACCESS_KEY"]
BASE_KEY = os.environ["TFAI_BASE_MODEL_OBJECT_KEY"]
REPO = os.getenv("TFAI_GITHUB_REPOSITORY", "denismligo10-star/tanzania-foundation-ai")
BRANCH = os.getenv("TFAI_GITHUB_BRANCH", "feature/admin-ai-training-center")
LANGS = {"swa", "eng", "hau", "yor", "ibo", "amh", "zul"}
HEADERS = {"X-TFAI-Worker-Token": TOKEN}
DEVICE = "cuda" if torch.cuda.is_available() else "cpu"
SEED = 42

def api(method, path, **kwargs):
    response = requests.request(method, API + path, headers=HEADERS, timeout=90, **kwargs)
    response.raise_for_status()
    return response.json() if response.content else None

def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def make_s3():
    return boto3.client("s3", endpoint_url=S3_ENDPOINT, aws_access_key_id=S3_KEY,
        aws_secret_access_key=S3_SECRET, region_name=os.getenv("TFAI_S3_REGION", "auto"))

def validate_records(records):
    valid = []
    counts = {lang: 0 for lang in LANGS}
    for row in records:
        lang = str(row.get("language", "")).lower()
        prompt, answer = str(row.get("prompt", "")).strip(), str(row.get("response", "")).strip()
        if lang not in LANGS or not prompt or not answer:
            continue
        valid.append({"language": lang, "prompt": prompt, "response": answer})
        counts[lang] += 1
    missing = {k: v for k, v in counts.items() if v < 2}
    if len(valid) < 32 or missing:
        raise RuntimeError(f"Approved snapshot failed SFT gate: {len(valid)} records; need >=32 and >=2 per language. Counts={counts}")
    return valid, counts

def split_by_language(records):
    random.seed(SEED)
    train, val = [], []
    for lang in sorted(LANGS):
        rows = [r for r in records if r["language"] == lang]
        random.shuffle(rows)
        if len(rows) < 2:
            raise RuntimeError(f"Not enough records to split language {lang}.")
        # Reserve roughly 10% for validation while keeping at least one train row.
        val_count = max(1, min(len(rows) - 1, round(len(rows) * 0.1)))
        val.extend(rows[:val_count])
        train.extend(rows[val_count:])
    random.shuffle(train)
    random.shuffle(val)
    return train, val

def encode_example(tokenizer, row, block_size):
    prompt_ids = tokenizer.encode(row["prompt"]).ids
    response_ids = tokenizer.encode(row["response"]).ids
    # Keep a non-empty response target even for long prompts.
    max_prompt = max(1, block_size - 2)
    prompt_ids = prompt_ids[:max_prompt]
    response_ids = response_ids[:max(1, block_size - len(prompt_ids) - 1)]
    prefix = [2] + prompt_ids
    full = prefix + response_ids + [3]
    full = full[:block_size + 1]
    if len(full) <= len(prefix):
        return None
    x, y = full[:-1], full[1:]
    # Prompt tokens are context only; train loss only on response and EOS.
    mask_count = len(prefix) - 1
    y[:mask_count] = [0] * mask_count
    return x[:block_size], y[:block_size]

def build_batch(rows, tokenizer, block_size, device):
    samples = [encode_example(tokenizer, row, block_size) for row in rows]
    samples = [x for x in samples if x is not None]
    if not samples:
        raise RuntimeError("No tokenizable SFT examples.")
    width = max(len(x[0]) for x in samples)
    inputs, targets = [], []
    for x, y in samples:
        inputs.append(x + [0] * (width-len(x)))
        targets.append(y + [0] * (width-len(y)))
    return torch.tensor(inputs, dtype=torch.long, device=device), torch.tensor(targets, dtype=torch.long, device=device)

def eval_loss(model, rows, tokenizer, block_size):
    model.eval()
    losses = []
    with torch.no_grad():
        for start in range(0, len(rows), 8):
            x, y = build_batch(rows[start:start+8], tokenizer, block_size, DEVICE)
            _, loss = model(x, y)
            if loss is not None and torch.isfinite(loss):
                losses.append(float(loss.item()))
    if not losses:
        raise RuntimeError("Evaluation produced no finite losses.")
    return sum(losses) / len(losses)

def run_one_job():
    job_id = None
    try:
        with tempfile.TemporaryDirectory(prefix="tfai-colab-") as temp:
            root = Path(temp)
            repo_dir = root / "repo"
            subprocess.run(["git", "clone", "--depth", "1", "--branch", BRANCH,
                            f"https://github.com/{REPO}.git", str(repo_dir)], check=True)
            commit = subprocess.check_output(["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True).strip()
            import sys
            sys.path.insert(0, str(repo_dir / "backend"))
            from model.transformer import TanzaniaFoundationAI
            config = json.loads((repo_dir / "backend/model/config.json").read_text())
            tokenizer = Tokenizer.from_file(str(repo_dir / "backend/model/tokenizer.json"))
            if tokenizer.get_vocab_size() != int(config["vocab_size"]):
                raise RuntimeError("Tokenizer/config vocabulary mismatch.")
            if int(config["block_size"]) != 512 or int(config["vocab_size"]) != 16000:
                raise RuntimeError("Unexpected base model architecture; refusing incompatible SFT.")
    
            job_payload = api("POST", "/api/admin/worker/claim")
            job = job_payload.get("job")
            if not job:
                print("No queued TFAI SFT job.")
                return False
            job_id = int(job["id"])
            records, counts = validate_records(job_payload.get("training_records", []))
            train_rows, val_rows = split_by_language(records)
            model = TanzaniaFoundationAI(config).to(DEVICE)
            s3 = make_s3()
            base_path = root / "base_model.pt"
            s3.download_file(BUCKET, BASE_KEY, str(base_path))
            state = torch.load(base_path, map_location=DEVICE, weights_only=True)
            model.load_state_dict(state, strict=True)
            del state
            base_eval = eval_loss(model, val_rows, tokenizer, int(config["block_size"]))
    
            def status(progress, message, state="running", manifest=None):
                body = {"status": state, "progress": progress, "message": message}
                if manifest is not None:
                    body["artifact_manifest"] = manifest
                api("POST", f"/api/admin/worker/jobs/{job_id}/status", json=body)
    
            status(5, f"Validated {len(records)} approved examples across 7 languages; base eval started.")
            optimizer = torch.optim.AdamW(model.parameters(), lr=float(os.getenv("TFAI_SFT_LR", "0.00001")), weight_decay=0.01)
            steps = int(os.getenv("TFAI_SFT_STEPS", "300"))
            batch_size = int(os.getenv("TFAI_SFT_BATCH_SIZE", "4"))
            model.train()
            for step in range(1, steps + 1):
                batch = random.sample(train_rows, min(batch_size, len(train_rows)))
                x, y = build_batch(batch, tokenizer, int(config["block_size"]), DEVICE)
                optimizer.zero_grad(set_to_none=True)
                _, loss = model(x, y)
                if loss is None or not torch.isfinite(loss):
                    raise RuntimeError(f"Non-finite SFT loss at step {step}.")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()
                if step == 1 or step % 10 == 0:
                    status(min(85, 5 + int(80 * step / steps)), f"SFT step {step}/{steps}; loss={loss.item():.5f}")
            candidate_eval = eval_loss(model, val_rows, tokenizer, int(config["block_size"]))
            candidate_path = root / "candidate.pt"
            torch.save({k: v.detach().cpu() for k, v in model.state_dict().items()}, candidate_path)
            digest = sha256_file(candidate_path)
            version = f"tfai-sft-job-{job_id}-{commit[:8]}"
            upload = api("POST", "/api/admin/worker/candidates/upload-url",
                         json={"version": version, "sha256": digest})
            with open(candidate_path, "rb") as stream:
                put = requests.put(upload["upload_url"], data=stream,
                    headers={"Content-Type": "application/octet-stream", "x-amz-meta-sha256": digest}, timeout=900)
            put.raise_for_status()
            manifest = {
                "base_model_version": job.get("base_model_version", "unknown"),
                "candidate_model_version": version,
                "evaluation_dataset_id": f"job-{job_id}-deterministic-language-stratified-holdout",
                "metrics": {"eval_loss": candidate_eval, "base_eval_loss": base_eval,
                            "language_coverage": len([k for k,v in counts.items() if v >= 2]),
                            "train_records": len(train_rows), "validation_records": len(val_rows),
                            "training_steps": steps, "device": DEVICE},
                "languages": sorted(counts.keys()), "artifact_sha256": digest,
                "candidate_sha256": digest, "code_commit": commit,
                "dataset_counts": counts, "evaluation_split_seed": SEED,
                "architecture": config
            }
            candidate = api("POST", "/api/admin/worker/candidates", json={
                "version": version, "object_key": upload["object_key"], "sha256": digest,
                "job_id": job_id, "manifest": manifest
            })
            status(100, f"Candidate registered with status {candidate['status']}; base eval={base_eval:.5f}, candidate eval={candidate_eval:.5f}.",
                   "completed", {"candidate_id": candidate["id"], **manifest})
            print(json.dumps({"job_id": job_id, "candidate": candidate, "manifest": manifest}, indent=2))
            return True
    except Exception as error:
        if job_id is not None:
            try:
                api("POST", f"/api/admin/worker/jobs/{job_id}/status",
                    json={"status": "failed", "progress": 0,
                          "message": f"SFT worker failed: {type(error).__name__}"})
            except Exception:
                pass
        raise

if __name__ == "__main__":
    run_one_job()
