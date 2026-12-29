from mountain import Bot, Client, Context, Gateway, Intents, __version__


def test_public_imports_and_release_version():
    assert __version__ == "0.8.0"
def test_public_imports():
    assert Bot is not None
    assert Client is not None
    assert Context is not None
    assert Gateway is not None


def test_intents_default_and_all():
    assert Intents.default().value == 9
    assert Intents.all().value == 31
