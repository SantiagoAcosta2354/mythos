from mythos_core.echo.patch_planner import plan_patch
from mythos_core.runtime.session import MythosSession


if __name__ == "__main__":
    session = MythosSession()
    patch = plan_patch("Explain AES step by step", "Structured technical explanation")
    print(session.microcircuits.register_patch(signature=patch["signature"], hint=str(patch["hint"])))
