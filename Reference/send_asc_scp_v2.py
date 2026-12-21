import os
import subprocess
import time


DIRECTORY_TO_MONITOR = "/home/drums/asc/"
CHECK_INTERVAL = 60

# The order is important: user 1 is always attempted before user 2.
REMOTE_DESTINATIONS = [
    {
        "name": "user 1",
        "path": "opc@129.150.37.135:/input/H429",
        "port": None,
    },
    {
        "name": "user 2",
        "path": "ubuntu@56.10.100.112:/opt/drums_preprocessor/incoming/jemla/shanaya",
        "port": None,
    },
]


def send_file(file_path, destination):
    command = ["scp"]
    if destination["port"] is not None:
        command.extend(["-P", str(destination["port"])])
    command.extend([file_path, destination["path"]])

    print(
        f"Sending {file_path} to {destination['name']} "
        f"({destination['path']})...",
        flush=True,
    )

    try:
        result = subprocess.run(command, capture_output=True, text=True)
    except OSError as error:
        print(f"Transfer to {destination['name']} failed: {error}", flush=True)
        return False

    if result.returncode == 0:
        print(f"Transfer to {destination['name']} successful.", flush=True)
        return True

    error_message = result.stderr.strip() or "scp returned an unknown error"
    print(
        f"Transfer to {destination['name']} failed: {error_message}",
        flush=True,
    )
    return False


def transfer_file(file_path):
    # User 1 has priority. Do not try user 2 when user 1 fails.
    if not send_file(file_path, REMOTE_DESTINATIONS[0]):
        print(f"Keeping {file_path} because transfer to user 1 failed.", flush=True)
        return

    # A retry may send the same file to user 1 again. Duplicate files are allowed.
    if not send_file(file_path, REMOTE_DESTINATIONS[1]):
        print(f"Keeping {file_path} because transfer to user 2 failed.", flush=True)
        return

    try:
        os.remove(file_path)
        print(f"Both transfers succeeded; deleted {file_path}.", flush=True)
    except FileNotFoundError:
        print(f"File was already removed: {file_path}", flush=True)
    except OSError as error:
        print(f"Both transfers succeeded, but deletion failed: {error}", flush=True)


def transfer_pending_files():
    while True:
        try:
            files = sorted(
                file_name
                for file_name in os.listdir(DIRECTORY_TO_MONITOR)
                if file_name.endswith(".asc")
            )
        except OSError as error:
            print(f"Cannot scan {DIRECTORY_TO_MONITOR}: {error}", flush=True)
            time.sleep(CHECK_INTERVAL)
            continue

        if files:
            print(f"Found {len(files)} pending .asc file(s).", flush=True)

        for file_name in files:
            transfer_file(os.path.join(DIRECTORY_TO_MONITOR, file_name))

        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    if len(REMOTE_DESTINATIONS) != 2:
        raise ValueError("REMOTE_DESTINATIONS must contain exactly user 1 and user 2")
    transfer_pending_files()
