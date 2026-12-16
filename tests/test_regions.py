"""Regional settings for the sticks: the lists, the Reticulum configuration each region gives, and a region that
does not belong to a stick's role refused."""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "escrima"))
import regions as R                                  # noqa: E402


def test_meshcore_presets_are_meshcore_s_own_list():
    mc = R.meshcore()
    usa = next(r for r in mc if r["name"] == "USA")
    assert usa["settings"] == {"frequency_hz": 910_525_000, "bandwidth_hz": 62_500, "spreading_factor": 7, "coding_rate": 5}
    assert all(R.in_band(r["settings"]["frequency_hz"]) for r in mc)


def test_reticulum_config_for_each_region(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCRIMA_DATA", str(tmp_path))
    import escrimad as E
    for r in R.RETICULUM:
        text = E.RT_CONFIG.format(sockets="/run/s", state="/data/s", port=14242, **r["settings"])
        assert "band = %s" % r["settings"]["band"] in text and "frequency = %d" % r["settings"]["frequency"] in text and "{" not in text


def test_a_region_must_belong_to_the_stick_s_role(tmp_path, monkeypatch):
    monkeypatch.setenv("ESCRIMA_DATA", str(tmp_path))
    import importlib, escrimad as E
    importlib.reload(E)
    esc = E.Escrima()
    esc.reconcile = lambda: None                     # no sticks here: only the choices are checked
    esc.assign("S1", "reticulum")
    esc.assign("S1", None, region="eu868")
    assert esc.state["sticks"]["S1"]["region"] == "eu868"
    import pytest
    with pytest.raises(ValueError):
        esc.assign("S1", None, region="usa")         # a MeshCore preset, not a Reticulum one
    esc.assign("S1", "meshcore")
    assert "region" not in esc.state["sticks"]["S1"]  # a new role starts without the old role's region
    esc.assign("S1", None, region="usa")
    assert esc.state["sticks"]["S1"]["region"] == "usa"
