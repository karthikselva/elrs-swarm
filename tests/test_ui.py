"""UI controller: channel safety and the blind-write catalogs (no hardware)."""

import pytest

from elrs_swarm import catalog, crsf, params, ui


@pytest.fixture
def ctl(tmp_path, monkeypatch):
    monkeypatch.setattr(ui, "SENT_FILE", tmp_path / "sent.json")
    return ui.Controller()


def test_starts_safe(ctl):
    ch = ctl.channels
    assert ch[ui.THROTTLE_CH] == crsf.CH_MIN and ch[ui.ARM_CH] == crsf.CH_MIN
    assert ch[0] == ch[1] == ch[3] == crsf.CH_MID and not ctl.armed


def test_arm_needs_props_off_and_low_throttle(ctl):
    with pytest.raises(ValueError):
        ctl.arm(True, props_off=False)
    ctl.set_channels({2: 1400})
    with pytest.raises(ValueError):
        ctl.arm(True, props_off=True)
    ctl.set_channels({2: 1000})
    ctl.arm(True, props_off=True)
    assert ctl.armed and ctl.channels[ui.ARM_CH] == crsf.CH_MAX


def test_sliders_cannot_set_arm_channel(ctl):
    ctl.set_channels({4: 2000})
    assert ctl.channels[ui.ARM_CH] == crsf.CH_MIN


def test_kill_resets_everything(ctl):
    ctl.set_channels({0: 1800, 2: 1000, 9: 2000})
    ctl.arm(True, props_off=True)
    ctl.make_safe("test")
    assert not ctl.armed and ctl.channels == ui.safe_channels()


@pytest.mark.parametrize("table", [catalog.VANTAC_LITE_TX_410, catalog.BETAFPV_LITE_RX_410])
def test_catalog_ids_are_sequential_and_parents_exist(table):
    ids = [p.id for p in table]
    assert ids == list(range(1, len(table) + 1))
    folders = {p.id for p in table if p.type == params.FOLDER}
    assert all(p.parent == 0 or p.parent in folders for p in table)
    for p in table:
        p.to_dict()  # no value yet must still serialise


def test_catalog_key_entries():
    tx = {p.name: p for p in catalog.VANTAC_LITE_TX_410}
    assert tx["Bind"].id == 19 and tx["Enable Rx WiFi"].id == 17 and tx["Packet Rate"].id == 1
    assert tx["Max Power"].options[4] == "250"
    rx = {p.name: p for p in catalog.BETAFPV_LITE_RX_410}
    assert rx["Protocol"].options[0] == "CRSF" and rx["Enter Bind Mode"].id == 9
