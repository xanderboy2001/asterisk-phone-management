"""Unit tests for atomic writes, safe copies, and config backups."""

import os
import re
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pytest_mock import MockerFixture

from asterisk_phone_management.core import files
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.core.files import (
    atomic_write_bytes,
    atomic_write_text,
    backup_config_file,
    copy_file_safe,
)


def test_copy_file_safe_success(tmp_path: Path) -> None:
    """Verify copy file safe success."""
    src = tmp_path / "asterisk_phone_management.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("test content", encoding="utf-8")

    copy_file_safe(src, dst)

    assert dst.exists()
    assert dst.read_text(encoding="utf-8") == "test content"


def test_copy_file_safe_missing_source(tmp_path: Path) -> None:
    """Verify a missing source is named; the TFTP directory isn't blamed."""
    src = tmp_path / "missing.txt"

    with pytest.raises(AsteriskCliError) as excinfo:
        copy_file_safe(src, tmp_path / "dst.txt")

    message = str(excinfo.value)
    assert str(src) in message
    assert "tftp" not in message.lower()


def test_copy_file_safe_missing_destination_directory(tmp_path: Path) -> None:
    """Verify copy file safe missing destination directory."""
    src = tmp_path / "src.txt"
    src.write_text("data", encoding="utf-8")
    dst = tmp_path / "no-such-dir" / "dst.txt"

    with pytest.raises(AsteriskCliError) as excinfo:
        copy_file_safe(src, dst)

    message = str(excinfo.value)
    assert str(dst.parent) in message


def test_copy_file_safe_same_file(tmp_path: Path) -> None:
    """Verify copy file safe same file."""
    src = tmp_path / "same.txt"
    src.write_text("test content", encoding="utf-8")

    with pytest.raises(
        AsteriskCliError, match="Source and destination paths point"
    ):
        copy_file_safe(src, src)


def test_copy_file_safe_permission_error(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify copy file safe permission error."""
    src = tmp_path / "asterisk_phone_management.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("test_content", encoding="utf-8")

    mocker.patch(
        "shutil.copyfile", side_effect=PermissionError("Permission denied")
    )

    with pytest.raises(
        AsteriskCliError, match="Permission denied accessing source"
    ):
        copy_file_safe(src, dst)


def test_copy_file_safe_os_error(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify copy file safe os error."""
    src = tmp_path / "asterisk_phone_management.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("test_content", encoding="utf-8")

    mocker.patch("shutil.copyfile", side_effect=OSError("System error"))

    with pytest.raises(
        AsteriskCliError, match="System error during file copy"
    ):
        copy_file_safe(src, dst)


def test_backup_config_file_success(
    mock_asterisk_env: dict[str, Path],
) -> None:
    """Verify backup config file success."""
    sip_conf = mock_asterisk_env["sip_conf"]
    backup_dir = mock_asterisk_env["backup_dir"]

    backup_path = backup_config_file(sip_conf)

    assert backup_path.exists()
    assert backup_path.parent == backup_dir
    assert backup_path.name.startswith("sip.conf_")


def test_backup_config_file_permission_error(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify backup config file permission error."""
    config_file = tmp_path / "sip.conf"
    config_file.write_text("data", encoding="utf-8")
    mocker.patch.object(
        Path, "mkdir", side_effect=PermissionError("Permission denied")
    )

    with pytest.raises(
        AsteriskCliError, match="Permission denied creating backup directory"
    ):
        backup_config_file(config_file)


def _temp_files(directory: Path) -> list[Path]:
    """Return leftover atomic-write temp files in a directory.

    Args:
        directory: The directory to check.

    Returns:
        Any hidden ``.tmp`` files left behind.
    """
    return list(directory.glob(".*.tmp"))


def test_atomic_write_text_replaces_contents(tmp_path: Path) -> None:
    """Verify the file ends up with exactly the new contents."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")

    atomic_write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "new\n"


def test_atomic_write_text_keeps_permissions(tmp_path: Path) -> None:
    """Verify the replaced file keeps the original file's mode."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    target.chmod(0o640)

    atomic_write_text(target, "new\n")

    assert target.stat().st_mode & 0o777 == 0o640


def test_atomic_write_text_keeps_owner(tmp_path: Path) -> None:
    """Verify the replaced file keeps the original file's owner and group."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    before = target.stat()

    atomic_write_text(target, "new\n")

    after = target.stat()
    assert (after.st_uid, after.st_gid) == (before.st_uid, before.st_gid)


def test_atomic_write_text_leaves_no_temp_file(tmp_path: Path) -> None:
    """Verify a successful write cleans up after itself."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")

    atomic_write_text(target, "new\n")

    assert _temp_files(tmp_path) == []


def test_atomic_write_text_failed_rename_keeps_original(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify a failed rename leaves the original and no temp file."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    mocker.patch.object(Path, "replace", side_effect=OSError("disk full"))

    with pytest.raises(OSError, match="disk full"):
        atomic_write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "old\n"
    assert _temp_files(tmp_path) == []


def test_atomic_write_text_failed_write_keeps_original(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify a failed flush to disk leaves the original and no temp file."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    mocker.patch(
        "asterisk_phone_management.core.files.os.fsync",
        side_effect=OSError("I/O error"),
    )

    with pytest.raises(OSError, match="I/O error"):
        atomic_write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "old\n"
    assert _temp_files(tmp_path) == []


def test_atomic_write_text_failed_chown_keeps_original(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify that if the owner can't be copied, nothing is replaced."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    mocker.patch(
        "asterisk_phone_management.core.files.os.chown",
        side_effect=PermissionError("not root"),
    )

    with pytest.raises(PermissionError, match="not root"):
        atomic_write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "old\n"
    assert _temp_files(tmp_path) == []


def test_atomic_write_text_cleans_up_on_ctrl_c(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Ctrl+C mid-write still removes the temp file."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    mocker.patch.object(Path, "replace", side_effect=KeyboardInterrupt)

    with pytest.raises(KeyboardInterrupt):
        atomic_write_text(target, "new\n")

    assert target.read_text(encoding="utf-8") == "old\n"
    assert _temp_files(tmp_path) == []


def test_atomic_write_text_follows_symlink(tmp_path: Path) -> None:
    """Writing through a symlink updates the real file and keeps the link."""
    real = tmp_path / "real.conf"
    real.write_text("old\n", encoding="utf-8")
    link = tmp_path / "link.conf"
    link.symlink_to(real)

    atomic_write_text(link, "new\n")

    assert link.is_symlink()
    assert real.read_text(encoding="utf-8") == "new\n"


def test_atomic_write_text_readers_never_see_partial_file(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Until the rename, the original file still has its full contents."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")
    seen: list[str] = []
    real_replace = Path.replace

    def _check_then_replace(self: Path, other: Path) -> Path:
        """Record the target contents, then perform the real replace.

        Args:
            self: The file whose text will be replaced.
            other: The new file.

        Returns:
            The path returned by the real ``Path.replace``.
        """
        seen.append(target.read_text(encoding="utf-8"))
        return real_replace(self, other)

    mocker.patch.object(Path, "replace", _check_then_replace)

    atomic_write_text(target, "new\n")

    assert seen == ["old\n"]
    assert target.read_text(encoding="utf-8") == "new\n"


def test_atomic_write_bytes_writes_exact_bytes(tmp_path: Path) -> None:
    """Bytes are written unchanged, including CRLF and non-UTF-8 data."""
    target = tmp_path / "sip.conf"
    target.write_text("old\n", encoding="utf-8")

    atomic_write_bytes(target, b"a\r\n\xe9\n")

    assert target.read_bytes() == b"a\r\n\xe9\n"
    assert list(tmp_path.glob(".*.tmp")) == []


# --- F-11: backups are owner-only ---


@pytest.fixture
def open_umask() -> Generator[None]:
    """Run with the common server umask 022, then restore the old one.

    Yields:
        None.
    """
    old = os.umask(0o022)
    try:
        yield
    finally:
        os.umask(old)


@pytest.mark.usefixtures("open_umask")
def test_backup_is_owner_only(tmp_path: Path) -> None:
    """Verify a new backup and its directory are readable only by the owner."""
    conf = tmp_path / "voicemail.conf"
    conf.write_bytes(b"1001 => 1234,John\n")
    conf.chmod(0o640)

    backup = backup_config_file(conf)

    assert backup.stat().st_mode & 0o777 == 0o600
    assert backup.parent.stat().st_mode & 0o777 == 0o700
    assert backup.read_bytes() == conf.read_bytes()


@pytest.mark.usefixtures("open_umask")
def test_backup_tightens_existing_directory(tmp_path: Path) -> None:
    """Verify an existing world-readable backup directory is restricted."""
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir()
    backup_dir.chmod(0o755)
    old_backup = backup_dir / "sip.conf_old"
    old_backup.write_text("secret=old\n", encoding="utf-8")
    conf = tmp_path / "sip.conf"
    conf.write_text("secret=new\n", encoding="utf-8")

    backup_config_file(conf)

    assert backup_dir.stat().st_mode & 0o777 == 0o700


def test_backup_name_includes_microseconds(tmp_path: Path) -> None:
    """Backups made in the same second get different names."""
    conf = tmp_path / "sip.conf"
    conf.write_text("x\n", encoding="utf-8")

    backup = backup_config_file(conf)

    assert re.fullmatch(
        r"sip\.conf_\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2}\.\d{6}", backup.name
    )


def test_backup_never_overwrites(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify that if a backup name is already taken, the old backup is kept."""
    conf = tmp_path / "sip.conf"
    conf.write_text("new\n", encoding="utf-8")
    fixed = datetime(2026, 1, 1, 12, 0, 0, 123456, tzinfo=UTC)
    fake_datetime = mocker.patch.object(files, "datetime")
    fake_datetime.now.return_value = fixed
    first = backup_config_file(conf)
    first.write_text("original backup\n", encoding="utf-8")

    with pytest.raises(AsteriskCliError, match="already exists"):
        backup_config_file(conf)

    assert first.read_text(encoding="utf-8") == "original backup\n"


def test_backup_missing_source_leaves_nothing(tmp_path: Path) -> None:
    """Verify a missing source raises and leaves no empty backup behind."""
    with pytest.raises(AsteriskCliError, match="file not found"):
        backup_config_file(tmp_path / "missing.conf")

    assert list((tmp_path / "backup").iterdir()) == []


def test_backup_failed_copy_leaves_nothing(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    """Verify a copy that fails partway removes the partial backup."""
    conf = tmp_path / "sip.conf"
    conf.write_text("x\n", encoding="utf-8")
    mocker.patch.object(
        files.shutil, "copyfileobj", side_effect=OSError("disk full")
    )

    with pytest.raises(AsteriskCliError, match="disk full"):
        backup_config_file(conf)

    assert list((tmp_path / "backup").iterdir()) == []
