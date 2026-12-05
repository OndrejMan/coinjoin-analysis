"""The coordinator log parser reads the 2.0-2.6 log format."""

from unittest import mock

from cj_process import parse_cj_logs

TX1 = '345386611e7a4543524a3c7fa27f14d511fbb70b1b8786d777b19fb265e95558'
ROUND1 = 'dee277ed8fd5d1af24bf09126818b3cec362f52f9fc4323474c2ec5075454d1a'

LEGACY_LOG = (
    f"2023-10-07 11:00:56.723 [43] INFO\tArena.CreateRoundsAsync (500)\tRound ({ROUND1}): Created round with parameters: MaxSuggestedAmount:'43000' BTC.\n"
    f"2023-10-07 11:04:56.723 [43] INFO\tArena.StepTransactionSigningPhaseAsync (374)\tRound ({ROUND1}): Successfully broadcast the coinjoin: {TX1}.\n"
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

