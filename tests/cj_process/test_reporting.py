import json

from cj_process import cj_analysis


def test_native_filter_reads_exact_files_and_honors_short_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(cj_analysis, "PERF_USE_SHORT_TXID", False)
    a, b = "a" * 64, "b" * 64
    (tmp_path / "false_cjtxs.json").write_text(json.dumps({"manual": [a]}))
    (tmp_path / "false_cjtxs.json.reviewed").write_text(json.dumps({"other": [a, b]}))
    (tmp_path / "false_cjtxs.json_backup").write_text("ignored")
    assert set(cj_analysis.load_false_cjtxs(tmp_path)) == {a, b}
    assert cj_analysis.load_false_cjtxs_from_file(tmp_path / "false_cjtxs.json.reviewed") == [a, b]
    monkeypatch.setattr(cj_analysis, "PERF_USE_SHORT_TXID", True)
    assert set(cj_analysis.load_false_cjtxs(tmp_path)) == {a[:16], b[:16]}
