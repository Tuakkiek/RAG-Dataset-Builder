"""Embed the frozen Dev/Test queries once using the shared embedding contract."""
from embed_all_datasets import main

if __name__=="__main__":
    main(queries=True)
