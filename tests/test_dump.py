"""How the dump command finds the files a dump comes with."""

import json

import pytest

from mw2slob import cli, dump


@pytest.mark.parametrize(
    "dump_files",
    [
        ["enwiki_namespace_0.tar.gz"],
        ["enwiki_namespace_0_chunk_0.tar.gz", "enwiki_namespace_0_chunk_1.tar.gz"],
    ],
    ids=["single", "chunks"],
)
def test_default_siteinfo(tmp_path, dump_files):
    """Without --siteinfo, the siteinfo next to the dump, named after it"""
    siteinfo = {"general": {"sitename": "Wikipedia"}}
    (tmp_path / "enwiki_namespace_0.siteinfo.json").write_text(json.dumps(siteinfo))
    args = cli.arg_parser().parse_args(["dump", *(str(tmp_path / f) for f in dump_files)])
    assert dump.get_siteinfo(args) == siteinfo
