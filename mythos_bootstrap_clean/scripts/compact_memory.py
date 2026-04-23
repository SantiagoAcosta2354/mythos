from mythos_core.runtime.session import MythosSession


if __name__ == "__main__":
    session = MythosSession()
    print(session.glyph_storage.compact())
