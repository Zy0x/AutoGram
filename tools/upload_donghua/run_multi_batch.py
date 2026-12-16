#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AutoGram Multi-Batch Runner
Menjalankan pengunggahan berulang sebanyak N batch berturut-turut (misal 3 batch x 500 = 1.500 media).
Setiap batch dieksekusi dalam subproses bersih terisolasi.
"""

import sys
import time
import argparse
import subprocess
from pathlib import Path

def main():
    repo_root = Path(__file__).resolve().parent.parent.parent
    uploader_py = repo_root / "tools" / "upload_donghua" / "upload_donghua.py"

    parser = argparse.ArgumentParser(description="AutoGram Multi-Batch Upload Runner")
    parser.add_argument("batches", nargs="?", type=int, default=3, help="Jumlah batch (default: 3)")
    parser.add_argument("limit", nargs="?", type=int, default=500, help="Limit media per batch (default: 500)")
    parser.add_argument("topic", nargs="?", type=int, default=None, help="Topic ID opsional")
    parser.add_argument("source", nargs="?", default="", help="Folder source opsional")
    parser.add_argument("--preset", default="", help="Preset kategori Gudang (mis. donghua3d)")
    parser.add_argument("--target-kind", default="channel", choices=["channel", "topic"], help="Target channel atau topic")
    parser.add_argument("--chat", type=int, default=None, help="Target Chat/Channel ID eksplisit")
    args = parser.parse_args()

    total_batches = args.batches
    batch_limit = args.limit

    print("=" * 80)
    print(f" AUTOGRAM MULTI-BATCH RUNNER: {total_batches} BATCH x {batch_limit} MEDIA (TOTAL: {total_batches * batch_limit})")
    if args.preset:
        print(f" Preset       : {args.preset} ({args.target_kind})")
    if args.chat is not None:
        print(f" Target Chat  : {args.chat}")
    if args.topic is not None:
        print(f" Target Topik : ID {args.topic}")
    if args.source:
        print(f" Source Folder: {args.source}")
    print("=" * 80 + "\n")

    start_all = time.time()
    for batch_num in range(1, total_batches + 1):
        print(f"\n{'#' * 80}")
        print(f"# MEMULAI BATCH {batch_num}/{total_batches} ({batch_limit} MEDIA)")
        print(f"{'#' * 80}\n")

        cmd = [
            sys.executable,
            "-u",
            str(uploader_py),
            "--limit", str(batch_limit),
            "--target-kind", args.target_kind,
        ]
        if args.preset:
            cmd.extend(["--preset", args.preset])
        if args.chat is not None:
            cmd.extend(["--chat", str(args.chat)])
        if args.topic is not None:
            cmd.extend(["--topic", str(args.topic)])
        if args.source:
            cmd.extend(["--source", args.source])

        ret = subprocess.run(cmd)
        if ret.returncode != 0:
            print(f"\n[ERROR] Batch {batch_num} gagal dengan return code {ret.returncode}. Menghentikan batch berikutnya.")
            sys.exit(ret.returncode)

        print(f"\n✔ [BATCH {batch_num}/{total_batches} SUKSES]")
        if batch_num < total_batches:
            print("[COOLDOWN] Jeda 3 detik sebelum memulai batch berikutnya...")
            time.sleep(3)

    elapsed = time.time() - start_all
    print("\n" + "=" * 80)
    print(f" SELURUH {total_batches} BATCH (TOTAL {total_batches * batch_limit} MEDIA) SELESAI DALAM {int(elapsed // 60)}m {int(elapsed % 60)}s!")
    print("=" * 80 + "\n")

if __name__ == "__main__":
    main()
