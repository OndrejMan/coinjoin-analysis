import os
import shutil
from pathlib import Path

from orjson import orjson

import utils
from cj_process.cj_analysis import annotate_coordinator_events, load_coinjoins_from_file
from cj_process.parse_dumplings import (
    wasabi2_coordinator_map, wasabi2_extract_pools_destroys_data,
)

TESTS = Path(__file__).resolve().parent.parent # …/repo/tests
REPO_ROOT = TESTS.parent                       # …/repo
DATA = REPO_ROOT / "data"                      # …/repo/data
TEMP_DUMPLINGS = REPO_ROOT.parent / "temp_dumplings"


def test_wasabi2_pool_keeps_protocol_remixes():
    coin = {'mix_event_type': 'MIX_REMIX', 'value': 70, 'burn_time': 7200,
            'burn_time_cjtxs': 5, 'burn_time_cjtxs_relative': 3, 'burn_time_cjtxs_as_mined': 4}
    txs = {'a': {'inputs': {'0': dict(coin, spending_tx='vout_other_0')},
                 'outputs': {'0': dict(coin, spend_by_tx='vin_nextmonth_0'),
                             '1': dict(coin, spend_by_tx='vin_missing_0')}}}

    liquidity = annotate_coordinator_events(txs, {'a': 'x', 'nextmonth': 'x', 'other': 'y'})

    assert liquidity.coinjoins['a']['inputs']['0'] == dict(
        coin, spending_tx='vout_other_0', coordinator_event_type='MIX_REMIX_FROM_OTHER_COORDINATOR',
        from_coordinator='y')
    assert txs['a']['inputs']['0'] == dict(coin, spending_tx='vout_other_0')
    assert liquidity.coinjoins['a']['outputs'] == txs['a']['outputs']
    assert liquidity.flows == {'from_others': 70, 'to_others': 0}
    assert liquidity.by_coordinator == {'y': {'from': 70, 'to': 0}}
    assert annotate_coordinator_events(liquidity.coinjoins, {'a': 'x', 'other': 'y'}) == liquidity
    reassigned = annotate_coordinator_events(liquidity.coinjoins, {'a': 'x', 'other': 'z'})
    assert reassigned.coinjoins['a']['inputs']['0']['from_coordinator'] == 'z'
    assert reassigned.by_coordinator == {'z': {'from': 70, 'to': 0}}
    same = annotate_coordinator_events(liquidity.coinjoins, {'a': 'x', 'other': 'x'})
    assert same.coinjoins == txs
    assert same.flows == {'from_others': 0, 'to_others': 0}
    assert same.by_coordinator == {}


def test_wasabi2_sums_multiple_peers_and_upgrades_existing_labels():
    coin = {'mix_event_type': 'MIX_REMIX', 'value': 70}
    txs = {'a': {'inputs': {'0': dict(coin, spending_tx='vout_z_0'),
                            '1': dict(coin, spending_tx='vout_z_1', value=30),
                            '2': dict(coin, spending_tx='vout_m_0')},
                 'outputs': {'0': dict(coin, spend_by_tx='vin_next_0',
                                       coordinator_event_type='MIX_REMIX_TO_OTHER_COORDINATOR')}}}
    mapping = {'a': 'kruw', 'z': 'zksnacks', 'm': 'mega', 'next': 'mega'}
    result = annotate_coordinator_events(txs, mapping)
    assert result.flows == {'from_others': 170, 'to_others': 70}
    assert result.by_coordinator == {'zksnacks': {'from': 100, 'to': 0}, 'mega': {'from': 70, 'to': 70}}
    assert result.coinjoins['a']['outputs']['0']['to_coordinator'] == 'mega'
    assert 'to_coordinator' not in txs['a']['outputs']['0']


def test_wasabi2_split_includes_zksnacks(tmp_path):
    root = tmp_path / 'run'
    scanner = root / 'Scanner'
    protocol = scanner / 'wasabi2'
    protocol.mkdir(parents=True)
    zk = scanner / 'wasabi2_zksnacks'
    coin = {'mix_event_type': 'MIX_REMIX', 'value': 3188646, 'address': 'one', 'burn_time': 462984}
    back = dict(coin, value=1000, address='two', burn_time=3600)
    txs = {
        'early': {'broadcast_time': '2024-04-30 20:00:00.000', 'inputs': {},
                  'outputs': {'104': dict(coin, spend_by_tx='vin_k_1')}},
        'k': {'broadcast_time': '2024-05-06 04:36:24.000', 'inputs': {'1': dict(coin, spending_tx='vout_early_104')},
              'outputs': {'0': dict(back, spend_by_tx='vin_late_0')}},
        'late': {'broadcast_time': '2024-05-06 05:36:24.000',
                 'inputs': {str(i): {'mix_event_type': 'MIX_ENTER'} for i in range(150)}, 'outputs': {}},
    }
    txs['late']['inputs']['0'] = dict(back, spending_tx='vout_k_0')
    for tx in txs.values():
        tx.update(is_cjtx=True, broadcast_time_virtual=tx['broadcast_time'])
    original = orjson.dumps({'coinjoins': txs})
    (protocol / 'coinjoin_tx_info.json').write_bytes(original)
    (protocol / 'false_cjtxs.json').write_text('{}')
    wasabi2_extract_pools_destroys_data(orjson.loads(original), str(scanner), '', '2024-06-01 00:00:00.000')
    assert orjson.loads((zk / 'txids.json').read_bytes()) == ['early', 'late']
    assert wasabi2_coordinator_map(str(scanner), txs, {'kruw': ['k']}) == {
        'early': 'zksnacks', 'k': 'kruw', 'late': 'zksnacks'}


def test_joinmarket_filter_false_positives():
    source_zip = os.path.abspath(os.path.join(TESTS, "fixtures", "jm_filter_false_positives.zip"))
    extract_dir = TEMP_DUMPLINGS
    target_zip = os.path.abspath(f"{extract_dir}/dumplings.zip")

    # Prepare test data from zip file
    utils.prepare_from_zip_file(extract_dir, source_zip, target_zip)

    returncode = utils.run_parse_dumplings("jm", "process_dumplings", None, extract_dir)
    assert returncode == 0, f"Expected returncode 0, got {returncode}"

    expected_num_cjtxs = 6
    with open(os.path.join(extract_dir, "Scanner", "joinmarket_all", "coinjoin_tx_info.json"), "r") as file:
        coinjoins = orjson.loads(file.read())
        assert len(coinjoins['coinjoins']) == expected_num_cjtxs, f"Expected {expected_num_cjtxs} coinjoins, got {len(coinjoins['coinjoins'])}"
