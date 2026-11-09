"""Hardened ZIP extraction. Extracted content is never executed here."""
import stat
import zipfile
from pathlib import Path, PurePosixPath


class UnsafeArchive(ValueError):
    pass


BLOCKED_NAMES = {".git"}


def _check_name(name: str) -> PurePosixPath:
    if "\\" in name or "\x00" in name:
        raise UnsafeArchive(f"Illegal characters in entry name: {name!r}")
    p = PurePosixPath(name)
    if p.is_absolute() or (p.parts and ":" in p.parts[0]):
        raise UnsafeArchive(f"Absolute path in archive: {name!r}")
    if ".." in p.parts:
        raise UnsafeArchive(f"Path traversal in archive: {name!r}")
    return p


def safe_extract(zip_path: Path, dest: Path, *, max_total_bytes: int, max_entries: int,
                 max_file_bytes: int | None = None, max_ratio: int = 200) -> int:
    """Extract zip_path into dest. Returns number of files written. Raises UnsafeArchive."""
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    max_file_bytes = max_file_bytes or max_total_bytes
    try:
        zf = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise UnsafeArchive("File is not a valid ZIP archive") from exc
    with zf:
        infos = zf.infolist()
        if len(infos) > max_entries:
            raise UnsafeArchive(f"Archive has too many entries ({len(infos)} > {max_entries})")
        declared = sum(i.file_size for i in infos)
        if declared > max_total_bytes:
            raise UnsafeArchive("Archive would extract to more than the allowed size")
        # Validate everything before writing anything.
        for info in infos:
            rel = _check_name(info.filename)
            if info.flag_bits & 0x1:
                raise UnsafeArchive("Encrypted entries are not supported")
            mode = info.external_attr >> 16
            if mode and (stat.S_ISLNK(mode) or stat.S_ISCHR(mode) or stat.S_ISBLK(mode)
                         or stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)):
                raise UnsafeArchive(f"Special file or symlink not allowed: {info.filename!r}")
            if info.file_size > max_file_bytes:
                raise UnsafeArchive(f"Entry too large: {info.filename!r}")
            if info.compress_size and info.file_size / info.compress_size > max_ratio and info.file_size > 1_000_000:
                raise UnsafeArchive(f"Suspicious compression ratio (possible ZIP bomb): {info.filename!r}")
            if any(part in BLOCKED_NAMES for part in rel.parts):
                raise UnsafeArchive("Embedded .git directories are not allowed")
        written_total = 0
        files = 0
        for info in infos:
            rel = _check_name(info.filename)
            target = (dest / rel).resolve()
            if dest != target and dest not in target.parents:
                raise UnsafeArchive(f"Path escapes workspace: {info.filename!r}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            # Count real bytes: declared sizes in headers can lie.
            with zf.open(info) as src, open(target, "wb") as out:
                file_written = 0
                while chunk := src.read(64 * 1024):
                    file_written += len(chunk)
                    written_total += len(chunk)
                    if file_written > max_file_bytes or written_total > max_total_bytes:
                        raise UnsafeArchive("Archive exceeds size limits while extracting")
                    out.write(chunk)
            target.chmod(0o644)  # never keep executable bits
            files += 1
    return files
