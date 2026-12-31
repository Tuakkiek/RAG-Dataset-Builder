# Large dataset files

The 56 paths in [release_assets_manifest.json](release_assets_manifest.json) are stored as 39 unique files split into 275 assets in the [dataset-2026-12-31 GitHub release](https://github.com/Tuakkiek/RAG-Dataset-Builder/releases/tag/dataset-2026-12-31). GitHub LFS rejected their upload because the repository exceeded its LFS budget.

After cloning the repository, restore the files with:

```sh
python scripts/restore_release_assets.py
```

On Windows, `py scripts/restore_release_assets.py` also works. The script checks each part's SHA-256 hash, then checks the complete file's size and hash. To check files already present without downloading, add `--verify-only`.
