from click.testing import CliRunner

from fixos.cli.fix_cmd import apply_preserve_ide_profile, auto_cmd

DEFAULTS = {
    "clean_jetbrains": True,
    "clean_user_cache": True,
    "clean_build_cache": True,
    "clean_projects_old": True,
    "clean_trash": True,
    "clean_services": False,
    "clean_tmp": True,
}


def test_preserve_ide_profile_disables_ide_state_and_enables_services():
    result = apply_preserve_ide_profile(DEFAULTS)

    assert result["clean_jetbrains"] is False
    assert result["clean_user_cache"] is False
    assert result["clean_build_cache"] is False
    assert result["clean_projects_old"] is False
    assert result["clean_trash"] is False
    assert result["clean_services"] is True
    assert result["clean_tmp"] is True


def test_preserve_ide_profile_does_not_mutate_input():
    values = dict(DEFAULTS)

    apply_preserve_ide_profile(values)

    assert values == DEFAULTS


def test_preserve_ide_profile_respects_explicit_flags():
    values = {
        **DEFAULTS,
        "clean_services": False,
        "clean_user_cache": True,
    }

    result = apply_preserve_ide_profile(values, {"clean_services", "clean_user_cache"})

    assert result["clean_services"] is False
    assert result["clean_user_cache"] is True
    assert result["clean_jetbrains"] is False


def test_auto_help_exposes_preserve_ide_profile():
    result = CliRunner().invoke(auto_cmd, ["--help"])

    assert result.exit_code == 0
    assert "--preserve-ide" in result.output
