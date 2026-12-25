"""The coordinator log parser reads both the 2.0-2.6 format and the 2.7+ format (Wasabi 2.8.5)."""

from unittest import mock

from cj_process import parse_cj_logs

TX1 = '345386611e7a4543524a3c7fa27f14d511fbb70b1b8786d777b19fb265e95558'
TX2 = '0019bbe770de6f376c11a87f4260efefebc8aa75c88e0ede2c08763cbbcb5e16'
ROUND1 = 'dee277ed8fd5d1af24bf09126818b3cec362f52f9fc4323474c2ec5075454d1a'

LEGACY_LOG = (
    f"2023-10-07 11:00:56.723 [43] INFO\tArena.CreateRoundsAsync (500)\tRound ({ROUND1}): Created round with parameters: MaxSuggestedAmount:'43000' BTC.\n"
    f"2023-10-07 11:04:56.723 [43] INFO\tArena.StepTransactionSigningPhaseAsync (374)\tRound ({ROUND1}): Successfully broadcast the coinjoin: {TX1}.\n"
)

# Lines as WalletWasabi.Coordinator v2.8.5 writes them (Arena.cs, LateResponseLoggerFilter.cs).
CURRENT_LOG = (
    "2026-12-03 16:04:48.486 [ 1] INF | StartupTask.cs:22              | Wasabi Coordinator\n"
    "2026-12-03 16:08:49.085 [ 9] INF | Arena.cs:476                   | Round 67287d1e: Created new round.\n"
    f"2026-12-03 16:12:29.187 [23] INF | Arena.cs:277                   | Round 67287d1e: Trying to broadcast coinjoin.\n"
    f"2026-12-03 16:12:29.205 [23] INF | Arena.cs:311                   | Round 67287d1e: Successfully broadcast the coinjoin: {TX1}.\n"
    f"2026-12-03 16:13:00.000 [ 7] INF | Arena.cs:461                   | Blame Round c05a3b73: Created from round {ROUND1}.\n"
    f"2026-12-03 16:15:00.000 [ 7] INF | Arena.cs:311                   | Blame Round c05a3b73: Successfully broadcast the coinjoin: {TX2}.\n"
    "2026-12-03 16:16:49.305 [21] INF | Arena.cs:476                   | Round 31b1de67: Created new round.\n"
    "2026-12-03 16:18:49.397 [ 7] INF | Arena.cs:125                   | Round 31b1de67: Not enough inputs (1) in InputRegistration phase. The minimum is (5).\n"
    f"2026-12-03 16:15:51.370 [29] INF | LateResponseLoggerFilter.cs:18 | Request 'ConfirmConnection' missing the phase 'InputRegistration,ConnectionConfirmation' ('00:00:00' timeout) by '739952.16:14:51.3675125'. Round id '67287d1e{'0' * 56}'.\n"
    "2026-12-03 15:34:56.649 [ 7] WRN | Arena.cs:337                   | Round 1aeef9d4: Signing phase failed with timed out after 60 seconds.\n"
    "2026-12-03 15:34:56.650 [ 7] INF | Arena.cs:407                   | Round 1aeef9d4: Removed 2 alices, because they didn't sign. Remaining: 9\n"
)


def parse(tmp_path, text):
    log = tmp_path / 'Logs.txt'
    log.write_text(text, encoding='utf-8')
    with mock.patch.object(parse_cj_logs, 'extract_tx_info', side_effect=lambda txid, *_a, **_k: {'txid': txid}):
        return parse_cj_logs.parse_backend_coinjoin_logs(str(log), {}, allow_rpc=False), log


def test_legacy_coordinator_log_still_parses(tmp_path):
    coinjoins, _ = parse(tmp_path, LEGACY_LOG)
    assert list(coinjoins) == [TX1]
    assert coinjoins[TX1]['round_id'] == ROUND1
    assert coinjoins[TX1]['round_start_time'] == '2023-10-07 11:00:56.723'


def test_current_coordinator_log_finds_standard_and_blame_rounds(tmp_path):
    coinjoins, _ = parse(tmp_path, CURRENT_LOG)
    assert sorted(coinjoins) == sorted([TX1, TX2])
    assert coinjoins[TX1]['round_id'] == '67287d1e'
    assert coinjoins[TX1]['round_start_time'] == '2026-12-03 16:08:49.085'
    assert coinjoins[TX1]['broadcast_time'] == '2026-12-03 16:12:29.205'
    assert coinjoins[TX1]['is_blame_round'] is False
    assert coinjoins[TX2]['round_id'] == 'c05a3b73'
    assert coinjoins[TX2]['is_blame_round'] is True


def test_current_coordinator_log_errors_use_the_short_round_id(tmp_path):
    coinjoins, log = parse(tmp_path, CURRENT_LOG)
    rounds = parse_cj_logs.parse_coinjoin_errors({'coinjoins': coinjoins}, str(log))['rounds']
    types = {round_id: [entry['type'] for entry in value['logs']] for round_id, value in rounds.items() if round_id != 'no_round'}
    assert rounds['67287d1e']['cj_tx_id'] == TX1
    assert parse_cj_logs.CJ_LOG_TYPES.MISSING_PHASE_BY_TIME.name in types['67287d1e']
    assert parse_cj_logs.CJ_LOG_TYPES.NOT_ENOUGH_PARTICIPANTS.name in types['31b1de67']
    assert parse_cj_logs.CJ_LOG_TYPES.SIGNING_PHASE_TIMEOUT.name in types['1aeef9d4']
    assert parse_cj_logs.CJ_LOG_TYPES.ALICE_REMOVED.name in types['1aeef9d4']
