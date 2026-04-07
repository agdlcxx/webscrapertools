site_name: StrongLifts
site_root: stronglifts.com

output:
  format: markdown
  folder: corpus_md
  copy_images: true
  merge_to_single_file: false

include:
  exact: []
  prefixes: []

exclude:
  exact: []
  prefixes: []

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