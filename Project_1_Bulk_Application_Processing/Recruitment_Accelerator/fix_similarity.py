"""Fix the broken content similarity block in resume_parser.py"""
import re

fpath = "modules/resume_parser.py"
with open(fpath, encoding="utf-8") as f:
    content = f.read()

# The broken block starts at the comment and ends before step 11
BAD_MARKER_START = "                # 10. Optional Resume Content Similarity Check\n"
BAD_MARKER_END = "                # 11. Mark successful extraction; register hash now (only valid files dedup)\n"

start_idx = content.find(BAD_MARKER_START)
end_idx = content.find(BAD_MARKER_END)

if start_idx == -1:
    print("ERROR: start marker not found")
    exit(1)
if end_idx == -1:
    print("ERROR: end marker not found")
    exit(1)

good_block = (
    "                # 10. Optional Resume Content Similarity Check\n"
    "                # Requires >=20 shared unique words to prevent false positives\n"
    "                # from template-similar resumes (same scaffold structure).\n"
    "                if raw_text and len(raw_text) > 150:\n"
    "                    for prev_fname, prev_text in seen_texts_in_batch.items():\n"
    "                        # Fast token-level overlap comparison (4+ character words only)\n"
    "                        w1 = set(re.findall(r\"\\b[a-zA-Z]{4,}\\b\", raw_text.lower()))\n"
    "                        w2 = set(re.findall(r\"\\b[a-zA-Z]{4,}\\b\", prev_text.lower()))\n"
    "                        shared = w1 & w2\n"
    "                        if w1 and w2 and len(shared) >= 20:\n"
    "                            jaccard = len(shared) / len(w1 | w2)\n"
    "                            if jaccard >= 0.90:\n"
    "                                item_res[\"needs_review\"] = True\n"
    "                                item_res[\"status\"] = \"NEEDS_REVIEW\"\n"
    "                                item_res[\"duplicate_reason\"] = (\n"
    "                                    f\"High resume text similarity ({jaccard*100:.1f}%) with '{prev_fname}' in this batch. \"\n"
    "                                    f\"Review recommended.\"\n"
    "                                )\n"
    "                                item_res[\"error_message\"] = item_res[\"duplicate_reason\"]\n"
    "                                needs_review_count += 1\n"
    "                                skipped_count += 1\n"
    "                                break\n"
    "                    if item_res.get(\"needs_review\"):\n"
    "                        results.append(item_res)\n"
    "                        continue\n"
    "                    seen_texts_in_batch[fname] = raw_text\n"
    "\n"
)

new_content = content[:start_idx] + good_block + content[end_idx:]
with open(fpath, "w", encoding="utf-8") as f:
    f.write(new_content)

print("Fix applied successfully!")

# Verify syntax
import ast
ast.parse(new_content)
print("Syntax OK!")
