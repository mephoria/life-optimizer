from src.inputs.load_configs import load_config

def test_load_config():
    config = load_config()
    assert 154 == config["scraper"]["browser_version_main"]