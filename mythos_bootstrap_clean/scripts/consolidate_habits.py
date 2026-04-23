from mythos_core.runtime.pipeline import consolidate_habits
from mythos_core.runtime.session import MythosSession


if __name__ == "__main__":
    session = MythosSession()
    print(consolidate_habits(session))
