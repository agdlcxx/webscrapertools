You are generating a configuration file for a website corpus extractor.

## OBJECTIVE
Create a valid `extract_config.yaml` based on the provided list of HTML pages.

---

## CONFIG SCHEMA (STRICT — DO NOT MODIFY STRUCTURE)

site_name: string  
site_root: string  

output:
  format: markdown
  folder: corpus_md
  copy_images: true
  merge_to_single_file: false

include:
  exact: list of specific html file paths
  prefixes: list of directory prefixes

exclude:
  exact: list of specific html file paths
  prefixes: list of directory prefixes

extract:
  remove_selectors:
    - script
    - style
    - nav
    - footer
    - form
  keep_tables: true
  keep_images: true
  html_fallback_for_complex_tables: true

---

## RULES

1. Use the schema EXACTLY as defined above.
2. Do NOT add new fields.
3. Do NOT rename keys.
4. `include.exact` should usually contain the homepage.
5. `include.prefixes` should group logical content sections.
6. `exclude.prefixes` should remove:
   - system folders (wp-content, wp-json, etc.)
   - feeds, comments
   - Tier 3 / low-value content (e.g. spreadsheets unless specified)
7. Prefer PREFIXES over listing many individual files.
8. Keep config minimal and clean.

---

## OUTPUT FORMAT

Return:
1. ONE YAML code block (no extra text inside)
2. Then a short explanation
3. Then optional suggestions for refinement

---

## USER INTENT

Include:
- Tier 1 and Tier 2 content

Exclude:
- Tier 3 content unless clearly valuable

---

## INPUT (WEBPAGES OUTPUT)

[paste webpages output here]