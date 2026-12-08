"""Static security checks for the integration package."""

from __future__ import annotations

import json
import re
from pathlib import Path

PACKAGE = Path(__file__).parents[1] / "custom_components" / "mycloud"
FORBIDDEN = re.compile(
    r"\b(eval|exec|__import__|subprocess|os\.system|os\.popen|pickle)\b"
)
SCHEME_DECLARATIONS = {
    'SCHEME = "http://"',
    'HTTPS_SCHEME = "https://"',
}


def test_manifest_has_no_external_requirements():
    """The NAS client is vendored, so no runtime package is installed."""
    manifest = json.loads((PACKAGE / "manifest.json").read_text())
    assert manifest.get("requirements", []) == []


def test_no_dangerous_dynamic_code():
    """The package does not execute code or spawn processes."""
    for path in PACKAGE.rglob("*.py"):
        content = path.read_text()
        assert not FORBIDDEN.search(content), path


def test_no_hardcoded_network_endpoints():
    """All traffic is built from the user-configured NAS host."""
    for path in PACKAGE.rglob("*.py"):
        for line in path.read_text().splitlines():
            if path.name == "wdnas.py" and line.strip() in SCHEME_DECLARATIONS:
                # The WD firmware exposes the same API over HTTP and HTTPS.
                # These are the only scheme declarations in the package and
                # every request is built from the configured host.
                continue
            assert "http://" not in line, path
            assert "https://" not in line, path


def test_no_credentials_in_log_calls():
    """Log messages never interpolate the password."""
    for path in PACKAGE.rglob("*.py"):
        for line in path.read_text().splitlines():
            if "_LOGGER." in line:
                assert "PASSWORD" not in line, path
                assert "password" not in line.lower(), path


def test_config_flow_translations_include_the_https_option():
    """The HTTPS checkbox is documented in the source and both translations."""
    strings = json.loads((PACKAGE / "strings.json").read_text())
    for language in ("en", "it"):
        translations = json.loads(
            (PACKAGE / "translations" / f"{language}.json").read_text()
        )
        for source in (strings, translations):
            for step in ("user", "reconfigure"):
                config_step = source["config"]["step"][step]
                assert "https" in config_step["data"]
                assert "https" in config_step["data_description"]


def test_vendored_client_keeps_license_and_provenance():
    """The vendored client ships the upstream MIT notice."""
    notices = (PACKAGE / "THIRD_PARTY_NOTICES.md").read_text()
    assert "MIT License" in notices
    assert "Copyright (c) 2019 - 2024  Joakim Sørensen @ludeeus" in notices
    assert "wdnas_client" in notices

    source = (PACKAGE / "wdnas.py").read_text()
    assert "MIT License" in source
    assert "@ludeeus" in source


def test_no_external_wdnas_imports():
    """Every integration module uses the vendored client."""
    for path in PACKAGE.rglob("*.py"):
        content = path.read_text()
        assert "from wdnas_client" not in content, path
        assert "import wdnas_client" not in content, path


def test_min_ha_version_is_declared_in_hacs_not_manifest():
    """Hassfest rejects min_ha_version, so the minimum lives in hacs.json."""
    manifest = json.loads((PACKAGE / "manifest.json").read_text())
    assert "min_ha_version" not in manifest

    hacs = json.loads((Path(__file__).parents[1] / "hacs.json").read_text())
    assert hacs["homeassistant"] == "2026.8.0"


def test_root_license_is_gplv3():
    """The repository root ships the GNU GPLv3 license text."""
    license_text = (Path(__file__).parents[1] / "LICENSE").read_text()
    assert "GNU GENERAL PUBLIC LICENSE" in license_text
    assert "Version 3" in license_text
