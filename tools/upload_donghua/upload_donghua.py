#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
=============================================================================
 AutoGram Dedicated Smart Media Uploader - Multi-Account Pool Edition
=============================================================================
 Target Destination : 'U8542241823/D-1003214112048/T8' (Topik: Donghua NSFW)
 Source Directory   : 'E:\Data\Upload\Dong'
 Batch Limit        : 500 media per execution
 Engine             : Local Telethon MTProto (Zero AI Token, 100% Local)
 Multi-Account Pool : Round-Robin Load Balancing + Instant Anti-FloodWait Failover
 Invariants         :
   1. Multi-Account active pooling: alternating uploads between accounts
   2. Instant failover on FloodWait: no pauses, switches account immediately
   3. Verified deletion immediately upon 100% confirmed Telegram upload
   4. Failed uploads remain untouched in the source folder
   5. Intelligent crash/restart recovery (Zero duplicate uploads)
   6. Live interactive progress & speed telemetry
   7. AutoGram settings parity: Album 10 items, Silent, Single caption collage
=============================================================================
"""

import os
import sys
import time
import json
import sqlite3
import hashlib
import struct
import base64
import signal
import argparse
import asyncio
import ipaddress
import subprocess
import tempfile
import shutil
from pathlib import Path
from typing import List, Tuple, Dict, Any, Optional

# Enforce immediate line buffering so live progress is never swallowed by stdout buffers
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(line_buffering=True)
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(line_buffering=True)

try:
    from telethon import TelegramClient, functions, types, utils
    from telethon.sessions import StringSession
    from telethon.errors import FloodWaitError, SlowModeWaitError
except ImportError:
    print("\n[ERROR] Modul 'telethon' belum terpasang.")
    print("Silakan jalankan: pip install telethon\n")
    sys.exit(1)

# =============================================================================
# DEFAULT CONFIGURATION
# =============================================================================
DEFAULT_READY_ROOT = r"E:\Data\Upload\Ready"
DEFAULT_SOURCE_DIR = r"E:\Data\Upload\Ready\Donghua NSFW"
DEFAULT_TARGET_CHAT = -1003214112048  # #Gudang [TD]
DEFAULT_TOPIC_ID = 8                  # Donghua NSFW
DEFAULT_BATCH_LIMIT = 500             # 500 media per run
DEFAULT_ALBUM_SIZE = 10               # Telegram visual album limit
API_ID = 2040                         # Official Telegram Desktop API ID
API_HASH = "b18441a1ed607e10a39a6b584d3034f9"

# Fallback bawaan jika gudang_channels.json tidak tersedia
DEFAULT_CHANNELS_CONFIG: List[Dict[str, Any]] = [
    {"key": "3d_mmd",       "title": "#Gudang - 3D & MMD",       "folder": "3D & MMD",       "channel_id": -1005924655694, "topic_id": 0,     "topic_title": "",             "aliases": ["3d_mmd", "3d & mmd", "mmd"]},
    {"key": "anime_3d",     "title": "#Gudang - Anime 3D",       "folder": "Anime 3D",       "channel_id": -1006091206352, "topic_id": 0,     "topic_title": "",             "aliases": ["anime_3d", "anime 3d", "anime3d"]},
    {"key": "anime_hentai", "title": "#Gudang - Anime Hentai",   "folder": "Anime Hentai",   "channel_id": -1006073210938, "topic_id": 7,     "topic_title": "Anime Hentai", "aliases": ["anime_hentai", "anime hentai", "hanime"]},
    {"key": "anime_nsfw",   "title": "#Gudang - Anime NSFW",     "folder": "Anime NSFW",     "channel_id": -1005921641502, "topic_id": 9929,  "topic_title": "Anime NSFW",   "aliases": ["anime_nsfw", "anime nsfw"]},
    {"key": "av",           "title": "#Gudang - AV",             "folder": "AV",             "channel_id": -1002458136067, "topic_id": 0,     "topic_title": "",             "aliases": ["av"]},
    {"key": "cosplay",      "title": "#Gudang - Cosplay",        "folder": "Cosplay",        "channel_id": -1005952864778, "topic_id": 0,     "topic_title": "",             "aliases": ["cosplay"]},
    {"key": "donghua3d",    "title": "#Gudang - Donghua 3D",     "folder": "Donghua 3D",     "channel_id": -1005796376889, "topic_id": 5,     "topic_title": "Donghua 3D",   "aliases": ["donghua3d", "donghua 3d", "donghua_3d"]},
    {"key": "donghua_nsfw", "title": "#Gudang - Donghua NSFW",   "folder": "Donghua NSFW",   "channel_id": -1005663347180, "topic_id": 8,     "topic_title": "Donghua NSFW", "aliases": ["donghua_nsfw", "donghua nsfw", "dong"]},
    {"key": "random",       "title": "#Gudang - Random",         "folder": "Random",         "channel_id": -1005639709810, "topic_id": 1,     "topic_title": "General",      "aliases": ["random", "general"]},
    {"key": "nsfw_pict",    "title": "#Gudang - NSFW Pict",      "folder": "NSFW Pict",      "channel_id": -1005802138718, "topic_id": 15415, "topic_title": "NSFW Pict",    "aliases": ["nsfw_pict", "nsfw pict"]},
    {"key": "nsfw_video",   "title": "#Gudang - NSFW Video",     "folder": "NSFW Video",     "channel_id": -1005795269861, "topic_id": 0,     "topic_title": "",             "aliases": ["nsfw_video", "nsfw video"]},
    {"key": "twitter",      "title": "#Gudang - Twitter",        "folder": "Twitter",        "channel_id": -1005840712842, "topic_id": 4,     "topic_title": "Twitter",      "aliases": ["twitter"]},
    {"key": "vam_3d",       "title": "#Gudang - VAM 3D",         "folder": "VAM 3D",         "channel_id": -1005754406384, "topic_id": 9,     "topic_title": "VAM 3D",       "aliases": ["vam_3d", "vam 3d", "vam3d"]},
]


def load_gudang_config(repo_root: Optional[Path] = None) -> Tuple[Path, List[Dict[str, Any]]]:
    cfg_path = Path(__file__).resolve().parent / "gudang_channels.json"
    if not cfg_path.exists() and repo_root:
        alt = repo_root / "tools" / "upload_donghua" / "gudang_channels.json"
        if alt.exists():
            cfg_path = alt
    if cfg_path.exists():
        try:
            raw = json.loads(cfg_path.read_text(encoding="utf-8"))
            ready_root = Path(raw.get("ready_root") or DEFAULT_READY_ROOT)
            items = raw.get("channels") or DEFAULT_CHANNELS_CONFIG
            return ready_root, items
        except Exception as e:
            print(f"{CLR_YELLOW}[WARN] Gagal membaca {cfg_path.name}: {e}. Menggunakan config bawaan.{CLR_RESET}")
    return Path(DEFAULT_READY_ROOT), list(DEFAULT_CHANNELS_CONFIG)


def build_presets_from_config(repo_root: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    ready_root, items = load_gudang_config(repo_root)
    presets: Dict[str, Dict[str, Any]] = {}
    for ch in items:
        raw_cid = ch.get("channel_id")
        presets[ch["key"]] = {
            "aliases": ch.get("aliases", []),
            "source_dir": str(ready_root / ch["folder"]),
            "folder": ch["folder"],
            "channel_id": int(raw_cid) if raw_cid is not None else None,
            "channel_title": ch["title"],
            "forum_chat_id": DEFAULT_TARGET_CHAT,
            "topic_id": int(ch.get("topic_id", 0)),
            "topic_title": ch.get("topic_title", ""),
        }
    return presets


GUDANG_PRESETS: Dict[str, Dict[str, Any]] = build_presets_from_config()

SUPPORTED_EXTENSIONS = (
    ".jpg", ".jpeg", ".png", ".webp", ".gif",
    ".mp4", ".mov", ".mkv", ".webm", ".avi",
    ".bmp", ".tiff", ".tif", ".heic", ".heif", ".avif"
)

# Format yang membutuhkan konversi (transcoding) otomatis agar album Telegram tidak gagal / pecah
IMAGE_TRANSCODE_EXTS = {".png", ".webp", ".gif", ".bmp", ".tiff", ".tif", ".heic", ".heif", ".avif"}
VIDEO_TRANSCODE_EXTS = {".mkv", ".webm", ".avi", ".mov", ".flv", ".wmv"}

# ANSI Color Codes
CLR_RESET   = "\033[0m"
CLR_BOLD    = "\033[1m"
CLR_RED     = "\033[91m"
CLR_GREEN   = "\033[92m"
CLR_YELLOW  = "\033[93m"
CLR_BLUE    = "\033[94m"
CLR_MAGENTA = "\033[95m"
CLR_CYAN    = "\033[96m"
CLR_WHITE   = "\033[97m"

# Global shutdown flag
g_shutdown_requested = False

def sigint_handler(signum, frame):
    global g_shutdown_requested
    if not g_shutdown_requested:
        print(f"\n{CLR_YELLOW}[WARN] Sinyal penghentian diterima (Ctrl+C). Menyelesaikan proses berjalan secara aman...{CLR_RESET}")
        g_shutdown_requested = True
    else:
        print(f"\n{CLR_RED}[WARN] Penghentian paksa.{CLR_RESET}")
        sys.exit(1)

signal.signal(signal.SIGINT, sigint_handler)


# =============================================================================
# MULTI-ACCOUNT POOL MANAGER
# =============================================================================
class TelegramAccount:
    def __init__(self, key: str, label: str, client: TelegramClient, entity: Any, user_id: int, username: str, target_chat: int):
        self.key = key
        self.label = label
        self.client = client
        self.entity = entity
        self.user_id = user_id
        self.username = username
        self.target_chat = target_chat
        self.flood_until = 0.0
        self.uploaded_albums = 0
        self.uploaded_files = 0

    async def ensure_connected(self):
        if not self.client.is_connected():
            try:
                await self.client.connect()
            except Exception:
                pass
        if not self.entity:
            try:
                self.entity = await self.client.get_entity(self.target_chat)
            except Exception:
                pass

    def is_available(self) -> bool:
        return time.time() >= self.flood_until

    def cooldown_remaining(self) -> int:
        return max(0, int(self.flood_until - time.time()))

    def display_name(self) -> str:
        u = f" (@{self.username})" if self.username else ""
        return f"{self.label}{u} [ID: {self.user_id}]"


class MultiAccountPool:
    def __init__(self, accounts: List[TelegramAccount], strategy: str = "round_robin"):
        self.accounts = accounts
        self.strategy = strategy
        self.current_index = 0

    def get_account_for_album(self) -> Tuple[Optional[TelegramAccount], int]:
        """
        Mengambil akun yang siap untuk mengirim album.
        Mendukung rotasi Round-Robin dan Failover seketika jika ada akun yang cooldown.
        Jika seluruh akun cooldown, mengembalikan (None, detik_menunggu_terpendek).
        """
        n = len(self.accounts)
        if n == 0:
            return None, 0

        # Cek ketersediaan akun dengan rotasi Round-Robin
        for offset in range(n):
            idx = (self.current_index + offset) % n
            acc = self.accounts[idx]
            if acc.is_available():
                if self.strategy == "round_robin":
                    self.current_index = (idx + 1) % n
                return acc, 0

        # Seluruh akun sedang dalam FloodWait, cari cooldown terpendek
        min_cooldown = min(acc.cooldown_remaining() for acc in self.accounts)
        return None, min_cooldown

    def get_failover_account(self, failed_account: TelegramAccount) -> Optional[TelegramAccount]:
        """
        Mencari akun cadangan lain yang siap ketika akun saat ini terkena error/floodwait.
        """
        for acc in self.accounts:
            if acc.key != failed_account.key and acc.is_available():
                return acc
        return None

    async def disconnect_all(self):
        for acc in self.accounts:
            try:
                await acc.client.disconnect()
            except Exception:
                pass


def grammers_to_string_session(json_path: Path) -> str:
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    dc_id = data["homeDc"]
    ip_str = data["ipv4"]
    port = data["port"]
    auth_key = bytes.fromhex(data["authKeyHex"].strip())
    ip_packed = ipaddress.ip_address(ip_str).packed
    packed = struct.pack(f">B{len(ip_packed)}sH256s", dc_id, ip_packed, port, auth_key)
    return "1" + base64.urlsafe_b64encode(packed).decode("ascii")


async def build_account_pool(repo_root: Path, target_chat: int, filter_accounts: Optional[List[str]] = None) -> MultiAccountPool:
    data_dir = Path(os.environ.get("AUTOGRAM_DATA_DIR", r"E:\Data\AutoGram-Data\prod"))
    candidates = [
        data_dir / "sessions",
        repo_root / "AutoGram App" / "worker" / "sessions",
        Path(r"F:\AutoGram\AutoGram App\worker\sessions"),
    ]
    sessions_dir = next((c for c in candidates if c.exists()), candidates[0])

    # Cari seluruh session *.grammers.json
    all_session_files = list(sessions_dir.glob("*.grammers.json"))
    if not all_session_files:
        raise FileNotFoundError(f"Tidak ada file sesi .grammers.json ditemukan di {sessions_dir}")

    # Prioritaskan session_1785668521 dan tg_62881012533172 (sesuai pool aktif AutoGram)
    known_preferred = ["session_1785668521", "tg_62881012533172"]
    def sort_key(p: Path):
        base = p.name.replace(".grammers.json", "")
        if base in known_preferred:
            return (0, known_preferred.index(base))
        return (1, base)

    all_session_files.sort(key=sort_key)

    seen_auth_keys = set()
    accounts: List[TelegramAccount] = []

    print(f"{CLR_BLUE}[AUTH POOL]{CLR_RESET} Memeriksa dan menginisialisasi pool akun Telegram...")

    for sf in all_session_files:
        acc_key = sf.name.replace(".grammers.json", "")
        if filter_accounts and acc_key not in filter_accounts and sf.stem not in filter_accounts:
            continue

        try:
            with open(sf, "r", encoding="utf-8") as f:
                raw = json.load(f)
            auth_hex = raw.get("authKeyHex", "").strip()
            if not auth_hex or auth_hex in seen_auth_keys:
                continue
            seen_auth_keys.add(auth_hex)

            sess_str = grammers_to_string_session(sf)
            client = TelegramClient(StringSession(sess_str), API_ID, API_HASH)
            await client.connect()

            if not await client.is_user_authorized():
                # Lewati sesi expired
                await client.disconnect()
                continue

            me = await client.get_me()
            try:
                target_entity = await client.get_entity(target_chat)
            except Exception as ent_err:
                print(f"  {CLR_YELLOW}[WARN]{CLR_RESET} Akun {me.first_name} tidak dapat mengakses chat {target_chat}: {ent_err}")
                await client.disconnect()
                continue

            acc = TelegramAccount(
                key=acc_key,
                label=me.first_name or acc_key,
                client=client,
                entity=target_entity,
                user_id=me.id,
                username=me.username or "",
                target_chat=target_chat
            )
            accounts.append(acc)
            print(f"  ✔ {CLR_GREEN}[TERHUBUNG]{CLR_RESET} Akun #{len(accounts)}: {CLR_BOLD}{acc.display_name()}{CLR_RESET} (Key: {acc_key})")

        except Exception as e:
            print(f"  ✖ {CLR_RED}[GAGAL]{CLR_RESET} Sesi {sf.name}: {e}")

    if not accounts:
        raise RuntimeError("Gagal menginisialisasi akun Telegram apapun dari sesi yang tersedia!")

    print(f"\n{CLR_GREEN}[POOL SIAP]{CLR_RESET} Berhasil mengaktifkan {CLR_BOLD}{len(accounts)}{CLR_RESET} akun untuk rotasi multi-account.")
    return MultiAccountPool(accounts, strategy="round_robin")


# =============================================================================
# LOCAL LEDGER & DATABASE SYNC
# =============================================================================
class UploadLedger:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        self.conn.execute("PRAGMA journal_mode = WAL;")
        self.conn.execute("PRAGMA synchronous = NORMAL;")
        self._init_schema()

    def _init_schema(self):
        with self.conn:
            self.conn.execute("""
                CREATE TABLE IF NOT EXISTS upload_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL UNIQUE,
                    file_size INTEGER NOT NULL,
                    sha256 TEXT,
                    telegram_message_id INTEGER NOT NULL,
                    chat_id TEXT NOT NULL,
                    topic_id INTEGER NOT NULL,
                    account_name TEXT,
                    uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_fn ON upload_ledger(filename);")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_ledger_chat_topic ON upload_ledger(chat_id, topic_id);")
            cols = [col[1] for col in self.conn.execute("PRAGMA table_info(upload_ledger)").fetchall()]
            if "account_name" not in cols:
                self.conn.execute("ALTER TABLE upload_ledger ADD COLUMN account_name TEXT;")

    def is_already_uploaded(self, filename: str, file_size: int, chat_id: Optional[int] = None, topic_id: Optional[int] = None) -> Optional[int]:
        cursor = self.conn.cursor()
        if chat_id is not None and topic_id is not None:
            cursor.execute("SELECT telegram_message_id FROM upload_ledger WHERE filename = ? AND file_size = ? AND chat_id = ? AND topic_id = ?", (filename, file_size, str(chat_id), topic_id))
        else:
            cursor.execute("SELECT telegram_message_id FROM upload_ledger WHERE filename = ? AND file_size = ?", (filename, file_size))
        row = cursor.fetchone()
        return row[0] if row else None

    def record_success(self, filename: str, file_size: int, sha256_hash: str, msg_id: int, chat_id: int, topic_id: int, account_name: str):
        with self.conn:
            self.conn.execute("""
                INSERT OR REPLACE INTO upload_ledger
                (filename, file_size, sha256, telegram_message_id, chat_id, topic_id, account_name, uploaded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (filename, file_size, sha256_hash, msg_id, str(chat_id), topic_id, account_name))

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


def resolve_tools_ledger_dir(repo_root: Path) -> Path:
    env_dir = os.environ.get("AUTOGRAM_TOOLS_LEDGER_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p
    ext_root = Path(r"E:\Data\AutoGram-Data")
    if ext_root.exists():
        p = ext_root / "tools-ledger"
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = repo_root / "tools" / "upload_donghua"
    p.mkdir(parents=True, exist_ok=True)
    return p


def load_channel_registry(repo_root: Path) -> Dict[str, Any]:
    candidates = [
        resolve_tools_ledger_dir(repo_root) / "channel_registry.json",
        repo_root / "tools" / "upload_donghua" / "channel_registry.json",
    ]
    for p in candidates:
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {"channels": {}}


def match_preset_by_name_or_source(preset_arg: str, source_arg: str) -> Optional[Tuple[str, Dict[str, Any]]]:
    # Prioritas #1: nama folder persis sama dengan nama channel (#Gudang - ...) -> kunci pasti anti salah
    if source_arg:
        folder_norm = Path(source_arg).name.strip().lower()
        for pk, cfg in GUDANG_PRESETS.items():
            if folder_norm == cfg["channel_title"].lower() or folder_norm == cfg.get("folder", "").lower():
                return pk, cfg
    if preset_arg:
        key_norm = preset_arg.strip().lower()
        for pk, cfg in GUDANG_PRESETS.items():
            if key_norm == pk or key_norm == cfg["channel_title"].lower() or key_norm in cfg["aliases"]:
                return pk, cfg
    if source_arg:
        folder_norm = Path(source_arg).name.strip().lower()
        for pk, cfg in GUDANG_PRESETS.items():
            if folder_norm == pk or folder_norm in cfg["aliases"] or folder_norm == Path(cfg["source_dir"]).name.lower():
                return pk, cfg
    return None


def ensure_ready_channel_folders(repo_root: Optional[Path] = None) -> List[Tuple[Dict[str, Any], Path, int]]:
    ready_root, items = load_gudang_config(repo_root)
    ready_root.mkdir(parents=True, exist_ok=True)
    summary: List[Tuple[Dict[str, Any], Path, int]] = []
    for ch in items:
        folder_path = ready_root / ch["folder"]
        folder_path.mkdir(parents=True, exist_ok=True)
        cnt = len([
            f for f in os.listdir(folder_path)
            if (folder_path / f).is_file() and f.lower().endswith(SUPPORTED_EXTENSIONS)
        ])
        summary.append((ch, folder_path, cnt))
    return summary


def print_channels_table(repo_root: Optional[Path] = None):
    summary = ensure_ready_channel_folders(repo_root)
    ready_root, _ = load_gudang_config(repo_root)
    print(f"\n{CLR_BOLD}{CLR_CYAN}========================================================================================================{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_WHITE} CONFIG CHANNEL UTAMA <-> FOLDER '{ready_root}'{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_CYAN}========================================================================================================{CLR_RESET}")
    print(f" {'No':<3} | {'Folder Ready':<16} | {'Channel Utama Telegram':<24} | {'Channel ID':<15} | {'Media Siap':<10} | {'Key'}")
    print(f" {'-'*3} | {'-'*16} | {'-'*24} | {'-'*15} | {'-'*10} | {'-'*12}")
    for idx, (ch, _, cnt) in enumerate(summary, start=1):
        cnt_plain = f"{cnt:>5} file"
        cnt_str = f"{CLR_GREEN}{cnt_plain}{CLR_RESET}" if cnt > 0 else cnt_plain
        cid_str = str(ch['channel_id']) if ch.get('channel_id') is not None else "PENDING_CREATE"
        print(f" {idx:<3} | {CLR_BOLD}{ch['folder']:<16}{CLR_RESET} | {ch['title']:<24} | {cid_str:<15} | {cnt_str} | {ch['key']}")
    print(f"{CLR_BOLD}{CLR_CYAN}========================================================================================================{CLR_RESET}\n")


def prompt_select_channel(repo_root: Optional[Path] = None) -> Dict[str, Any]:
    summary = ensure_ready_channel_folders(repo_root)
    print_channels_table(repo_root)
    while True:
        try:
            choice = input(f"{CLR_WHITE}Pilih Channel target (Nomor 1-{len(summary)} / Key / Nama): {CLR_RESET}").strip()
            if not choice:
                continue
            if choice.isdigit():
                val = int(choice)
                if 1 <= val <= len(summary):
                    sel = summary[val - 1][0]
                    if sel.get("channel_id") is None:
                        print(f"{CLR_YELLOW}[PENDING]{CLR_RESET} Channel '{sel['title']}' belum memiliki Channel ID (buat di Telegram dulu lalu isi di gudang_channels.json).")
                        continue
                    return sel
            q = choice.lower()
            matches = [ch for ch, _, _ in summary if q == ch["key"] or q == ch["folder"].lower() or q in ch["title"].lower()]
            if len(matches) == 1:
                if matches[0].get("channel_id") is None:
                    print(f"{CLR_YELLOW}[PENDING]{CLR_RESET} Channel '{matches[0]['title']}' belum memiliki Channel ID.")
                    continue
                return matches[0]
            print(f"{CLR_RED}[INVALID]{CLR_RESET} Pilihan '{choice}' tidak ditemukan atau ambigu.")
        except (KeyboardInterrupt, EOFError):
            print(f"\n{CLR_YELLOW}[CANCELLED] Pemilihan channel dibatalkan.{CLR_RESET}")
            sys.exit(0)


class CrossDbIndex:
    """
    Indeks lookup cepat sekali-muat dari upload_ledger_donghua.sqlite,
    telegram_migrator.db, dan migration_ledger_gudang.sqlite.
    """
    def __init__(self, ledger_dir: Path, ledger: UploadLedger, chat_id: int, topic_id: int):
        self.by_name_sz: Dict[Tuple[str, int], str] = {}
        self.by_sha: Dict[str, str] = {}

        # 1. Dari upload_ledger_donghua.sqlite (target langsung + topik sumber yang termigrasi ke channel ini)
        src_topics_for_target = set()
        mig_db = ledger_dir / "migration_ledger_gudang.sqlite"
        copied_map: Dict[Tuple[str, int, int], str] = {}
        if mig_db.exists() and str(chat_id) != str(DEFAULT_TARGET_CHAT):
            try:
                mconn = sqlite3.connect(str(mig_db), timeout=5.0)
                for row in mconn.execute(
                    "SELECT DISTINCT source_chat_id, source_topic_id FROM channel_map WHERE target_channel_id = ?",
                    (int(chat_id),),
                ):
                    src_topics_for_target.add((str(row[0]), int(row[1])))
                for row in mconn.execute(
                    "SELECT source_chat_id, source_topic_id, source_msg_id, target_msg_id FROM copied_messages WHERE target_channel_id = ?",
                    (int(chat_id),),
                ):
                    copied_map[(str(row[0]), int(row[1]), int(row[2]))] = str(row[3] or f"Topic {row[1]}->{row[2]}")
                mconn.close()
            except Exception:
                pass

        try:
            for fn, fsz, sha, mid, cid, tid in ledger.conn.execute(
                "SELECT filename, file_size, sha256, telegram_message_id, chat_id, topic_id FROM upload_ledger"
            ):
                cid_s, tid_i = str(cid), int(tid)
                if cid_s == str(chat_id) and tid_i == int(topic_id):
                    desc = str(mid)
                elif (cid_s, tid_i, int(mid)) in copied_map:
                    desc = f"{copied_map[(cid_s, tid_i, int(mid))]} (Migrated dari Topic {tid_i} Msg {mid})"
                elif (cid_s, tid_i) in src_topics_for_target:
                    desc = f"Topic {tid_i} Msg {mid} (Migrated)"
                else:
                    continue
                self.by_name_sz.setdefault((fn, int(fsz)), desc)
                if sha:
                    self.by_sha.setdefault(sha, desc)
        except Exception:
            pass

        # 2. Dari AutoGram Desktop DB (telegram_migrator.db)
        data_dir = Path(os.environ.get("AUTOGRAM_DATA_DIR", r"E:\Data\AutoGram-Data\prod"))
        app_db = data_dir / "database" / "telegram_migrator.db"
        if app_db.exists():
            try:
                aconn = sqlite3.connect(str(app_db), timeout=5.0)
                for fn, fsz, sha, mid, dest, tid in aconn.execute(
                    "SELECT filename, file_size, prepared_sha256, telegram_message_id, destination_id, topic_id FROM upload_ledger WHERE telegram_message_id IS NOT NULL"
                ):
                    dest_s, tid_i = str(dest), int(tid)
                    if dest_s == str(chat_id) and tid_i == int(topic_id):
                        desc = f"{mid} (AutoGram DB)"
                    elif (dest_s, tid_i, int(mid)) in copied_map:
                        desc = f"{copied_map[(dest_s, tid_i, int(mid))]} (Migrated dari Topic {tid_i} Msg {mid})"
                    else:
                        continue
                    self.by_name_sz.setdefault((fn, int(fsz)), desc)
                    if sha:
                        self.by_sha.setdefault(sha, desc)
                aconn.close()
            except Exception:
                pass

    def lookup_name_size(self, filename: str, file_size: int) -> Optional[str]:
        return self.by_name_sz.get((filename, int(file_size)))

    def lookup_sha(self, sha256_hash: str) -> Optional[str]:
        return self.by_sha.get(sha256_hash)


def try_sync_to_autogram_db(
    repo_root: Path,
    filename: str,
    file_size: int,
    sha256_hash: str,
    msg_id: int,
    chat_id: int,
    topic_id: int,
    account_id: int = 0,
    is_document: bool = False,
):
    data_dir = Path(os.environ.get("AUTOGRAM_DATA_DIR", r"E:\Data\AutoGram-Data\prod"))
    db_candidates = [
        data_dir / "database" / "telegram_migrator.db",
        repo_root / "AutoGram App" / "frontend" / "src-tauri" / "database" / "telegram_migrator.db",
        repo_root / "AutoGram App" / "worker" / "database" / "telegram_migrator.db",
    ]
    payload_cls = "DocumentGroup" if is_document else "NativeVisual"
    acc_str = f"U{account_id}" if account_id else "uploader_cli"
    for db_path in db_candidates:
        if not db_path.exists():
            continue
        try:
            conn = sqlite3.connect(str(db_path), timeout=5.0)
            with conn:
                now_ts = int(time.time() * 1000)
                conn.execute("""
                    INSERT OR IGNORE INTO upload_ledger
                    (account_id, destination_id, topic_id, telegram_message_id, prepared_sha256, filename, file_size, payload_class, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (acc_str, str(chat_id), int(topic_id), int(msg_id), sha256_hash, filename, int(file_size), payload_cls, now_ts, now_ts))
            conn.close()
            break
        except Exception:
            pass


# =============================================================================
# HELPER UTILITIES
# =============================================================================
def format_size(bytes_num: int) -> str:
    for unit in ['B', 'KB', 'MB', 'GB']:
        if bytes_num < 1024.0:
            return f"{bytes_num:.1f} {unit}"
        bytes_num /= 1024.0
    return f"{bytes_num:.2f} TB"

def calculate_sha256(filepath: Path) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()

def partition_album_batches(files: List[Path], max_album_size: int = 10) -> List[List[Path]]:
    if not files:
        return []
    batches = []
    i = 0
    while i < len(files):
        remaining = len(files) - i
        if remaining == max_album_size + 1 and max_album_size > 2:
            split_a = (remaining + 1) // 2
            batches.append(files[i : i + split_a])
            i += split_a
            batches.append(files[i : i + (remaining - split_a)])
            i += (remaining - split_a)
        else:
            chunk = files[i : i + max_album_size]
            batches.append(chunk)
            i += len(chunk)
    return batches


def find_ffmpeg_binary(repo_root: Optional[Path] = None) -> Optional[Path]:
    assets_dir = Path(os.environ.get("AUTOGRAM_ASSETS_DIR", r"E:\Data\AutoGram-Data\assets"))
    candidates = [
        assets_dir / "ffmpeg" / "ffmpeg.exe",
        assets_dir / "ffmpeg" / "ffmpeg",
    ]
    if repo_root:
        candidates.append(repo_root / "bin" / "ffmpeg.exe")
        candidates.append(repo_root / "bin" / "ffmpeg")
    candidates.append(Path(r"F:\AutoGram\bin\ffmpeg.exe"))
    candidates.append(Path(r"F:\AutoGram\bin\ffmpeg"))

    which_ff = shutil.which("ffmpeg")
    if which_ff:
        candidates.append(Path(which_ff))

    for c in candidates:
        if c and c.is_file():
            return c
    return None


class PlannedAlbum:
    def __init__(self, album_type: str, files: List[Path]):
        self.album_type = album_type  # "visual" (Kolase Foto/Video) or "document" (Dokumen Asli Mentah)
        self.files = files
        self.force_document = (album_type == "document")


TELEGRAM_NATIVE_PHOTO_MAX_BYTES = 10 * 1024 * 1024  # 10 MB


def _probe_jpeg_dims(path: Path) -> Optional[Tuple[int, int]]:
    try:
        with open(path, "rb") as f:
            head = f.read(65536)
            if not head.startswith(b"\xff\xd8\xff"):
                return None
            f.seek(0)
            data = f.read()
        i = 2
        n = len(data)
        while i + 9 < n:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker == 0xFF:
                i += 1
                continue
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                return (w, h)
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                i += 2
                continue
            if i + 4 > n:
                break
            seglen = struct.unpack(">H", data[i + 2 : i + 4])[0]
            if seglen < 2:
                break
            i += 2 + seglen
    except Exception:
        return None
    return None


def is_native_visual(path: Path) -> bool:
    """
    Sesuai autogram-core/src/transfer/quality.rs:
    - Magic bytes mengalahkan ekstensi (PNG/WebP berkamuflase .jpg dikirim sebagai Dokumen Asli).
    - Gambar JPEG > 10 MB atau dimensi (w+h > 10.000 / rasio > 20:1) didemosikan ke Dokumen Asli agar tidak ditolak Telegram.
    - MP4 berkontainer valid masuk ke NativeVisual.
    """
    ext = path.suffix.lower()
    if ext not in {".jpg", ".jpeg", ".jfif", ".mp4"}:
        return False
    try:
        sz = path.stat().st_size
        with open(path, "rb") as f:
            hdr = f.read(16)
    except OSError:
        return False

    if ext == ".mp4":
        return True

    # Pastikan benar-benar JPEG berdasarkan magic bytes
    if not hdr.startswith(b"\xff\xd8\xff"):
        return False
    if sz > TELEGRAM_NATIVE_PHOTO_MAX_BYTES:
        return False
    dims = _probe_jpeg_dims(path)
    if dims:
        w, h = dims
        if w <= 0 or h <= 0 or (w + h) > 10000 or (max(w, h) / max(1, min(w, h))) > 20:
            return False
    return True


def plan_media_batches_clustered(files: List[Path], max_album_size: int = 10, mode: str = "auto_raw") -> List[PlannedAlbum]:
    """
    Membagi berkas ke dalam album cerdas sesuai arsitektur AutoGram:
    - Mode 'auto_raw' (Default Pintar): Mengelompokkan NativeVisual (.jpg, .mp4) ke dalam Kolase Grid
      dan format lainnya (.png, .webp, dll) ke dalam Dokumen Asli uncompressed tanpa penurunan kualitas.
    - Mode 'all_document': Seluruh berkas dipaksa dikirim sebagai Dokumen Asli.
    - Mode 'transcode': Mengonversi format gambar non-standar ke JPEG untuk disatukan dalam album visual.
    """
    if not files:
        return []

    if mode == "all_document":
        chunks = partition_album_batches(files, max_album_size)
        return [PlannedAlbum("document", c) for c in chunks]

    if mode == "transcode":
        chunks = partition_album_batches(files, max_album_size)
        return [PlannedAlbum("visual", c) for c in chunks]

    # Mode 'auto_raw' (Arsitektur AutoGram):
    visual_files = []
    document_files = []
    for f in files:
        if is_native_visual(f):
            visual_files.append(f)
        else:
            document_files.append(f)

    planned_albums = []
    if visual_files:
        for chunk in partition_album_batches(visual_files, max_album_size):
            planned_albums.append(PlannedAlbum("visual", chunk))
    if document_files:
        for chunk in partition_album_batches(document_files, max_album_size):
            planned_albums.append(PlannedAlbum("document", chunk))

    return planned_albums


def prepare_media_for_telegram(
    file_path: Path,
    ffmpeg_bin: Optional[Path],
    temp_dir: Path,
    item_index: int = 0,
    enable_transcode: bool = False,
    dry_run: bool = False,
) -> Tuple[Path, bool, str]:
    """
    Menyiapkan media sebelum dikirimkan ke Telegram.
    - Untuk berkas .mp4 berkontainer non-standar (misal MPEG-TS berakhiran .mp4), lakukan remux
      lossless (-c copy +faststart) agar dimensi & streaming metadata valid di Telegram.
    - Jika enable_transcode=False: berkas lainnya dilewatkan langsung 100% utuh tanpa konversi.
    - Jika enable_transcode=True: format non-standar dikonversi ke JPEG Q95 / MP4 via FFmpeg.
    """
    ext = file_path.suffix.lower()
    if ext == ".mp4":
        try:
            attrs, _ = utils.get_attributes(str(file_path), supports_streaming=True)
            v_attr = next((a for a in attrs if isinstance(a, types.DocumentAttributeVideo)), None)
            needs_remux = (v_attr is None or v_attr.w <= 1 or v_attr.h <= 1 or v_attr.duration <= 0)
        except Exception:
            needs_remux = True
        if needs_remux and ffmpeg_bin:
            if dry_run:
                return file_path, False, "needs_lossless_remux"
            temp_dir.mkdir(parents=True, exist_ok=True)
            out_mp4 = temp_dir / f"{file_path.stem}_{os.getpid()}_{item_index}_{int(time.time()*1000)}.mp4"
            cmd = [
                str(ffmpeg_bin),
                "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
                "-i", str(file_path),
                "-c:v", "copy", "-c:a", "copy", "-movflags", "+faststart",
                str(out_mp4),
            ]
            try:
                res = subprocess.run(cmd, capture_output=True, timeout=120)
                if res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 0:
                    return out_mp4, True, "mp4_lossless_remux"
                out_mp4.unlink(missing_ok=True)
                err_str = res.stderr.decode("utf-8", errors="ignore").strip()
                print(f"  {CLR_RED}[CORRUPT/SKIP]{CLR_RESET} {file_path.name} gagal diparsing/remux ({err_str}) - dilewati & tetap aman di disk.")
                return file_path, False, "corrupt_skip"
            except Exception as ex:
                out_mp4.unlink(missing_ok=True)
                print(f"  {CLR_YELLOW}[WARN] Gagal remux {file_path.name}: {ex}{CLR_RESET}")
                return file_path, False, "corrupt_skip"

    if not enable_transcode:
        return file_path, False, "passthrough_original"

    if ext in IMAGE_TRANSCODE_EXTS:
        if not ffmpeg_bin:
            return file_path, False, "passthrough_no_ffmpeg"

        temp_dir.mkdir(parents=True, exist_ok=True)
        out_jpg = temp_dir / f"{file_path.stem}_{os.getpid()}_{item_index}_{int(time.time()*1000)}.jpg"

        # Sesuai formula media_prep_image.rs AutoGram:
        # -pix_fmt yuvj444p -q:v 2 (approx JPEG Q92-95 Maximum Fidelity)
        cmd = [
            str(ffmpeg_bin),
            "-hide_banner",
            "-loglevel", "error",
            "-nostdin",
            "-y",
            "-i", str(file_path),
            "-vframes", "1",
            "-pix_fmt", "yuvj444p",
            "-q:v", "2",
            str(out_jpg)
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=60)
            if res.returncode == 0 and out_jpg.is_file() and out_jpg.stat().st_size > 0:
                return out_jpg, True, "image_transcode_jpg"
            else:
                err_str = res.stderr.decode("utf-8", errors="ignore").strip()
                print(f"  {CLR_YELLOW}[WARN] Transcode gambar gagal ({err_str}), menggunakan file asli.{CLR_RESET}")
                return file_path, False, "transcode_failed"
        except Exception as ex:
            print(f"  {CLR_YELLOW}[WARN] Gagal menjalankan FFmpeg untuk gambar: {ex}{CLR_RESET}")
            return file_path, False, "transcode_error"

    elif ext in VIDEO_TRANSCODE_EXTS:
        if not ffmpeg_bin:
            return file_path, False, "passthrough_no_ffmpeg"

        temp_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = temp_dir / f"{file_path.stem}_{os.getpid()}_{item_index}_{int(time.time()*1000)}.mp4"

        # Sesuai formula media_prep.rs AutoGram untuk video:
        # H.264 + AAC + faststart
        cmd = [
            str(ffmpeg_bin),
            "-hide_banner",
            "-loglevel", "error",
            "-nostdin",
            "-y",
            "-i", str(file_path),
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "22",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            str(out_mp4)
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=300)
            if res.returncode == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 0:
                return out_mp4, True, "video_transcode_mp4"
            else:
                err_str = res.stderr.decode("utf-8", errors="ignore").strip()
                print(f"  {CLR_YELLOW}[WARN] Transcode video gagal ({err_str}), menggunakan file asli.{CLR_RESET}")
                return file_path, False, "transcode_failed"
        except Exception as ex:
            print(f"  {CLR_YELLOW}[WARN] Gagal menjalankan FFmpeg untuk video: {ex}{CLR_RESET}")
            return file_path, False, "transcode_error"

    return file_path, False, "passthrough"


# =============================================================================
# FORUM TOPIC MANAGEMENT & SELECTION ENGINE
# =============================================================================
async def fetch_forum_topics(client: TelegramClient, entity: Any) -> List[Dict[str, Any]]:
    """
    Mengambil seluruh daftar topik forum dari supergroup target via Telegram MTProto.
    """
    try:
        res = await client(functions.messages.GetForumTopicsRequest(
            peer=entity,
            offset_date=None,
            offset_id=0,
            offset_topic=0,
            limit=100
        ))
        topics = []
        for t in res.topics:
            title = getattr(t, 'title', f'Topic {getattr(t, "id", "?")}')
            pinned = getattr(t, 'pinned', False)
            closed = getattr(t, 'closed', False)
            hidden = getattr(t, 'hidden', False)
            topics.append({
                'id': t.id,
                'title': title,
                'pinned': pinned,
                'closed': closed,
                'hidden': hidden,
                'top_message': getattr(t, 'top_message', None)
            })
        topics.sort(key=lambda x: (not x['pinned'], x['id']))
        return topics
    except Exception as e:
        print(f"{CLR_RED}[ERROR] Gagal mengambil daftar topik forum: {e}{CLR_RESET}")
        return []


def print_topics_table(topics: List[Dict[str, Any]], chat_title: str = "", active_topic_id: Optional[int] = None):
    """
    Menampilkan tabel daftar topik yang rapi dan informatif di terminal.
    """
    header_title = f" DAFTAR TOPIK FORUM DI '{chat_title}'" if chat_title else " DAFTAR TOPIK FORUM TERSEDIA"
    print(f"\n{CLR_BOLD}{CLR_CYAN}================================================================================{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_WHITE}{header_title:^80}{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_CYAN}================================================================================{CLR_RESET}")
    print(f" {'No':<4} | {'ID Topik':<10} | {'Status':<12} | {'Nama Topik'}")
    print(f" {('-'*4)} | {('-'*10)} | {('-'*12)} | {('-'*45)}")
    for idx, t in enumerate(topics, start=1):
        if t['closed']:
            status_str = f"{CLR_RED}[Closed]{CLR_RESET}"
        elif t['pinned']:
            status_str = f"{CLR_GREEN}[Pinned]{CLR_RESET}"
        else:
            status_str = f"{CLR_WHITE}[Active]{CLR_RESET}"

        is_active = (active_topic_id is not None and t['id'] == active_topic_id)
        highlight = f"{CLR_GREEN}* {CLR_BOLD}" if is_active else "  "
        active_tag = f" {CLR_YELLOW}(Topik Aktif Saat Ini){CLR_RESET}" if is_active else ""
        print(f"{highlight}{idx:<3} | {t['id']:<10} | {status_str:<21} | {CLR_BOLD}{t['title']}{CLR_RESET}{active_tag}")
    print(f"{CLR_BOLD}{CLR_CYAN}================================================================================{CLR_RESET}\n")


def prompt_select_topic(topics: List[Dict[str, Any]], default_topic_id: int, chat_title: str = "") -> Tuple[int, str]:
    """
    Menampilkan menu interaktif dan meminta input pengguna untuk memilih topik target.
    Mendukung input berupa: nomor urut (1..N), ID topik langsung (misal: 15415), atau nama topik.
    """
    print_topics_table(topics, chat_title=chat_title, active_topic_id=default_topic_id)
    default_t = next((t for t in topics if t['id'] == default_topic_id), None)
    default_name = default_t['title'] if default_t else f"ID {default_topic_id}"

    print(f"{CLR_CYAN}[PILIHAN TOPIK INTERAKTIF]{CLR_RESET}")
    print(f"Anda dapat memilih dengan:")
    print(f"  1. Mengetik {CLR_BOLD}Nomor Urut{CLR_RESET} (1 - {len(topics)})")
    print(f"  2. Mengetik {CLR_BOLD}ID Topik{CLR_RESET} langsung (contoh: 15415)")
    print(f"  3. Mengetik {CLR_BOLD}Nama Topik{CLR_RESET} (contoh: 'NSFW Pict' atau 'Twitter')")
    print(f"  4. Tekan {CLR_BOLD}[Enter]{CLR_RESET} langsung untuk default: {CLR_YELLOW}{default_name} (ID: {default_topic_id}){CLR_RESET}\n")

    while True:
        try:
            choice = input(f"{CLR_WHITE}Pilih topik target: {CLR_RESET}").strip()
            if not choice:
                print(f"✔ Menggunakan default: {CLR_GREEN}{default_name}{CLR_RESET} (ID: {default_topic_id})\n")
                return default_topic_id, default_name

            # 1. Cek apakah input berupa angka
            if choice.isdigit():
                val = int(choice)
                if 1 <= val <= len(topics):
                    sel = topics[val - 1]
                    print(f"✔ Dipilih: {CLR_GREEN}{sel['title']}{CLR_RESET} (ID: {sel['id']})\n")
                    return sel['id'], sel['title']
                matched_id = next((t for t in topics if t['id'] == val), None)
                if matched_id:
                    print(f"✔ Dipilih: {CLR_GREEN}{matched_id['title']}{CLR_RESET} (ID: {matched_id['id']})\n")
                    return matched_id['id'], matched_id['title']

            # 2. Cek apakah input berupa pencarian nama topik (case-insensitive)
            matched_by_name = [t for t in topics if choice.lower() in t['title'].lower()]
            if len(matched_by_name) == 1:
                sel = matched_by_name[0]
                print(f"✔ Dipilih: {CLR_GREEN}{sel['title']}{CLR_RESET} (ID: {sel['id']})\n")
                return sel['id'], sel['title']
            elif len(matched_by_name) > 1:
                print(f"{CLR_YELLOW}[AMBIGU]{CLR_RESET} Ditemukan beberapa topik dengan kata kunci '{choice}': {[t['title'] for t in matched_by_name]}. Mohon masukkan nomor urut yang spesifik.")
                continue

            print(f"{CLR_RED}[INVALID]{CLR_RESET} Pilihan '{choice}' tidak ditemukan. Silakan masukkan nomor urut 1 - {len(topics)} atau ID topik yang terdaftar.")
        except (KeyboardInterrupt, EOFError):
            print(f"\n{CLR_YELLOW}[CANCELLED] Pemilihan topik dibatalkan.{CLR_RESET}")
            sys.exit(0)


# =============================================================================
# MAIN SMART UPLOADER ENGINE
# =============================================================================
async def run_ready_batch(args, repo_root: Path) -> int:
    summary = ensure_ready_channel_folders(repo_root)
    print_channels_table(repo_root)
    non_empty = [(ch, fp, cnt) for ch, fp, cnt in summary if cnt > 0]
    if not non_empty:
        print(f"{CLR_GREEN}[SELESAI]{CLR_RESET} Seluruh folder di Ready kosong. Tidak ada media baru untuk diunggah.")
        return 0

    for ch, fp, cnt in non_empty:
        if g_shutdown_requested:
            break
        if ch.get("channel_id") is None:
            print(f"\n{CLR_YELLOW}[SKIP PENDING CHANNEL]{CLR_RESET} Folder '{fp}' ({cnt} media) -> Channel '{ch['title']}' belum punya Channel ID di gudang_channels.json!")
            continue
        print(f"\n{CLR_BOLD}{CLR_CYAN}>>> MEMPROSES FOLDER EXACT: {fp} ({cnt} media) -> {ch['title']} ({ch['channel_id']}){CLR_RESET}")
        sub_args = argparse.Namespace(**vars(args))
        sub_args.upload_ready = False
        sub_args.source = str(fp)
        sub_args.preset = ch["key"]
        sub_args.chat = int(ch["channel_id"])
        sub_args.topic = 0
        sub_args.target_kind = "channel"
        rc = await run_uploader(sub_args)
        if rc != 0:
            return rc
    return 0


async def run_uploader(args):
    repo_root = Path(__file__).resolve().parent
    curr = repo_root
    while curr != curr.parent:
        if (curr / "AutoGram App").exists():
            repo_root = curr
            break
        curr = curr.parent

    if args.init_ready_folders:
        ensure_ready_channel_folders(repo_root)
        print_channels_table(repo_root)
        return 0

    if args.list_channels:
        print_channels_table(repo_root)
        return 0

    if args.upload_ready:
        return await run_ready_batch(args, repo_root)

    if args.select_channel:
        sel_ch = prompt_select_channel(repo_root)
        args.preset = sel_ch["key"]
        if not args.source:
            ready_root, _ = load_gudang_config(repo_root)
            args.source = str(ready_root / sel_ch["folder"])
        args.chat = int(sel_ch["channel_id"])
        args.topic = 0

    ledger_dir = resolve_tools_ledger_dir(repo_root)
    ledger_path = ledger_dir / "upload_ledger_donghua.sqlite"
    ledger = UploadLedger(ledger_path)

    # 0. Resolusi Preset / Channel / Source secara otomatis
    matched_preset = match_preset_by_name_or_source(args.preset, args.source or "")
    if args.preset and not matched_preset:
        print(f"{CLR_RED}[ERROR] Preset '{args.preset}' tidak dikenal! Pilihan tersedia: {', '.join(GUDANG_PRESETS.keys())}{CLR_RESET}")
        ledger.close()
        return 1

    if matched_preset:
        preset_key, preset_cfg = matched_preset
        if not args.source:
            args.source = preset_cfg["source_dir"]
        if args.chat is None:
            if args.target_kind == "topic" and preset_cfg.get("topic_id", 0) > 0:
                args.chat = preset_cfg["forum_chat_id"]
                if args.topic is None:
                    args.topic = preset_cfg["topic_id"]
            else:
                if preset_cfg["channel_id"] is None:
                    print(f"{CLR_RED}[CHANNEL BELUM SIAP]{CLR_RESET} Channel '{preset_cfg['channel_title']}' belum dibuat di Telegram (Channel ID masih kosong di gudang_channels.json).")
                    ledger.close()
                    return 1
                args.chat = preset_cfg["channel_id"]
                if args.topic is None:
                    args.topic = 0
        print(f"{CLR_CYAN}[PRESET GUDANG]{CLR_RESET} '{preset_key}' -> Source: {CLR_WHITE}{args.source}{CLR_RESET} | Target: {CLR_GREEN}{preset_cfg['channel_title'] if args.chat == preset_cfg['channel_id'] else '#Gudang [TD] Topik ' + str(args.topic)}{CLR_RESET} ({args.chat})")

    if args.source and not matched_preset and args.chat is None and not args.channel_name and not args.topic_name and not args.select_topic and not args.list_topics:
        print(f"{CLR_RED}[ERROR ANTI-SALAH UPLOAD]{CLR_RESET} Nama folder '{Path(args.source).name}' tidak cocok persis dengan Channel Utama manapun di config!")
        print("  -> Pindahkan berkas ke folder yang namanya persis sama (misal: E:\\Data\\Upload\\Ready\\#Gudang - 3D & MMD),")
        print("     atau tentukan target secara eksplisit dengan --preset / --channel-name / --select-channel.")
        print_channels_table(repo_root)
        ledger.close()
        return 1

    if not args.source:
        args.source = DEFAULT_SOURCE_DIR

    # Jika --channel-name diberikan, cari di registry atau preset
    if args.channel_name and args.chat is None:
        q_low = args.channel_name.strip().lower()
        reg = load_channel_registry(repo_root).get("channels", {})
        found_ch = None
        for _, info in reg.items():
            title = info.get("channel_title", "")
            if q_low in title.lower():
                found_ch = (int(info["channel_id"]), title)
                break
        if not found_ch:
            for cfg in GUDANG_PRESETS.values():
                if q_low in cfg["channel_title"].lower():
                    found_ch = (int(cfg["channel_id"]), cfg["channel_title"])
                    break
        if not found_ch:
            print(f"{CLR_RED}[ERROR] Channel dengan nama '{args.channel_name}' tidak ditemukan di channel_registry.{CLR_RESET}")
            ledger.close()
            return 1
        args.chat = found_ch[0]
        if args.topic is None:
            args.topic = 0

    if args.chat is None:
        args.chat = DEFAULT_TARGET_CHAT
    if args.topic is None:
        args.topic = DEFAULT_TOPIC_ID if args.chat == DEFAULT_TARGET_CHAT else 0

    # 1. Inisialisasi Pool Multi-Account terlebih dahulu (diperlukan untuk fetch topik/channel & upload)
    filter_list = [a.strip() for a in args.accounts.split(",") if a.strip()] if args.accounts else None
    pool = await build_account_pool(repo_root, args.chat, filter_accounts=filter_list)

    target_ent = pool.accounts[0].entity
    chat_title = getattr(target_ent, "title", str(args.chat))
    is_forum = bool(getattr(target_ent, "forum", False))

    # 2. Ambil daftar topik forum HANYA jika target adalah supergroup forum
    topics: List[Dict[str, Any]] = []
    if is_forum:
        topics = await fetch_forum_topics(pool.accounts[0].client, target_ent)

    # 2.1 Mode List Topics (--list-topics)
    if args.list_topics:
        if is_forum:
            print_topics_table(topics, chat_title=chat_title, active_topic_id=args.topic)
        else:
            print(f"{CLR_YELLOW}[INFO]{CLR_RESET} Target '{chat_title}' ({args.chat}) adalah Channel Broadcast (bukan grup forum).")
        await pool.disconnect_all()
        ledger.close()
        return 0

    # 2.2 Mode Pemilihan Topik Interaktif / Nama Topik (hanya untuk grup forum)
    target_topic_name = ""
    if is_forum:
        if args.select_topic:
            args.topic, target_topic_name = prompt_select_topic(topics, default_topic_id=args.topic, chat_title=chat_title)
        elif args.topic_name:
            matched = [t for t in topics if args.topic_name.lower() in t['title'].lower()]
            if not matched:
                print(f"{CLR_RED}[ERROR] Topik dengan nama '{args.topic_name}' tidak ditemukan di '{chat_title}'!{CLR_RESET}")
                print_topics_table(topics, chat_title=chat_title)
                await pool.disconnect_all()
                ledger.close()
                return 1
            args.topic = matched[0]['id']
            target_topic_name = matched[0]['title']
            print(f"{CLR_GREEN}[TOPIK DITEMUKAN]{CLR_RESET} Menggunakan topik: {CLR_BOLD}{target_topic_name}{CLR_RESET} (ID: {args.topic})\n")
        else:
            curr_t = next((t for t in topics if t['id'] == args.topic), None)
            target_topic_name = curr_t['title'] if curr_t else f"Topic {args.topic}"
    else:
        args.topic = 0
        target_topic_name = "Channel Broadcast (Direct Post)"

    source_dir = Path(args.source)
    if not source_dir.exists():
        print(f"{CLR_RED}[ERROR] Folder source '{source_dir}' tidak ditemukan!{CLR_RESET}")
        await pool.disconnect_all()
        ledger.close()
        return 1

    print(f"\n{CLR_BOLD}{CLR_CYAN}========================================================================{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_WHITE} AutoGram Multi-Account Smart Media Uploader{CLR_RESET}")
    print(f"{CLR_CYAN} Target Chat        : {CLR_WHITE}{chat_title} ({args.chat}){CLR_RESET}")
    if is_forum:
        print(f"{CLR_CYAN} Target Topik       : {CLR_GREEN}{target_topic_name} (ID: {args.topic}){CLR_RESET}")
    else:
        print(f"{CLR_CYAN} Tipe Target        : {CLR_GREEN}{target_topic_name}{CLR_RESET}")
    print(f"{CLR_CYAN} Source Directory   : {CLR_WHITE}{source_dir}{CLR_RESET}")
    print(f"{CLR_CYAN} Batch Limit        : {CLR_GREEN}{args.limit} media per running{CLR_RESET}")
    print(f"{CLR_CYAN} Multi-Account Mode : {CLR_MAGENTA}Round-Robin Load Balance + Instant Anti-FloodWait Failover{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_CYAN}========================================================================{CLR_RESET}\n")

    # 3. Bersihkan sisa file yang sebelumnya sudah sukses di-upload + deduplikasi SHA-256 lintas-database & internal
    all_raw_files = [
        source_dir / f for f in os.listdir(source_dir)
        if (source_dir / f).is_file() and f.lower().endswith(SUPPORTED_EXTENSIONS)
    ]
    all_raw_files.sort(key=lambda p: p.name)

    total_in_folder = len(all_raw_files)
    print(f"{CLR_BLUE}[SCAN]{CLR_RESET} Ditemukan total {CLR_BOLD}{total_in_folder}{CLR_RESET} file di folder source.")

    cross_idx = CrossDbIndex(ledger_dir, ledger, args.chat, args.topic)
    clean_files: List[Path] = []
    seen_sha_map: Dict[str, Path] = {}
    intra_dup_by_sha: Dict[str, List[Path]] = {}
    recovered_count = 0
    sha_dup_pending = 0

    for file_path in all_raw_files:
        try:
            size = file_path.stat().st_size
        except OSError:
            continue
        if size <= 0:
            continue

        prev_desc = cross_idx.lookup_name_size(file_path.name, size)
        f_sha: Optional[str] = None
        if not prev_desc:
            f_sha = calculate_sha256(file_path)
            prev_desc = cross_idx.lookup_sha(f_sha)

        if prev_desc:
            if args.dry_run:
                print(f"  {CLR_YELLOW}[DRY-RUN DUPLIKAT]{CLR_RESET} File '{file_path.name}' sudah ada di Telegram (Msg: {prev_desc}) -> akan dilewati/dibersihkan saat eksekusi nyata.")
                recovered_count += 1
            else:
                print(f"  {CLR_YELLOW}[RECOVERED]{CLR_RESET} File '{file_path.name}' sudah ada di Telegram (Msg: {prev_desc}). Menghapus duplikat lokal...")
                try:
                    file_path.unlink(missing_ok=True)
                    recovered_count += 1
                except Exception as e:
                    print(f"    {CLR_RED}Gagal menghapus file yang pulih: {e}{CLR_RESET}")
            continue

        if f_sha is None:
            f_sha = calculate_sha256(file_path)
        if f_sha in seen_sha_map:
            intra_dup_by_sha.setdefault(f_sha, []).append(file_path)
            sha_dup_pending += 1
            continue

        seen_sha_map[f_sha] = file_path
        clean_files.append(file_path)

    if recovered_count > 0:
        print(f"{CLR_GREEN}[RECOVERY]{CLR_RESET} Terdeteksi {recovered_count} file yang sudah ter-upload dari sesi/arsip sebelumnya.")
    if sha_dup_pending > 0:
        print(f"{CLR_YELLOW}[DEDUP LOKAL]{CLR_RESET} Terdeteksi {sha_dup_pending} file duplikat hash identik di folder source (akan dibersihkan otomatis setelah file induknya terverifikasi di Telegram).")

    if not clean_files:
        print(f"{CLR_GREEN}{CLR_BOLD}[SELESAI]{CLR_RESET} Tidak ada file baru yang perlu di-upload di '{source_dir}'. Semua beres!")
        await pool.disconnect_all()
        ledger.close()
        return 0

    batch_files = clean_files[: args.limit]
    remaining_after_batch = len(clean_files) - len(batch_files)
    total_batch_bytes = sum(f.stat().st_size for f in batch_files)

    print(f"{CLR_CYAN}[TARGET BATCH]{CLR_RESET} Menyiapkan {CLR_BOLD}{len(batch_files)}{CLR_RESET} media ({format_size(total_batch_bytes)}) untuk sesi ini.")
    if remaining_after_batch > 0:
        print(f"{CLR_YELLOW}[INFO]{CLR_RESET} Sisa {remaining_after_batch} media lainnya akan diproses pada running berikutnya.\n")

    # 4. Inisialisasi Mode Format & Engine AutoGram
    enable_transcode = (args.mode == "transcode")
    ffmpeg_bin = find_ffmpeg_binary(repo_root)
    if enable_transcode:
        if ffmpeg_bin:
            print(f"\n{CLR_BLUE}[TRANSCODER ENGINE]{CLR_RESET} FFmpeg AutoGram terdeteksi: {CLR_GREEN}{ffmpeg_bin}{CLR_RESET} (Mode Transcode Aktif)")
        else:
            print(f"\n{CLR_YELLOW}[TRANSCODER ENGINE]{CLR_RESET} FFmpeg tidak ditemukan. Berkas non-standar akan dikirim sebagai Dokumen Asli.")
    elif args.mode == "all_document":
        print(f"\n{CLR_YELLOW}[MANAGEMENT ENGINE]{CLR_RESET} Mode {CLR_BOLD}All Document (Dokumen Asli){CLR_RESET} Aktif:")
        print(f"  ✔ Seluruh berkas dikirim sebagai Dokumen Asli Lossless (100% Bit-Exact Uncompressed, max {args.album_size}/grup)")
    else:
        print(f"\n{CLR_GREEN}[MANAGEMENT ENGINE]{CLR_RESET} Mode {CLR_BOLD}AutoGram Smart Grid & Document{CLR_RESET} Aktif:")
        print(f"  ✔ JPG/MP4      -> Kolase Visual Grid (Maksimal {args.album_size} media/album)")
        print(f"  ✔ PNG/WebP/dll -> Dokumen Asli Lossless (100% Bit-Exact Uncompressed, Maksimal {args.album_size} media/grup)")

    temp_prep_dir = Path(tempfile.gettempdir()) / "autogram_upload_prep"
    if enable_transcode or ffmpeg_bin:
        temp_prep_dir.mkdir(parents=True, exist_ok=True)

    # 3. Analisis & Rencana Pengiriman Cerdas AutoGram (Grid & Album Management)
    planned_albums = plan_media_batches_clustered(batch_files, max_album_size=args.album_size, mode=args.mode)
    total_albums = len(planned_albums)

    v_count = sum(1 for p in planned_albums if not p.force_document)
    d_count = sum(1 for p in planned_albums if p.force_document)
    print(f"\n{CLR_CYAN}[ALBUM PLANNER AUTO]{CLR_RESET} Rencana pengiriman {CLR_BOLD}{len(batch_files)}{CLR_RESET} berkas dalam {CLR_BOLD}{total_albums}{CLR_RESET} grup:")
    if v_count > 0:
        vf_num = sum(len(p.files) for p in planned_albums if not p.force_document)
        print(f"  * {CLR_CYAN}Kolase Grid Visual{CLR_RESET} : {v_count} album ({vf_num} berkas .jpg/.mp4)")
    if d_count > 0:
        df_num = sum(len(p.files) for p in planned_albums if p.force_document)
        print(f"  * {CLR_YELLOW}Dokumen Asli Mentah{CLR_RESET}: {d_count} grup ({df_num} berkas .png/non-standar)")

    print(f"\n{CLR_GREEN}[START]{CLR_RESET} Memulai pengiriman dengan rotasi multi-akun...\n")

    uploaded_files_count = 0
    deleted_files_count = 0
    freed_bytes = 0
    start_time = time.time()

    for album_idx, album_obj in enumerate(planned_albums, start=1):
        if g_shutdown_requested:
            print(f"\n{CLR_YELLOW}[INTERRUPTED] Pengunggahan dihentikan secara aman oleh pengguna.{CLR_RESET}")
            break

        album_files = album_obj.files
        is_doc = album_obj.force_document
        type_badge = f"{CLR_YELLOW}[DOKUMEN ASLI]{CLR_RESET}" if is_doc else f"{CLR_CYAN}[KOLASE GRID]{CLR_RESET}"

        # Siapkan media (transcode atau remux lossless MP4 bila diperlukan)
        prepared_items: List[Tuple[Path, Path, bool, str]] = []
        for f_idx, orig_f in enumerate(album_files):
            prep_p, is_tmp, t_type = prepare_media_for_telegram(
                orig_f, ffmpeg_bin, temp_prep_dir, f_idx,
                enable_transcode=enable_transcode, dry_run=args.dry_run
            )
            if t_type == "corrupt_skip":
                continue
            if is_tmp:
                tag = "REMUX LOSSLESS" if t_type == "mp4_lossless_remux" else "TRANSCODE"
                print(f"  ⚡ {CLR_YELLOW}[{tag}]{CLR_RESET} {orig_f.name} ({orig_f.suffix}) -> {prep_p.name} ({format_size(prep_p.stat().st_size)})")
            prepared_items.append((orig_f, prep_p, is_tmp, t_type))

        if not prepared_items:
            continue

        album_files = [item[0] for item in prepared_items]
        file_paths_str = [str(item[1]) for item in prepared_items]
        album_bytes = sum(item[1].stat().st_size for item in prepared_items)

        if args.dry_run:
            acc, _ = pool.get_account_for_album()
            acc_name = acc.display_name() if acc else "DryRun-Sim"
            print(f"{CLR_BOLD}[GRUP {album_idx:02d}/{total_albums:02d}] {type_badge} [{CLR_MAGENTA}Akun: {acc_name}{CLR_RESET}] Mengirim {len(album_files)} berkas ({format_size(album_bytes)})...")
            for orig_f, prep_p, is_tmp, t_type in prepared_items:
                if t_type == "needs_lossless_remux":
                    note = " -> Auto lossless MP4 remux saat upload"
                elif is_tmp:
                    note = f" -> Transcoded to {prep_p.name}"
                else:
                    note = ""
                print(f"  -> {CLR_WHITE}{orig_f.name}{CLR_RESET} ({format_size(orig_f.stat().st_size)}){note}")
            print(f"  {CLR_YELLOW}[DRY-RUN]{CLR_RESET} Simulasi upload sukses.")
            uploaded_files_count += len(album_files)
            for _, prep_p, is_tmp, _ in prepared_items:
                if is_tmp and prep_p.exists():
                    prep_p.unlink(missing_ok=True)
            continue

        # Pilih akun dari pool (Round-Robin)
        account, wait_sec = pool.get_account_for_album()
        while not account and not g_shutdown_requested:
            print(f"\n{CLR_YELLOW}[ANTI-FLOODWAIT] Seluruh akun sedang dalam cooldown. Menunggu {wait_sec}s untuk akun pertama...{CLR_RESET}")
            for s in range(wait_sec, 0, -1):
                if g_shutdown_requested:
                    break
                sys.stdout.write(f"\r  Melanjutkan dalam {s:02d} detik...")
                sys.stdout.flush()
                await asyncio.sleep(1)
            print()
            account, wait_sec = pool.get_account_for_album()

        if g_shutdown_requested or not account:
            break

        print(f"{CLR_BOLD}[GRUP {album_idx:02d}/{total_albums:02d}] {type_badge} [{CLR_MAGENTA}Akun: {account.label} (@{account.username}){CLR_RESET}] Mengirim {len(album_files)} berkas ({format_size(album_bytes)})...")
        for f in album_files:
            print(f"  -> {CLR_WHITE}{f.name}{CLR_RESET} ({format_size(f.stat().st_size)})")

        success = False
        res_messages = None
        current_acc = account
        attempts = 0
        max_attempts = 4

        while attempts < max_attempts and not success and not g_shutdown_requested:
            attempts += 1
            try:
                def upload_progress(current, total):
                    # Di terminal interaktif tampilkan bar \r; saat non-TTY (background/log) hindari spam token
                    if sys.stdout.isatty():
                        pct = (current / total) * 100 if total > 0 else 0
                        bar_len = 26
                        filled = int(bar_len * current / total) if total > 0 else 0
                        bar = "█" * filled + "░" * (bar_len - filled)
                        stat_str = f"{current:.1f}/{int(total)} file" if total <= 50 else f"{format_size(int(current))}/{format_size(int(total))}"
                        sys.stdout.write(f"\r  {CLR_BLUE}[{current_acc.label}]{CLR_RESET} [{bar}] {pct:5.1f}% | {stat_str}")
                        sys.stdout.flush()

                await current_acc.ensure_connected()
                send_reply_to = args.topic if (is_forum and args.topic and args.topic > 0) else None
                res_messages = await current_acc.client.send_file(
                    current_acc.entity,
                    file_paths_str,
                    reply_to=send_reply_to,
                    silent=True,
                    supports_streaming=(not album_obj.force_document),
                    force_document=album_obj.force_document,
                    progress_callback=upload_progress
                )
                print()  # newline

                if isinstance(res_messages, list) and len(res_messages) == len(album_files):
                    if all(m.id and m.id > 0 for m in res_messages):
                        success = True
                elif not isinstance(res_messages, list) and len(album_files) == 1 and res_messages.id > 0:
                    res_messages = [res_messages]
                    success = True

                if not success:
                    print(f"  {CLR_YELLOW}[WARN] Hasil verifikasi pesan Telegram belum lengkap. Mencoba ulang...{CLR_RESET}")
                    await asyncio.sleep(2)

            except FloodWaitError as e:
                current_acc.flood_until = time.time() + e.seconds + 2
                print(f"\n  {CLR_YELLOW}[ANTI-FLOODWAIT] Akun '{current_acc.label}' terkena limit {e.seconds}s.{CLR_RESET}")

                # FAILOVER SEKETIKA KE AKUN LAIN TANPA JEDA
                failover_acc = pool.get_failover_account(current_acc)
                if failover_acc:
                    print(f"  {CLR_GREEN}[FAILOVER SEKETIKA]{CLR_RESET} Langsung beralih ke {CLR_BOLD}{failover_acc.display_name()}{CLR_RESET} tanpa jeda!")
                    current_acc = failover_acc
                    attempts -= 1  # Jangan kurangi jatah attempt jika murni failover
                    await asyncio.sleep(0.5)
                else:
                    # Tunggu cooldown TERPENDEK di antara seluruh akun, bukan selalu akun terakhir
                    min_wait = min(acc.cooldown_remaining() for acc in pool.accounts)
                    next_acc = min(pool.accounts, key=lambda a: a.cooldown_remaining())
                    print(f"  {CLR_YELLOW}[INFO] Kedua akun sedang cooldown. Menunggu cooldown terpendek {min_wait}s (akun '{next_acc.label}')...{CLR_RESET}")
                    last_log_t = 0.0
                    while not g_shutdown_requested:
                        ready_acc, rem_wait = pool.get_account_for_album()
                        if ready_acc:
                            current_acc = ready_acc
                            attempts -= 1
                            print(f"\n  {CLR_GREEN}[COOLDOWN SELESAI]{CLR_RESET} Melanjutkan via {CLR_BOLD}{current_acc.display_name()}{CLR_RESET}!")
                            break
                        if sys.stdout.isatty():
                            sys.stdout.write(f"\r  Cooldown terpendek ({next_acc.label}): {rem_wait:02d}s tersisa...")
                            sys.stdout.flush()
                        elif time.time() - last_log_t >= 60:
                            last_log_t = time.time()
                            print(f"  [COOLDOWN] Menunggu {next_acc.label}: {rem_wait}s tersisa...")
                        await asyncio.sleep(min(5, max(1, rem_wait)))
                    if sys.stdout.isatty():
                        print()

            except SlowModeWaitError as e:
                print(f"\n  {CLR_YELLOW}[SLOW MODE] Menunggu {e.seconds} detik...{CLR_RESET}")
                await asyncio.sleep(e.seconds)

            except Exception as e:
                print(f"\n  {CLR_RED}[ERROR] Gagal mengirim via {current_acc.label}: {e}{CLR_RESET}")
                # Coba failover ke akun lain
                failover_acc = pool.get_failover_account(current_acc)
                if failover_acc:
                    print(f"  {CLR_YELLOW}[FAILOVER] Mencoba beralih ke akun {failover_acc.label}...{CLR_RESET}")
                    current_acc = failover_acc
                await asyncio.sleep(2)

        # 4. Verifikasi & Hapus File
        if success and res_messages:
            msg_ids = [m.id for m in res_messages]
            id_range_str = f"{min(msg_ids)} - {max(msg_ids)}" if len(msg_ids) > 1 else f"{msg_ids[0]}"
            print(f"  {CLR_GREEN}[VERIFIED]{CLR_RESET} Telegram Server ({current_acc.label}) mengonfirmasi {len(msg_ids)} pesan (Msg IDs: {id_range_str})")

            album_deleted = 0
            for (orig_file, prep_file, is_temp, _), msg_obj in zip(prepared_items, res_messages):
                try:
                    f_size = orig_file.stat().st_size
                    f_sha256 = calculate_sha256(orig_file)

                    ledger.record_success(
                        orig_file.name, f_size, f_sha256, msg_obj.id, args.chat, args.topic, current_acc.label
                    )
                    try_sync_to_autogram_db(
                        repo_root, orig_file.name, f_size, f_sha256, msg_obj.id,
                        args.chat, args.topic, current_acc.user_id, album_obj.force_document
                    )

                    orig_file.unlink(missing_ok=True)
                    if not orig_file.exists():
                        album_deleted += 1
                        freed_bytes += f_size

                    # Bersihkan salinan duplikat lokal ber-SHA256 sama setelah file induk terkonfirmasi Telegram
                    for dup_f in intra_dup_by_sha.pop(f_sha256, []):
                        try:
                            if dup_f.exists():
                                dup_sz = dup_f.stat().st_size
                                dup_f.unlink(missing_ok=True)
                                if not dup_f.exists():
                                    deleted_files_count += 1
                                    freed_bytes += dup_sz
                        except Exception:
                            pass

                    # Bersihkan file temporary transcode jika ada
                    if is_temp and prep_file.exists():
                        prep_file.unlink(missing_ok=True)
                except Exception as del_err:
                    print(f"  {CLR_RED}[ERROR] Gagal menghapus {orig_file.name}: {del_err}{CLR_RESET}")

            uploaded_files_count += len(album_files)
            deleted_files_count += album_deleted
            current_acc.uploaded_albums += 1
            current_acc.uploaded_files += len(album_files)

            elapsed = time.time() - start_time
            speed = (freed_bytes / (1024 * 1024)) / elapsed if elapsed > 0 else 0
            pct_batch = (uploaded_files_count / len(batch_files)) * 100
            current_remaining_folder = total_in_folder - deleted_files_count - recovered_count

            print(f"  {CLR_GREEN}[CLEANUP]{CLR_RESET} Dihapus {album_deleted}/{len(album_files)} berkas dari disk.")
            print(f"  {CLR_CYAN}[PROGRESS]{CLR_RESET} Batch: {uploaded_files_count}/{len(batch_files)} ({pct_batch:.1f}%) | Speed: {speed:.2f} MB/s | Total Dihapus: {format_size(freed_bytes)} | Sisa di Folder: {current_remaining_folder} file")
            print(f"{CLR_BLUE}------------------------------------------------------------------------{CLR_RESET}")

            # Jeda antar-album kecil (rotasi akun sudah membagi beban 50%)
            await asyncio.sleep(1.2)

        else:
            print(f"  {CLR_RED}[ALBUM FAILED]{CLR_RESET} Album {album_idx} gagal dikirim setelah percobaan.")
            print(f"  {CLR_YELLOW}[SAFEGUARD]{CLR_RESET} File tetap aman di folder source.")
            
            # Bersihkan file temporary transcode yang gagal
            for _, prep_file, is_temp, _ in prepared_items:
                if is_temp and prep_file.exists():
                    prep_file.unlink(missing_ok=True)

            # Fallback kirim per-file
            print(f"  {CLR_CYAN}[FALLBACK]{CLR_RESET} Mencoba kirim per-file secara individual...")
            for single_file in album_files:
                if g_shutdown_requested:
                    break
                single_acc, _ = pool.get_account_for_album()
                if not single_acc:
                    break

                prep_p, is_tmp, _ = prepare_media_for_telegram(single_file, ffmpeg_bin, temp_prep_dir, 0, enable_transcode=enable_transcode)
                try:
                    await single_acc.ensure_connected()
                    send_reply_to = args.topic if (is_forum and args.topic and args.topic > 0) else None
                    s_res = await single_acc.client.send_file(
                        single_acc.entity,
                        str(prep_p),
                        reply_to=send_reply_to,
                        silent=True,
                        supports_streaming=(not album_obj.force_document),
                        force_document=album_obj.force_document
                    )
                    if s_res and s_res.id > 0:
                        f_sz = single_file.stat().st_size
                        f_sha = calculate_sha256(single_file)
                        ledger.record_success(single_file.name, f_sz, f_sha, s_res.id, args.chat, args.topic, single_acc.label)
                        try_sync_to_autogram_db(
                            repo_root, single_file.name, f_sz, f_sha, s_res.id,
                            args.chat, args.topic, single_acc.user_id, album_obj.force_document
                        )
                        single_file.unlink(missing_ok=True)
                        uploaded_files_count += 1
                        deleted_files_count += 1
                        freed_bytes += f_sz
                        for dup_f in intra_dup_by_sha.pop(f_sha, []):
                            try:
                                if dup_f.exists():
                                    dup_sz = dup_f.stat().st_size
                                    dup_f.unlink(missing_ok=True)
                                    if not dup_f.exists():
                                        deleted_files_count += 1
                                        freed_bytes += dup_sz
                            except Exception:
                                pass
                        single_acc.uploaded_files += 1
                        print(f"    {CLR_GREEN}[OK]{CLR_RESET} [{single_acc.label}] {single_file.name} -> Msg ID {s_res.id} (Dihapus)")
                        await asyncio.sleep(1.0)
                except Exception as s_err:
                    print(f"    {CLR_RED}[FAIL]{CLR_RESET} {single_file.name} gagal ({s_err}) - Tersisa di folder.")
                finally:
                    if is_tmp and prep_p.exists():
                        prep_p.unlink(missing_ok=True)

    # 5. Selesai & Laporan Akhir
    total_elapsed = time.time() - start_time
    avg_speed = (freed_bytes / (1024 * 1024)) / total_elapsed if total_elapsed > 0 else 0
    remaining_final = len([
        f for f in os.listdir(source_dir)
        if (source_dir / f).is_file() and f.lower().endswith(SUPPORTED_EXTENSIONS)
    ])

    print(f"\n{CLR_BOLD}{CLR_GREEN}========================================================================{CLR_RESET}")
    print(f"{CLR_BOLD}{CLR_WHITE} RINGKASAN SESI PENGUNGGAHAN MULTI-ACCOUNT SELESAI{CLR_RESET}")
    print(f"{CLR_GREEN}========================================================================{CLR_RESET}")
    print(f"  * Total Media Terkirim & Terverifikasi : {CLR_BOLD}{uploaded_files_count}{CLR_RESET} file")
    print(f"  * Total File Fisik Dihapus Bersih     : {CLR_BOLD}{deleted_files_count}{CLR_RESET} file")
    print(f"  * Total Penyimpanan Dibebaskan         : {CLR_BOLD}{format_size(freed_bytes)}{CLR_RESET}")
    print(f"  * Waktu Eksekusi                       : {int(total_elapsed // 60)}m {int(total_elapsed % 60)}s ({avg_speed:.2f} MB/s)")
    print(f"  * Kontribusi Pool Akun:")
    for acc in pool.accounts:
        print(f"      - {acc.label} (@{acc.username}): {acc.uploaded_albums} album ({acc.uploaded_files} file)")
    print(f"  * Sisa Media di Folder Source          : {CLR_BOLD}{CLR_YELLOW}{remaining_final}{CLR_RESET} file")

    if remaining_final > 0:
        print(f"\n{CLR_CYAN}[INFO]{CLR_RESET} Masih terdapat {remaining_final} media tersisa di '{source_dir}'.")
        print(f"Jalankan kembali script ini untuk memproses batch 500 media berikutnya secara cerdas tanpa redundan.\n")
    else:
        print(f"\n{CLR_GREEN}[SUKSES TOTAL]{CLR_RESET} Seluruh file di '{source_dir}' telah 100% tuntas ter-upload dan dibersihkan!\n")

    try:
        if temp_prep_dir.exists():
            shutil.rmtree(temp_prep_dir, ignore_errors=True)
    except Exception:
        pass

    await pool.disconnect_all()
    ledger.close()
    return 0


def main():
    parser = argparse.ArgumentParser(description="AutoGram Multi-Account Smart Media Uploader to Telegram Channel/Topic")
    parser.add_argument("--source", default="", help=f"Folder source media (otomatis terdeteksi jika nama folder sama dengan Channel '#Gudang - ...'; default: {DEFAULT_SOURCE_DIR})")
    parser.add_argument("--preset", default="", help="Preset kategori Gudang (lihat --list-channels)")
    parser.add_argument("--list-channels", action="store_true", help="Tampilkan tabel pemetaan resmi Channel Utama <-> Folder Ready lalu keluar")
    parser.add_argument("--init-ready-folders", action="store_true", help="Buat seluruh folder '#Gudang - ...' di E:\\Data\\Upload\\Ready sesuai config lalu keluar")
    parser.add_argument("--select-channel", action="store_true", help="Pilih Channel Utama target secara interaktif dari daftar config")
    parser.add_argument("--upload-ready", action="store_true", help="Pindai seluruh folder '#Gudang - ...' di Ready dan upload masing-masing ke Channel yang sama persis")
    parser.add_argument("--target-kind", default="channel", choices=["channel", "topic"], help="Arahkan preset/folder ke Channel Privat '#Gudang - ...' (default: channel) atau Topik Supergroup '#Gudang [TD]' (topic)")
    parser.add_argument("--channel-name", default="", help="Cari channel tujuan di registry berdasarkan nama (misal: --channel-name 'Donghua 3D')")
    parser.add_argument("--chat", type=int, default=None, help=f"Target Telegram Channel/Supergroup ID (default otomatis sesuai preset atau {DEFAULT_TARGET_CHAT})")
    parser.add_argument("--topic", type=int, default=None, help=f"Target Topic ID (untuk supergroup forum, default: {DEFAULT_TOPIC_ID}; otomatis 0 untuk channel broadcast)")
    parser.add_argument("--topic-name", default="", help="Cari dan pilih topik berdasarkan nama (misal: --topic-name 'NSFW Pict' atau 'Twitter')")
    parser.add_argument("--list-topics", action="store_true", help="Tampilkan seluruh daftar topik forum di grup target lalu keluar")
    parser.add_argument("--select-topic", "-i", "--interactive", action="store_true", help="Pilih topik secara interaktif dari daftar sebelum proses upload dimulai")
    parser.add_argument("--limit", type=int, default=DEFAULT_BATCH_LIMIT, help=f"Maksimal media per running (default: {DEFAULT_BATCH_LIMIT})")
    parser.add_argument("--album-size", type=int, default=DEFAULT_ALBUM_SIZE, help=f"Banyak media per album visual (default: {DEFAULT_ALBUM_SIZE})")
    parser.add_argument("--accounts", default="", help="Pilih akun tertentu dipisahkan koma (default: seluruh akun aktif)")
    parser.add_argument("--strategy", default="round_robin", choices=["round_robin", "failover_only"], help="Strategi multi-akun (default: round_robin)")
    parser.add_argument("--mode", default="auto_raw", choices=["auto_raw", "all_document", "transcode"], help="Mode pengiriman media: 'auto_raw' (default: JPG/MP4 kolase visual, PNG/lainnya Dokumen Asli uncompressed), 'all_document' (semua dokumen asli), 'transcode' (convert non-standar ke JPEG)")
    parser.add_argument("--dry-run", action="store_true", help="Simulasi tanpa benar-benar upload dan hapus file")

    args = parser.parse_args()
    try:
        sys.exit(asyncio.run(run_uploader(args)))
    except KeyboardInterrupt:
        print("\n[CANCELLED] Dihentikan oleh pengguna.")
        sys.exit(0)

if __name__ == "__main__":
    main()
