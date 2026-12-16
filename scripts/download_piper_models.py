import hashlib
import os
import sys
import tempfile
import tomllib
import urllib.request
from pathlib import Path
from urllib.parse import quote


CHUNK_SIZE = 1024 * 1024  # 1 MiB

def sha256_file(path: str | Path) -> str:
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def voice_path(voice: dict) -> Path:
    directory = Path(
        voice["revision"],
        voice["language"],
        voice["locale"],
        voice["speaker"],
        voice["quality"],
    )

    return directory / f"{voice['locale']}-{voice['speaker']}-{voice['quality']}.onnx"


def warn_unset_sha256(id: str, model_name: str, actual_sha256: str) -> None:
    t = "config" if model_name.endswith("json") else "model"
    print(f"WARNING: {t}_sha256 not set for {id}, it must be set to {actual_sha256.lower()}")


def download_verified(
    id: str,
    base_url: str,
    path: str,
    target_dir: Path,
    expected_sha256: str,
) -> None:

    model_name = path.rsplit('/', 1)[-1]
    destination = target_dir / model_name
    url = f"{base_url}/{quote(path)}"
    if destination.exists():
        actual_sha256 = sha256_file(destination)
        if not expected_sha256:
            warn_unset_sha256(id, model_name, actual_sha256)
            return
        elif actual_sha256.lower() == expected_sha256.lower():
            print(f"Already downloaded: {destination}")
            return

    print(f"Downloading {model_name} from {url} ...")
    with tempfile.NamedTemporaryFile(
            dir=destination.parent,
            prefix=f".{destination.name}",
            suffix=".tmp",
            delete=False) as temporary:
        temporary_path = Path(temporary.name)

        try:
            digest = hashlib.sha256()
            with urllib.request.urlopen(url) as response:
                while chunk := response.read(CHUNK_SIZE):
                    temporary.write(chunk)
                    digest.update(chunk)
            actual_sha256 = digest.hexdigest()
            if not expected_sha256:
                warn_unset_sha256(id, model_name, actual_sha256)
            elif actual_sha256.lower() != expected_sha256.lower():
                raise ValueError(f"SHA-256 mismatch for {url}")

            temporary.flush()
            os.fsync(temporary.fileno())
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise
    os.replace(temporary_path, destination)
    print(f"Downloaded: {destination}")

def download_voice(manifest: dict, voice: dict, target_dir: Path) -> None:
    base_url = manifest["repository"]["base_url"].rstrip("/")
    model_path = voice_path(voice)

    id = voice["id"]
    download_verified(
        id,
        base_url,
        f"{model_path}",
        target_dir,
        voice["model_sha256"],
    )

    download_verified(
        id,
        base_url,
        f"{model_path}.json",
        target_dir,
        voice["config_sha256"],
    )


project_root = Path(__file__).resolve().parent.parent
manifest_path = project_root / "resources" / "piper" / "manifest.toml"
target_dir = project_root / "resources" / "piper"

with manifest_path.open("rb") as f:
    manifest = tomllib.load(f)

for voice in manifest["voices"]:
    try:
        download_voice(manifest, voice, target_dir)
    except Exception as e:   # noqa: BLE001
        print(f"Error: Failed to download the model for {voice['id']}: {e}", file=sys.stderr)
