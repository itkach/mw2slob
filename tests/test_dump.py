"""Where the dump command looks for the files a dump comes with, and names
the slob it makes."""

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


@pytest.mark.parametrize(
    "dump_files",
    [
        ["/d/enwiki_namespace_0.tar.gz"],
        ["/d/enwiki_namespace_0_chunk_0.tar.gz", "/d/enwiki_namespace_0_chunk_1.tar.gz"],
    ],
    ids=["single", "chunks"],
)
def test_default_outname(dump_files):
    """Without -o, in the current directory, named after the dump"""
    args = cli.arg_parser().parse_args(["dump", *dump_files])
    assert dump.get_outname(args) == "enwiki_namespace_0.slob"
