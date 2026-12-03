"""Unit tests for phone lookups from search results."""

from collections.abc import Callable
from pathlib import Path

import pytest

from asterisk_phone_management.core.constants import (
    CallForwardingDefinition,
)
from asterisk_phone_management.core.exceptions import AsteriskCliError
from asterisk_phone_management.schemas.models import ConfigMatch
from asterisk_phone_management.services.lookup import (
    get_call_forwarding_config,
    get_caller_id_from_ext,
    get_ext_from_mac,
    get_mac_from_ext,
)

FORWARD_USER = CallForwardingDefinition(
    name="Buzz Lightyear", extension="1001", forwarding_number="15555550100"
)


@pytest.fixture
def forwarding_conf(
    mock_asterisk_env: dict[str, Path],
) -> Path:
    """Use the test extensions.conf.

    Returns:
        The test extensions.conf path.
    """
    return mock_asterisk_env["ext_conf"]


def test_get_call_forwarding_config_found(forwarding_conf: Path) -> None:
    """Verify the single line containing the forwarding number is returned."""
    forwarding_conf.write_text(
        "[default]\n"
        "exten => 1001,1,Dial(SIP/SEP112233445566,14,t)"
        ";&SIP/15555550100@cisco_vg\n",
        encoding="utf-8",
    )
    match = get_call_forwarding_config(FORWARD_USER)
    assert match.line_number == 2
    assert "15555550100" in match.matched_text


@pytest.mark.usefixtures("forwarding_conf")
def test_get_call_forwarding_config_not_found() -> None:
    """No line with the forwarding number raises."""
    with pytest.raises(AsteriskCliError, match="Could not find any matches"):
        get_call_forwarding_config(FORWARD_USER)


def test_get_call_forwarding_config_multiple(
    forwarding_conf: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """More than one candidate line raises and logs each one."""
    line = "exten => 1001,1,Dial(SIP/SEP1,14,t);&SIP/15555550100@cisco_vg\n"
    forwarding_conf.write_text("[default]\n" + line + line, encoding="utf-8")
    with pytest.raises(AsteriskCliError, match="Multiple matches found"):
        get_call_forwarding_config(FORWARD_USER)
    assert caplog.text.count("15555550100") >= 2


def test_get_mac_from_ext_success(mock_asterisk_env: dict[str, Path]) -> None:
    """Verify get mac from ext success."""
    ext_match = ConfigMatch(
        file_path=mock_asterisk_env["ext_conf"],
        line_number=1,
        matched_text="exten => 1001,1,Dial(SIP/SEP112233445566,14,t)",
    )
    sip_match = ConfigMatch(
        file_path=mock_asterisk_env["sip_conf"],
        line_number=1,
        matched_text="[SEP112233445566](phone)",
    )
    xml_match = ConfigMatch(
        file_path=mock_asterisk_env["existing_xml"],
        line_number=1,
        matched_text="<featureLabel>1001</featureLabel>",
    )

    assert get_mac_from_ext([ext_match]) == "112233445566"
    assert get_mac_from_ext([sip_match]) == "112233445566"
    assert get_mac_from_ext([xml_match]) == "112233445566"


def test_get_mac_from_ext_failure(tmp_path: Path) -> None:
    """Verify get mac from ext failure."""
    invalid_match = ConfigMatch(
        file_path=tmp_path / "sip.conf",
        line_number=1,
        matched_text="no mac here",
    )
    with pytest.raises(
        AsteriskCliError, match="Could not determine MAC address"
    ):
        get_mac_from_ext([invalid_match])


def test_get_ext_from_mac_success(mock_asterisk_env: dict[str, Path]) -> None:
    """Verify get ext from mac success."""
    xml_match = ConfigMatch(
        file_path=mock_asterisk_env["existing_xml"],
        line_number=1,
        matched_text="<name>SEP112233445566</name>",
    )
    ext_match = ConfigMatch(
        file_path=mock_asterisk_env["ext_conf"],
        line_number=1,
        matched_text="exten => 1001,1,Dial(SIP/SEP112233445566,14,t)",
    )

    assert get_ext_from_mac([xml_match]) == "1001"
    assert get_ext_from_mac([ext_match]) == "1001"


def test_get_ext_from_mac_failure(tmp_path: Path) -> None:
    """Verify get ext from mac failure."""
    invalid_match = ConfigMatch(
        file_path=tmp_path / "extensions.conf",
        line_number=1,
        matched_text="no exten here",
    )
    with pytest.raises(
        AsteriskCliError, match="Could not determine extension"
    ):
        get_ext_from_mac([invalid_match])


def test_get_caller_id_from_ext_success(
    mock_asterisk_env: dict[str, Path],
) -> None:
    """Test get_caller_id_from_ext extracts caller ID from sip.conf."""
    sip_conf = mock_asterisk_env["sip_conf"]
    sip_conf.write_text(
        '[general]\n[SEP112233445566](phone)\ncallerid="John Doe" <1001>\n',
        encoding="utf-8",
    )
    match = ConfigMatch(
        file_path=sip_conf,
        line_number=4,
        matched_text='callerid="John Doe" <1001>',
    )
    result = get_caller_id_from_ext([match])
    assert result == '"John Doe" <1001>'


def test_get_caller_id_from_ext_failure(tmp_path: Path) -> None:
    """Test get_caller_id_from_ext raises when no caller ID directive found."""
    invalid_match = ConfigMatch(
        file_path=tmp_path / "sip.conf",
        line_number=1,
        matched_text="[general]",
    )
    with pytest.raises(
        AsteriskCliError, match="Could not determine caller ID"
    ):
        get_caller_id_from_ext([invalid_match])


def test_get_ext_from_mac_ignores_longer_extension(tmp_path: Path) -> None:
    """Verify a five-digit extension isn't cut down to its first four digits."""
    match = ConfigMatch(
        file_path=tmp_path / "extensions.conf",
        line_number=1,
        matched_text="exten => 10012,1,Dial(SIP/SEP112233445566,14,t)",
    )
    with pytest.raises(
        AsteriskCliError, match="Could not determine extension"
    ):
        get_ext_from_mac([match])


@pytest.mark.parametrize(
    "lookup",
    [get_mac_from_ext, get_ext_from_mac],
    ids=["mac", "ext"],
)
def test_lookup_from_xml_without_required_tag(
    tmp_path: Path,
    lookup: Callable[[list[ConfigMatch]], str],
) -> None:
    """Verify a .cnf.xml without the required phone value cannot resolve a lookup."""
    xml = tmp_path / "SEP112233445566.cnf.xml"
    xml.write_text("<device></device>", encoding="utf-8")
    match = ConfigMatch(file_path=xml, line_number=1, matched_text="")

    with pytest.raises(AsteriskCliError):
        lookup([match])


def test_lookup_from_unreadable_xml(tmp_path: Path) -> None:
    """Verify a .cnf.xml that disappeared after the search is reported clearly."""
    match = ConfigMatch(
        file_path=tmp_path / "SEP112233445566.cnf.xml",
        line_number=1,
        matched_text="",
    )
    with pytest.raises(AsteriskCliError, match="Could not read phone config"):
        get_mac_from_ext([match])


def test_get_mac_from_ext_skips_unusable_matches(
    mock_asterisk_env: dict[str, Path],
) -> None:
    """Verify matches without a MAC are skipped until one has it."""
    xml = mock_asterisk_env["tftp_dir"] / "SEP999999999999.cnf.xml"
    xml.write_text("<device></device>\n", encoding="utf-8")
    matches = [
        ConfigMatch(
            file_path=mock_asterisk_env["ext_conf"],
            line_number=3,
            matched_text="exten => 1001,n,Voicemail(1001,u)",
        ),
        ConfigMatch(file_path=xml, line_number=1, matched_text=""),
        ConfigMatch(
            file_path=mock_asterisk_env["vm_conf"],
            line_number=2,
            matched_text="1001 = 1234, John Doe",
        ),
        ConfigMatch(
            file_path=mock_asterisk_env["sip_conf"],
            line_number=3,
            matched_text="[SEP112233445566](phone)",
        ),
    ]

    assert get_mac_from_ext(matches) == "112233445566"
