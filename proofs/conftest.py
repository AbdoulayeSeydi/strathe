def pytest_configure(config):
    config.addinivalue_line("markers", "proof: checks a claim in proofs/LEDGER.md")
