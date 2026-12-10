# TFAI Instruction Fine-Tuning V3

This is a separate, reproducible SFT pipeline. It does **not** alter the Render
model or overwrite the V2 checkpoint.

## Important data gate

Only records whose \`review_status\` (or \`status\`) is explicitly one of
\`approved\`, \`human_approved\`, or \`native_reviewed_approved\` **and** whose
\`quality_review.language_review\` is \`native_speaker_reviewed\`,
\`native_reviewed\`, or \`verified_by_native_speaker\` with a non-empty reviewer
identity are used. Generic \`initial_manual_review\` does not pass this gate.
Records marked pending, missing approval metadata, or missing native-speaker
review are excluded. The 28 multilingual batch examples previously prepared
for TFAI remain pending native-speaker review and must not be treated as verified.
The four pilot examples currently marked \`approved\` have only
\`initial_manual_review\` and therefore do **not** pass the stricter native-language gate yet.

The trainer requires at least 32 approved records by default. The
\`--allow-small-dataset\` switch is only for a pipeline smoke test; a model
trained on four pilot examples is expected to overfit and is not a release
candidate.

## Files and inputs

- Base architecture: \`backend/model/transformer.py\`
- Matching config/tokenizer: \`backend/model/config.json\`,
  \`backend/model/tokenizer.json\`
- Base weights: the V2 **raw state dict** or checkpoint bundle containing
  \`model\` / \`state_dict\`. Verify that it is the exact V2 checkpoint used for
  the reported baseline; do not point to a random/old checkpoint.
- Dataset: approved instruction JSONL file or directory, with
  \`messages: [{ "role": "user"|"assistant", "content": "..." }]\`.
- Candidate output: \`models/sft_v3/\` (separate from Render's
  \`backend/model/tfai_weights.pt\`).

The script formats prompts with the same dialogue formatter used by the API,
trains on assistant response tokens only, and splits whole records before
expanding multi-turn examples to avoid conversation leakage.

## Colab steps

Mount Google Drive, clone/pull this branch, and point paths to the actual Drive
dataset and V2 checkpoint. Example:

\`\`\`bash
git clone https://github.com/denismligo10-star/tanzania-foundation-ai.git
cd tanzania-foundation-ai
git checkout feature/tfai-instruction-sft-v3
pip install -r backend/requirements.txt
\`\`\`

If the dataset is in Drive, use its full path. Do not assume the file is in the
repository. Confirm the approved count first:

\`\`\`bash
python - <<'PY'
import json, pathlib
p = pathlib.Path("/content/drive/MyDrive/Tanzania-Foundation-AI/data/instruction/merged_v2/tfai_instruction_v2.jsonl")
rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
from collections import Counter
print("records:", len(rows))
print("statuses:", Counter(r.get("review_status", r.get("status", "MISSING")) for r in rows))
PY
\`\`\`

After native-speaker review has updated statuses and the approved dataset has
at least 32 unique records:

\`\`\`bash
python training/sft_v3.py \
  --dataset /content/drive/MyDrive/Tanzania-Foundation-AI/data/instruction/approved_v3 \
  --base-checkpoint /content/drive/MyDrive/Tanzania-Foundation-AI/models/final/tfai_weights.pt \
  --config backend/model/config.json \
  --tokenizer backend/model/tokenizer.json \
  --output-dir /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3 \
  --epochs 4 --batch-size 4 --learning-rate 1e-5
\`\`\`

Use the actual verified V2 checkpoint path. If the checkpoint is a bundle,
the trainer extracts its \`model\` entry. It checks state-dict compatibility
strictly and writes a new best checkpoint plus \`training_report.json\`.

## Evaluation

Create a **separate** held-out test file/directory containing approved,
human-reviewed examples that were not used for training or validation. Do not
evaluate on the training set and call that generalization.

\`\`\`bash
python training/evaluate_sft_v3.py \
  --dataset /content/drive/MyDrive/Tanzania-Foundation-AI/data/instruction/test_v3 \
  --base-checkpoint /content/drive/MyDrive/Tanzania-Foundation-AI/models/final/tfai_weights.pt \
  --candidate-checkpoint /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3/tfai_sft_v3_best.pt \
  --config backend/model/config.json \
  --tokenizer backend/model/tokenizer.json \
  --output /content/drive/MyDrive/Tanzania-Foundation-AI/models/sft_v3/evaluation.json
\`\`\`

The report compares base and candidate outputs using token F1, exact match,
empty-response rate, repetition ratio, task/language breakdowns, and per-item
predictions. These are lexical screening metrics, not proof of factual
correctness. Native speakers should blind-review answers for correctness,
fluency, relevance, and instruction-following.

## Release gate

Do not deploy the candidate unless:
1. strict checkpoint loading succeeds with the production config/tokenizer;
2. the held-out set is independent and large enough to cover all target tasks
   and languages;
3. human review confirms no regression in factuality, language quality, or
   safety;
4. the candidate beats the base on the agreed evaluation suite without
   unacceptable regressions in any language;
5. inference smoke tests pass on the actual Render runtime.

No script in this folder changes Render settings or replaces production weights.
