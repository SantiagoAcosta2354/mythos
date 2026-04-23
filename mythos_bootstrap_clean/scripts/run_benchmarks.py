from mythos_core.runtime.pipeline import run_benchmarks
from mythos_core.runtime.session import MythosSession


if __name__ == "__main__":
    session = MythosSession()
    print(run_benchmarks(session))
