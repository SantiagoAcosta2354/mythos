from mythos_core.runtime.session import MythosSession

def main() -> None:
    session = MythosSession()
    print("MYTHOS sandbox ready.")
    print(session.hardware_profile.to_dict())

if __name__ == "__main__":
    main()
