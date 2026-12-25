"""Liquidity classification of emulated runs.

The spent outpoint (txid, vout) identifies each remix or postmix spend even when
several outputs have the same address and value.
"""

import json

import pytest

from cj_process import parse_cj_logs
from cj_process.cj_analysis import (
    analyze_input_out_liquidity,
    compute_link_between_inputs_and_outputs,
    remove_link_between_inputs_and_outputs,
    update_spend_by_reference,
)
from cj_process.cj_structs import MIX_EVENT_TYPE, MIX_PROTOCOL
from cj_process.cj_visualize import plot_mix_liquidity
from cj_process.emulation_postmix import (
    assign_emulation_spend_references,
    build_emulation_postmix,
)

CJ_A = "a" * 64
CJ_B = "b" * 64
POSTMIX = "c" * 64
FUNDING = "d" * 64


def emulated_coinjoins():
    return {
        CJ_A: {
            "txid": CJ_A,
            "broadcast_time": "2026-10-05 12:00:00.000",
            "inputs": {"0": {"address": "fresh-a", "value": 300000, "txid": FUNDING, "vout": 0}},
            "outputs": {
                "0": {"address": "remixed", "value": 100000},
                "1": {"address": "left", "value": 100000},
                "2": {"address": "stayed", "value": 99000},
            },
        },
        CJ_B: {
            "txid": CJ_B,
            "broadcast_time": "2026-10-05 12:10:00.000",
            "inputs": {
                "0": {"address": "remixed", "value": 100000, "txid": CJ_A, "vout": 0},
                "1": {"address": "fresh-b", "value": 100000, "txid": FUNDING, "vout": 1},
            },
            "outputs": {
                "0": {"address": "b-out-0", "value": 99500},
                "1": {"address": "b-out-1", "value": 99500},
            },
        },
    }


def raw_block_txs():
    def vout(n, btc, address):
        return {"n": n, "value": btc, "scriptPubKey": {"address": address}}

    return {
        CJ_A: {
            "txid": CJ_A,
            "mine_time": "2026-10-05 12:00:00.000",
            "vin": [{"txid": FUNDING, "vout": 0}],
            "vout": [vout(0, 0.001, "remixed"), vout(1, 0.001, "left"), vout(2, 0.00099, "stayed")],
        },
        CJ_B: {
            "txid": CJ_B,
            "mine_time": "2026-10-05 12:10:00.000",
            "vin": [{"txid": CJ_A, "vout": 0}, {"txid": FUNDING, "vout": 1}],
            "vout": [vout(0, 0.000995, "b-out-0"), vout(1, 0.000995, "b-out-1")],
        },
        POSTMIX: {
            "txid": POSTMIX,
            "mine_time": "2026-10-05 12:30:00.000",
            "vin": [{"txid": CJ_A, "vout": 1}],
            "vout": [vout(0, 0.00099, "external")],
        },
        FUNDING: {
            "txid": FUNDING,
            "mine_time": "2026-10-05 11:00:00.000",
            "vin": [{"coinbase": "00"}],
            "vout": [vout(0, 0.003, "fresh-a"), vout(1, 0.001, "fresh-b")],
        },
    }


def classify(tmp_path):
    coinjoins = emulated_coinjoins()
    postmix = build_emulation_postmix(coinjoins, raw_block_txs())
    compute_link_between_inputs_and_outputs(coinjoins, list(coinjoins))
    assign_emulation_spend_references(coinjoins, postmix)
    analyze_input_out_liquidity(str(tmp_path), coinjoins, postmix, {}, MIX_PROTOCOL.WASABI2)
    return coinjoins, postmix


def test_postmix_contains_only_spends_of_coinjoin_outputs():
    postmix = build_emulation_postmix(emulated_coinjoins(), raw_block_txs())

    assert list(postmix) == [POSTMIX]
    assert postmix[POSTMIX]["broadcast_time"] == "2026-10-05 12:30:00.000"
    assert postmix[POSTMIX]["inputs"]["0"] == {
        "spending_tx": f"vout_{CJ_A}_1",
        "value": 100000,
        "address": "left",
    }
    assert postmix[POSTMIX]["outputs"]["0"] == {"value": 99000, "address": "external"}


def test_outputs_are_classified_by_their_spender(tmp_path):
    coinjoins, _ = classify(tmp_path)
    outputs = coinjoins[CJ_A]["outputs"]

    assert outputs["0"]["mix_event_type"] == MIX_EVENT_TYPE.MIX_REMIX.name
    assert outputs["1"]["mix_event_type"] == MIX_EVENT_TYPE.MIX_LEAVE.name
    assert outputs["1"]["burn_time"] == 30 * 60
    assert outputs["2"]["mix_event_type"] == MIX_EVENT_TYPE.MIX_STAY.name
    assert {output["mix_event_type"] for output in coinjoins[CJ_B]["outputs"].values()} == {
        MIX_EVENT_TYPE.MIX_STAY.name
    }


@pytest.mark.parametrize("key", [int, str], ids=["fresh", "json"])
def test_reused_address_does_not_inflate_liquidity(tmp_path, key):
    raw = raw_block_txs()
    # A pays two identical outputs. B spends A:0 and reuses the address, while a payment spends A:1.
    raw[CJ_A]["vout"][1]["scriptPubKey"]["address"] = "remixed"
    raw[CJ_B]["vout"][0]["scriptPubKey"]["address"] = "remixed"
    coinjoins = {}
    for txid in (CJ_A, CJ_B):
        tx = parse_cj_logs.extract_tx_info(txid, raw, allow_rpc=False)
        tx["broadcast_time"] = raw[txid]["mine_time"]
        coinjoins[txid] = tx
    parse_cj_logs.optimize_txvalue_info({"coinjoins": coinjoins})
    postmix = build_emulation_postmix(coinjoins, raw)
    if key is str:
        coinjoins = json.loads(json.dumps(coinjoins))

    compute_link_between_inputs_and_outputs(coinjoins, list(coinjoins))
    assign_emulation_spend_references(coinjoins, postmix)
    analyze_input_out_liquidity(str(tmp_path), coinjoins, postmix, {}, MIX_PROTOCOL.WASABI2)

    curve = plot_mix_liquidity("emulation", {"coinjoins": coinjoins}, (0, 0, 0, 0, 0), {}, 0, None)[0]
    assert curve == [200000, 300000]
    assert coinjoins[CJ_B]["inputs"][key(0)]["spending_tx"] == (CJ_A, key(0))
    assert coinjoins[CJ_A]["outputs"][key(0)]["spend_by_tx"] == f"vin_{CJ_B}_0"
    assert coinjoins[CJ_A]["outputs"][key(1)]["spend_by_tx"] == f"vin_{POSTMIX}_0"


@pytest.mark.parametrize("source", [{"txid": FUNDING, "vout": 0}, {"txid": CJ_A, "vout": 99}])
def test_unmatched_outpoint_never_falls_back_to_address(source):
    coinjoins = emulated_coinjoins()
    tx_input = coinjoins[CJ_B]["inputs"]["0"]
    tx_input.update(source)
    output = coinjoins[CJ_A]["outputs"]["0"]
    output["spend_by_tx"] = f"vin_{CJ_B}_0"
    remove_link_between_inputs_and_outputs(coinjoins)
    compute_link_between_inputs_and_outputs(coinjoins, list(coinjoins))
    assign_emulation_spend_references(coinjoins, {})
    assert "spending_tx" not in tx_input
    assert "spend_by_tx" not in output


@pytest.mark.parametrize("key", [int, str], ids=["fresh", "json"])
def test_remix_and_postmix_references_use_the_spending_input(key):
    coinjoins = emulated_coinjoins()
    for record in coinjoins.values():
        for side in ("inputs", "outputs"):
            record[side] = {key(index): item for index, item in record[side].items()}
    postmix = build_emulation_postmix(coinjoins, raw_block_txs())
    compute_link_between_inputs_and_outputs(coinjoins, list(coinjoins))

    assign_emulation_spend_references(coinjoins, postmix)

    outputs = coinjoins[CJ_A]["outputs"]
    assert outputs[key(0)]["spend_by_tx"] == f"vin_{CJ_B}_0"
    assert outputs[key(0)]["spend_by_txid"] == (CJ_B, key(0))
    assert outputs[key(1)]["spend_by_tx"] == f"vin_{POSTMIX}_0"
    assert "spend_by_txid" not in outputs[key(1)]
    assert "spend_by_tx" not in outputs[key(2)]


def test_update_spend_by_reference_counts_only_resolved_outputs():
    coinjoins = emulated_coinjoins()
    inputs = {
        "0": {"spending_tx": f"vout_{FUNDING}_0"},
        "1": {"spending_tx": (CJ_A, 1)},
        "2": {"spending_tx": f"vout_{CJ_A}_99"},
    }

    assert update_spend_by_reference({POSTMIX: {"inputs": inputs}}, coinjoins) == 1
    assert coinjoins[CJ_A]["outputs"]["1"]["spend_by_tx"] == f"vin_{POSTMIX}_1"


def test_inputs_keep_their_enter_and_remix_classification(tmp_path):
    coinjoins, _ = classify(tmp_path)

    assert coinjoins[CJ_A]["inputs"]["0"]["mix_event_type"] == MIX_EVENT_TYPE.MIX_ENTER.name
    assert coinjoins[CJ_B]["inputs"]["0"]["mix_event_type"] == MIX_EVENT_TYPE.MIX_REMIX.name
    assert coinjoins[CJ_B]["inputs"]["1"]["mix_event_type"] == MIX_EVENT_TYPE.MIX_ENTER.name


@pytest.mark.parametrize(
    ("cutoff", "expected"),
    [(1800, [300000, 400000]), (3600, [200000, 300000])],
)
def test_liquidity_cutoff_uses_exported_spending_time(tmp_path, cutoff, expected):
    coinjoins, postmix = classify(tmp_path)

    result = plot_mix_liquidity(
        "emulation", {"coinjoins": coinjoins, "postmix": postmix},
        (0, 0, 0, 0, 0), {}, 0, None, leave_time_cutoff_seconds=cutoff,
    )

    assert result[0] == [200000, 300000]
    assert result[3] == expected
