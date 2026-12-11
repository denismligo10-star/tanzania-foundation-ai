#!/usr/bin/env python3
"""Strict, non-generative importer for human/native-reviewed TFAI SFT records.

This importer never creates examples or approvals. It accepts only records that
already contain an explicit approval, reviewer, native-language attestation,
evidence reference, and source provenance. Rejected records are reported only.
"""
from __future__ import annotations
import argparse, hashlib, json
from collections import Counter
from pathlib import Path

LANGUAGES = ("swa", "eng", "hau", "yor", "ibo", "amh", "zul")
TARGET_PER_LANGUAGE = 2000

def read_jsonl(path: Path):
    files = sorted(path.rglob("*.jsonl")) if path.is_dir() else [path]
    for file in files:
        with file.open(encoding="utf-8") as stream:
            for line_no, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"{file}:{line_no}: expected JSON object")
                yield row, f"{file}:{line_no}"

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

def validate(row):
    reasons=[]
    rid=str(row.get("id") or "").strip()
    task=str(row.get("task") or "").strip()
    msgs=row.get("messages")
    langs=row.get("languages")
    if not rid: reasons.append("missing_id")
    if not task: reasons.append("missing_task")
    if not isinstance(langs,list) or len(langs)!=1 or langs[0] not in LANGUAGES:
        reasons.append("language_must_be_one_supported_language")
        lang=None
    else: lang=langs[0]
    if not isinstance(msgs,list) or len(msgs)<2:
        reasons.append("missing_conversation_messages")
    else:
        roles=[m.get("role") for m in msgs if isinstance(m,dict)]
        if "user" not in roles or "assistant" not in roles:
            reasons.append("requires_user_and_assistant_turns")
        if any(not isinstance(m,dict) or not str(m.get("content","")).strip() for m in msgs):
            reasons.append("empty_or_malformed_message")
    status=str(row.get("review_status","")).casefold()
    if status not in {"approved","human_approved","native_reviewed_approved"}:
        reasons.append("not_explicitly_approved")
    quality=row.get("quality_review")
    if not isinstance(quality,dict):
        reasons.append("missing_quality_review")
    else:
        if str(quality.get("language_review","")).casefold() not in {
            "native_speaker_reviewed","native_reviewed","verified_by_native_speaker"
        }: reasons.append("missing_native_language_review")
        if not str(quality.get("reviewer","")).strip(): reasons.append("missing_quality_reviewer")
    att=row.get("native_attestation")
    if not isinstance(att,dict):
        reasons.append("missing_native_attestation")
    else:
        if str(att.get("decision","")).casefold() not in {"approve","approved","pass"}:
            reasons.append("native_attestation_not_approved")
        if not str(att.get("reviewer","")).strip(): reasons.append("missing_native_reviewer")
        if not str(att.get("reviewer_role","")).strip(): reasons.append("missing_native_reviewer_role")
        if not str(att.get("reviewed_at","")).strip(): reasons.append("missing_native_review_timestamp")
        reviewed=att.get("languages_reviewed")
        if not isinstance(reviewed,list) or lang not in reviewed:
            reasons.append("native_attestation_language_mismatch")
        if not str(att.get("evidence_reference","")).strip():
            reasons.append("missing_native_review_evidence")
    prov=row.get("provenance")
    if not isinstance(prov,dict):
        reasons.append("missing_provenance")
    else:
        if not str(prov.get("source_file","")).strip(): reasons.append("missing_source_file")
        if prov.get("source_line") is None: reasons.append("missing_source_line")
        if not str(prov.get("source_type","")).strip(): reasons.append("missing_source_type")
    return lang, reasons

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--input",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    ap.add_argument("--report",type=Path,required=True)
    ap.add_argument("--target-per-language",type=int,default=TARGET_PER_LANGUAGE)
    args=ap.parse_args()
    accepted=[]; rejected=[]; seen_ids=set(); seen_content=set(); counts=Counter()
    for row,where in read_jsonl(args.input):
        lang,reasons=validate(row)
        rid=str(row.get("id") or "")
        content_hash=digest({"task":row.get("task"),"languages":row.get("languages"),"messages":row.get("messages")})
        if rid and rid in seen_ids: reasons.append("duplicate_id")
        if content_hash in seen_content: reasons.append("duplicate_exact_instruction")
        if rid: seen_ids.add(rid)
        seen_content.add(content_hash)
        if reasons:
            rejected.append({"source":where,"id":rid,"language":lang,"reasons":sorted(set(reasons))})
        else:
            accepted.append(row); counts[lang]+=1
    quota={lang:counts[lang] for lang in LANGUAGES}
    target_met=all(counts[l]>=args.target_per_language for l in LANGUAGES)
    args.report.parent.mkdir(parents=True,exist_ok=True)
    report={"status":"READY_FOR_SFT_PREFLIGHT" if target_met else "BLOCKED_INSUFFICIENT_APPROVED_DATA",
            "input_records":len(accepted)+len(rejected),"accepted_unique_native_approved":len(accepted),
            "rejected_records":len(rejected),"per_language_approved":quota,
            "target_per_language":args.target_per_language,"target_total":args.target_per_language*len(LANGUAGES),
            "target_met":target_met,"training_started":False,"approvals_created":False,
            "rejection_reasons":dict(Counter(reason for item in rejected for reason in item["reasons"])),
            "rejected_sample":rejected[:200]}
    if target_met:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        with args.output.open("w",encoding="utf-8") as out:
            for row in accepted: out.write(json.dumps(row,ensure_ascii=False)+"\n")
        report["output_file"]=str(args.output)
    else:
        report["output_written"]=False
    args.report.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if target_met else 2

if __name__=="__main__":
    raise SystemExit(main())
