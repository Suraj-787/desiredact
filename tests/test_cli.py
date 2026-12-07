"""CLI: masks entities and never prints raw values."""

import json

from desiredact.core.__main__ import main

TEXT = "My UPI is ritvik@okhdfcbank and IFSC HDFC0001234, PAN ABCPK1234F"
RAW = ["ritvik@okhdfcbank", "HDFC0001234", "ABCPK1234F"]


def test_table_output(capsys):
    assert main([TEXT]) == 0
    out = capsys.readouterr().out
    assert "<UPI_ID>" in out and "<IFSC>" in out and "<IN_PAN>" in out
    for raw in RAW:
        assert raw not in out


def test_json_output(capsys):
    assert main([TEXT, "--json", "--entities", "UPI_ID,IFSC"]) == 0
    out = capsys.readouterr().out
    data = json.loads(out)
    assert {e["entity_type"] for e in data["entities"]} == {"UPI_ID", "IFSC"}
    for raw in RAW[:2]:
        assert raw not in out


def test_no_entities(capsys):
    assert main(["Order 4471 ships Monday", "--entities", "UPI_ID,IFSC"]) == 0
    assert "(no entities found)" in capsys.readouterr().out
