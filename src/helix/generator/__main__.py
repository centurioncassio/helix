"""`python -m helix.generator`: download Olist (checksummed) and write the demo NF-e batch."""

import argparse
from pathlib import Path

from helix.generator.batch import DEFAULT_COUNT, DEFAULT_SEED, generate_batch, write_batch
from helix.generator.olist import DEFAULT_ZIP, download_olist, load_supplier_orders


def main() -> None:
    parser = argparse.ArgumentParser(prog="helix.generator")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--count", type=int, default=DEFAULT_COUNT)
    parser.add_argument("--out", type=Path, default=Path("data/demo"))
    parser.add_argument("--zip", type=Path, default=DEFAULT_ZIP)
    args = parser.parse_args()
    orders = load_supplier_orders(download_olist(args.zip))
    files = generate_batch(orders, args.seed, args.count)
    write_batch(files, args.out)
    print(f"{len(files)} files written to {args.out}")


if __name__ == "__main__":
    main()
