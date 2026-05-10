import os
import sys
import zipfile
import asyncio
import shutil
import tempfile
import traceback
import logging
import atexit
from pathlib import Path

# ── version ───────────────────────────────────────────────────────────────────
VERSION = 1

COGS_DIR   = Path("cogs")
ASSETS_ZIP = Path("assets.zip")
LOG_FILE   = Path("logs.nmbl")

GITHUB = "https://github.com/nyxgoober/nimble"
TITLE  = "{ Nimble Discord Self-Bot }"

COL_TITLE = 6
COL_LEVEL = 9

_log_handle = None

def _log_open():
    global _log_handle
    _log_handle = open(LOG_FILE, "w", encoding="utf-8")
    _log_handle.write(f"Starting Nimble with Python {sys.version}\n")
    _log_handle.write("─" * 60 + "\n")
    _log_handle.flush()

def log(title: str, level: str, message: str):
    line = f"{title:<{COL_TITLE}} | {level:<{COL_LEVEL}} - {message}"
    print(line)
    if _log_handle:
        _log_handle.write(line + "\n")
        _log_handle.flush()

def crash(message: str, exc: BaseException | None = None):
    log("MAIN", "critical", message)
    tb = ""
    if exc:
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    body = (
        "\n@! CRASH !@\n"
        "An error that Nimble couldn't handle occured and it can't keep on running.\n"
        f"Logs saved to {LOG_FILE}\n"
        "If this is an issue related to Nimble, open an issue in GitHub.\n"
        f"{GITHUB}\n"
        f"\nTraceback (if any): {message}\n"
        + tb
    )
    print(body)
    if _log_handle:
        _log_handle.write(body + "\n")
        _log_handle.flush()
        _log_handle.close()
    sys.exit(1)

class _FileHandler(logging.Handler):
    def emit(self, record):
        if _log_handle:
            _log_handle.write(self.format(record) + "\n")
            _log_handle.flush()

_discord_logger = logging.getLogger("discord")
_discord_logger.setLevel(logging.INFO)
_discord_logger.addHandler(_FileHandler())

_log_open()
print(f"\n{TITLE} {GITHUB}\n")

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

TOKEN    = os.getenv("DISCORD_TOKEN")
GROQ_KEY = os.getenv("GROQ_API_KEY")

if not TOKEN:
    crash("Enviroment variable TOKEN not set")

if not GROQ_KEY:
    log("MAIN", "warn", "Enviroment variable GROQ not set")
    _unload_ai = True
else:
    _unload_ai = False

try:
    import urllib.request
    with urllib.request.urlopen("https://nimble-version.patchednexus.win/", timeout=5) as r:
        latest = int(r.read().decode().strip())
    diff = abs(latest - VERSION)
    if VERSION < latest:
        log("MAIN", "updater", f"Your build of Nimble is behind by {diff}. Yours: v{VERSION} Latest: v{latest}")
    elif VERSION > latest:
        log("MAIN", "updater", f"How are you running a future version of Nimble? Latest is behind by {diff}")
except Exception:
    pass

if not COGS_DIR.exists():
    if not ASSETS_ZIP.exists():
        crash(
            "No assets found!",
            FileNotFoundError("neither assets.zip or prebuilt cogs folder were found")
        )
    log("MAIN", "operation", "Decompressing assets..")
    try:
        with zipfile.ZipFile(ASSETS_ZIP, "r") as z:
            z.extractall(".")
        log("MAIN", "info", "Decompression successful!")
        ASSETS_ZIP.unlink()
        log("MAIN", "info", "Deleted archive!")
    except Exception as e:
        crash("Failed to decompress assets.zip", e)

# ── .nmb loader ───────────────────────────────────────────────────────────────
_tmp_dir = Path(tempfile.mkdtemp(prefix=".nimble_"))

def _cleanup_tmp():
    shutil.rmtree(_tmp_dir, ignore_errors=True)

atexit.register(_cleanup_tmp)

def _stage_nmb(path: Path) -> str:
    category = path.parent.name
    dest_dir = _tmp_dir / category
    dest_dir.mkdir(exist_ok=True)
    init = dest_dir / "__init__.py"
    if not init.exists():
        init.touch()
    shutil.copy2(path, dest_dir / (path.stem + ".py"))
    return f"{category}.{path.stem}"

# ── cog discovery & conversion ────────────────────────────────────────────────
def discover_cogs():
    nmb_paths = []
    foreign   = []

    for path in sorted(COGS_DIR.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix == ".nmb":
            nmb_paths.append(path)
        elif path.suffix == ".py" and path.stem != "__init__":
            foreign.append(path)

    if foreign:
        log("COG", "info", f"Non-Nimble cogs found, converting.. ({len(foreign)})")
        for fp in foreign:
            dest = fp.with_suffix(".nmb")
            shutil.move(str(fp), str(dest))
            log("COG", "convert", f"{fp.parent.name}/{fp.name}")
            nmb_paths.append(dest)

    if str(_tmp_dir) not in sys.path:
        sys.path.insert(0, str(_tmp_dir))

    return [(p, _stage_nmb(p)) for p in sorted(nmb_paths)]

try:
    import discord
    from discord.ext import commands
except ImportError as e:
    crash("discord.py-self is not installed", e)

bot = commands.Bot(command_prefix="nim!", self_bot=True)

@bot.event
async def on_ready():
    log("BOT", "logged in", f"as @{bot.user}")
    log("MAIN", "operation", "Nimble successfully loaded!")

@bot.event
async def on_message(message):
    await bot.process_commands(message)

async def main():
    cogs = discover_cogs()

    if _unload_ai:
        log("MAIN", "info", "Unloading AI cogs")
        cogs = [(p, m) for p, m in cogs if not m.endswith("utilities.ai")]
        log("COG", "unload", "utilities/ai")

    async with bot:
        for path, module in cogs:
            short = f"{path.parent.name}/{path.stem}.nmb"
            try:
                await bot.load_extension(module)
                log("COG", "load", short)
            except Exception as e:
                log("COG", "warn", f"failed to load {short}: {e}")
        try:
            await bot.start(TOKEN)
        except discord.LoginFailure as e:
            crash("Invalid Discord token", e)
        except Exception as e:
            crash("Unexpected error during bot runtime", e)

asyncio.run(main())