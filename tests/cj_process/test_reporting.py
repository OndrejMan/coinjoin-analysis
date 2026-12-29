import json

import pytest

from cj_process import cj_analysis, reporting
from cj_process.cj_visualize import plot_mix_liquidity


def test_native_filter_reads_exact_files_and_honors_short_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(cj_analysis, "PERF_USE_COMPACT_CJTX_STRUCTURE", False)
    monkeypatch.setattr(cj_analysis, "PERF_USE_SHORT_TXID", False)
    a, b = "a" * 64, "b" * 64
    (tmp_path / "false_cjtxs.json").write_text(json.dumps({"manual": [a]}))
    (tmp_path / "false_cjtxs.json.reviewed").write_text(json.dumps({"other": [a, b]}))
    (tmp_path / "false_cjtxs.json_backup").write_text("ignored")
    (tmp_path / "coinjoin_tx_info.json").write_text(
        json.dumps({"coinjoins": dict.fromkeys([a, b, "kept"], {"is_cjtx": True, "inputs": {}, "outputs": {}})})
    )
    assert set(cj_analysis.load_false_cjtxs(tmp_path)) == {a, b}
    assert cj_analysis.load_false_cjtxs_from_file(tmp_path / "false_cjtxs.json.reviewed") == [a, b]
    filtered = cj_analysis.load_coinjoins_from_file(tmp_path, None, True)
    assert list(filtered["coinjoins"]) == ["kept"]
    monkeypatch.setattr(cj_analysis, "PERF_USE_SHORT_TXID", True)
    assert set(cj_analysis.load_false_cjtxs(tmp_path)) == {a[:16], b[:16]}


def test_invalid_filter_cannot_silently_exclude_part_of_a_transaction_id(tmp_path):
    source = tmp_path / "false_cjtxs.json"
    source.write_text('{"manual":"abc"}')
    with pytest.raises(ValueError, match="manual"):
        cj_analysis.load_false_cjtxs(tmp_path)


def test_liquidity_uses_both_friend_types_and_preserves_cutoff_and_carry():
    def coin(amount, event, **extra):
        return {"value": amount, "mix_event_type": event, **extra}

    tx = {
        "txid": "test",
        "relative_order": 0,
        "block_index": 0,
        "broadcast_time": "2026-01-01 00:00:00.000",
        "inputs": {
            "0": coin(10, "MIX_ENTER"),
            "1": coin(8, "MIX_REMIX_FRIENDS"),
            "2": coin(4, "MIX_REMIX_FRIENDS_WW1"),
            "3": coin(9, "MIX_REMIX", coordinator_event_type=reporting.FROM_COORDINATOR),
        },
        "outputs": {
            "0": coin(3, "MIX_LEAVE", burn_time=1, is_standard_denom=False),
            "1": coin(5, "MIX_LEAVE", burn_time=2, is_standard_denom=True),
            "2": coin(7, "MIX_STAY"),
        },
    }
    data = {"coinjoins": {"test": tx}}
    curves = plot_mix_liquidity("ww2", data, (2, 1, 3, 4, 0), {}, 0, None, leave_time_cutoff_seconds=2)
    assert curves == ([16], [8], [9], [23], [])
    summary = cj_analysis.print_liquidity_summary(data["coinjoins"], "ww2")
    assert summary["total_friends_inputs_value"] == 12 / 100_000_000
    assert summary["total_leaving_outputs_value"] == 8 / 100_000_000
    assert reporting.liquidity_flow(tx["inputs"].values(), [], by_coordinator=True).inflow == 31
