import os
import shutil
from pathlib import Path

import pytest
from orjson import orjson

import utils
from cj_process.cj_analysis import annotate_coordinator_events, load_coinjoins_from_file
from cj_process.parse_dumplings import (
    annotate_wasabi2_coordinator_flows, wasabi2_coordinator_map,
    wasabi2_extract_other_pools, wasabi2_extract_pools_destroys_data,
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


def test_wasabi2_split_includes_zksnacks_and_preserves_its_intervals(tmp_path):
    root = tmp_path / 'run'
    scanner = root / 'Scanner'
    protocol = scanner / 'wasabi2'
    protocol.mkdir(parents=True)
    zk = scanner / 'wasabi2_zksnacks'
    kruw = scanner / 'wasabi2_kruw'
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
    (scanner / 'wasabi2_others' / 'txid_coord_discovered_renamed.json').write_text('{"kruw":["k"]}')
    (scanner / 'wasabi2_kruw_wallet_predictions.json').write_text('{"k":7}')
    april = zk / '2024-04-01 00-00-00--2024-05-01 00-00-00_unknown-static-100-1utxo'
    april.mkdir()
    (april / 'coinjoin_tx_info.json').write_bytes(orjson.dumps({'coinjoins': {'early': txs['early']}, 'postmix': {}}))

    def split(selection):
        utils.run_parse_dumplings('ww2', 'split_coordinators',
                                  f"MIX_IDS={selection!r};interval_stop_date='2024-05-31 23:59:59.000'", root)

    split(['zksnacks', 'kruw'])
    assert orjson.loads((zk / 'coordinator_flows.json').read_bytes()) == {
        'from_others': 1000, 'to_others': 3188646, 'by_coordinator': {'kruw': {'from': 1000, 'to': 3188646}}}
    kruw_flows = {'from_others': 3188646, 'to_others': 1000,
                  'by_coordinator': {'zksnacks': {'from': 3188646, 'to': 1000}}}
    assert orjson.loads((kruw / 'coordinator_flows.json').read_bytes()) == kruw_flows
    saved = orjson.loads((april / 'coinjoin_tx_info.json').read_bytes())
    assert saved['postmix'] == {}
    assert saved['coinjoins']['early']['outputs']['104'] == dict(
        txs['early']['outputs']['104'], coordinator_event_type='MIX_REMIX_TO_OTHER_COORDINATOR', to_coordinator='kruw')
    month = next(kruw.glob('2024-05-*/coinjoin_tx_info.json'))
    assert orjson.loads(month.read_bytes())['coinjoins']['k']['num_wallets_predicted'] == 7
    assert orjson.loads(month.read_bytes())['coinjoins']['k']['inputs']['1'] == dict(
        txs['k']['inputs']['1'], coordinator_event_type='MIX_REMIX_FROM_OTHER_COORDINATOR', from_coordinator='zksnacks')
    assert (protocol / 'coinjoin_tx_info.json').read_bytes() == original

    # A split from before the TXID index still knows the peer, even with only Kruw selected.
    (zk / 'txids.json').rename(zk / 'txids.saved')
    split(['kruw'])
    assert orjson.loads((kruw / 'coordinator_flows.json').read_bytes()) == kruw_flows
    (zk / 'false_cjtxs.json').write_text('{"manual":["early"]}')
    split(['kruw'])
    assert orjson.loads((kruw / 'coordinator_flows.json').read_bytes()) == {
        'from_others': 0, 'to_others': 1000, 'by_coordinator': {'zksnacks': {'from': 0, 'to': 1000}}}
    assert orjson.loads(month.read_bytes())['coinjoins']['k']['inputs']['1'] == txs['k']['inputs']['1']
    split(['zksnacks'])
    assert orjson.loads((april / 'coinjoin_tx_info.json').read_bytes())['coinjoins']['early'] == txs['early']


def test_wasabi2_split_without_a_saved_zksnacks_pool(tmp_path):
    root = tmp_path / 'run'
    scanner = root / 'Scanner'
    protocol = scanner / 'wasabi2'
    others = scanner / 'wasabi2_others'
    kruw = scanner / 'wasabi2_kruw'
    protocol.mkdir(parents=True)
    others.mkdir()
    coin = {'mix_event_type': 'MIX_REMIX', 'value': 3188646, 'address': 'one', 'burn_time': 462984}
    txs = {
        'early': {'broadcast_time': '2024-04-30 20:00:00.000', 'inputs': {},
                  'outputs': {'104': dict(coin, spend_by_tx='vin_k_1')}},
        'k': {'broadcast_time': '2024-05-06 04:36:24.000', 'inputs': {'1': dict(coin, spending_tx='vout_early_104')},
              'outputs': {}},
    }
    for tx in txs.values():
        tx.update(is_cjtx=True, broadcast_time_virtual=tx['broadcast_time'])
    (protocol / 'coinjoin_tx_info.json').write_bytes(orjson.dumps({'coinjoins': txs}))
    (protocol / 'false_cjtxs.json').write_text('{}')
    (others / 'txid_coord_discovered_renamed.json').write_text('{"kruw":["k"]}')
    stop = "interval_stop_date='2024-05-31 23:59:59.000'"

    with pytest.raises(FileNotFoundError, match='process_dumplings'):
        utils.run_parse_dumplings('ww2', 'split_coordinators', stop + ";MIX_IDS=['kruw','zksnacks']", root)
    assert not kruw.exists()

    for options in (stop, stop + ";MIX_IDS=['kruw']"):
        utils.run_parse_dumplings('ww2', 'split_coordinators', options, root)
        assert not (scanner / 'wasabi2_zksnacks').exists()
        assert orjson.loads((kruw / 'coordinator_flows.json').read_bytes()) == {
            'from_others': 3188646, 'to_others': 0, 'by_coordinator': {'zksnacks': {'from': 3188646, 'to': 0}}}
        month = next(kruw.glob('2024-05-*/coinjoin_tx_info.json'))
        assert orjson.loads(month.read_bytes())['coinjoins']['k']['inputs']['1']['from_coordinator'] == 'zksnacks'


def test_wasabi2_pool_remixes(tmp_path):
    pool = tmp_path / 'wasabi2_x'
    pool.mkdir()
    (pool / 'false_cjtxs.json').write_text('{"manual":["fp"]}')
    coin = {'mix_event_type': 'MIX_REMIX', 'value': 70, 'burn_time': 7200, 'burn_time_cjtxs': 3}
    txs = {
        'a': {'inputs': {'0': dict(coin, spending_tx='vout_y_0')},
              'outputs': {'0': dict(coin, spend_by_tx='vin_b_0'),
                          '1': dict(coin, spend_by_tx='vin_fp_0', value=40)}},
        'b': {'inputs': {'0': dict(coin, spending_tx='vout_a_0')}, 'outputs': {}},
        'fp': {'inputs': {'0': dict(coin, spending_tx='vout_a_1', value=40)}, 'outputs': {}},
        'y': {'inputs': {}, 'outputs': {'0': dict(coin, spend_by_tx='vin_a_0')}},
    }
    mapping = {'x': ['a', 'b', 'fp'], 'y': ['y']}
    split = wasabi2_extract_other_pools(['x', 'y'], {'coinjoins': txs}, str(tmp_path), '', mapping)
    assert split['wasabi2_x']['num_cjtxs'] == 3
    assert orjson.loads((pool / 'coinjoin_tx_info.json').read_bytes())['coinjoins']['a'] == txs['a']
    assert not (pool / 'coordinator_flows.json').exists()

    coordinators = wasabi2_coordinator_map(str(tmp_path), txs, mapping)
    for name in split:
        annotate_wasabi2_coordinator_flows(tmp_path / name, coordinators)

    x = orjson.loads((pool / 'coinjoin_tx_info.json').read_bytes())['coinjoins']
    y = orjson.loads((tmp_path / 'wasabi2_y' / 'coinjoin_tx_info.json').read_bytes())['coinjoins']
    assert x['a']['inputs']['0'] == dict(
        txs['a']['inputs']['0'], coordinator_event_type='MIX_REMIX_FROM_OTHER_COORDINATOR', from_coordinator='y')
    assert y['y']['outputs']['0'] == dict(
        txs['y']['outputs']['0'], coordinator_event_type='MIX_REMIX_TO_OTHER_COORDINATOR', to_coordinator='x')
    assert x['a']['outputs'] == txs['a']['outputs']
    assert x['fp'] == txs['fp']
    assert 'coordinator_event_type' not in txs['a']['inputs']['0']
    assert orjson.loads((pool / 'coordinator_flows.json').read_bytes()) == {
        'from_others': 70, 'to_others': 0, 'by_coordinator': {'y': {'from': 70, 'to': 0}}}
    assert orjson.loads((tmp_path / 'wasabi2_y' / 'coordinator_flows.json').read_bytes()) == {
        'from_others': 0, 'to_others': 70, 'by_coordinator': {'x': {'from': 0, 'to': 70}}}


def test_wasabi2_pool_respects_peer_filters_even_when_only_one_pool_is_saved(tmp_path):
    peer = tmp_path / 'wasabi2_y'
    peer.mkdir()
    (peer / 'false_cjtxs.json').write_text('{"manual":["fp"]}')
    inputs = {txid: {'value': 1, 'mix_event_type': 'MIX_REMIX', 'spending_tx': f'vout_{txid}_0'}
              for txid in ['b', 'fp', 'unknown', 'absent']}
    txs = {'a': {'inputs': inputs, 'outputs': {}}, 'b': {}, 'fp': {}, 'unknown': {}}
    mapping = {'x': ['a'], 'y': ['b', 'fp', 'absent'], 'unattributed': ['unknown']}
    wasabi2_extract_other_pools(['x'], {'coinjoins': txs}, str(tmp_path), '', mapping)
    pool = tmp_path / 'wasabi2_x'
    annotate_wasabi2_coordinator_flows(pool, wasabi2_coordinator_map(str(tmp_path), txs, mapping))
    saved = orjson.loads((pool / 'coinjoin_tx_info.json').read_bytes())['coinjoins']['a']['inputs']
    assert [key for key, value in saved.items() if 'coordinator_event_type' in value] == ['b']
    assert orjson.loads((pool / 'coordinator_flows.json').read_bytes()) == {
        'from_others': 1, 'to_others': 0, 'by_coordinator': {'y': {'from': 1, 'to': 0}}}


def test_wasabi2_shared_and_local_exclusions_apply_to_both_ends(tmp_path):
    groups = {'x': ['a', 'b', 'c'], 'y': ['d', 'e'], 'zksnacks': ['z']}
    ids = {'a', 'b', 'c', 'd', 'e', 'z'}
    for name, excluded in [('wasabi2', ['z']), ('wasabi2_others', ['a']), ('wasabi2_x', ['b', 'd'])]:
        (tmp_path / name).mkdir()
        (tmp_path / name / 'false_cjtxs.json').write_bytes(orjson.dumps({'manual': excluded}))
    (tmp_path / 'wasabi2_x' / 'false_cjtxs.json.extra').write_text('{"manual":["c"]}')
    assert wasabi2_coordinator_map(str(tmp_path), ids, groups) == {'d': 'y', 'e': 'y'}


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
