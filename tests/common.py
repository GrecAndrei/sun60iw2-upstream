"""What the tests share. They use no card, serial port or raw device."""

import hashlib
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DTS = ROOT / "arch/arm64/boot/dts/allwinner"
DTB = "sun60i-a733-orangepi-4-pro.dtb"
RELEASE = "7.2.9-test"


def load(path):
    """Import a script of this repository."""
    name = Path(path).stem.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def executable(path, text):
    path.write_text(text)
    path.chmod(0o755)


def write_metadata(directory, label):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "modules.order").write_text(
        "drivers/net/wireless/aicsemi/aic8800/aic8800_core.o\n"
        "drivers/net/wireless/aicsemi/aic8800/aic8800_sdio.o\n")
    (directory / "modules.builtin").write_text(f"kernel/drivers/{label}.ko\n")
    (directory / "modules.builtin.modinfo").write_bytes(f"{label}.alias=test\0".encode())
