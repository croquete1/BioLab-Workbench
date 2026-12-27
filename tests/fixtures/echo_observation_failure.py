"""Injetar uma perda na observação real, fora do processo do runner."""
from contextlib import ExitStack
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures import echo_loss, process_tree
from tests.fixtures.echo_limits import ObservationError, require


def main() -> None:
    require(len(sys.argv) == 1 and sys.flags.isolated and sys.flags.no_site)
    if sys.platform == "linux":
        descriptors = set(os.listdir("/proc/self/fd"))
        with patch.object(echo_loss.subprocess, "Popen", side_effect=OSError("launch failed")) as start:
            for mode in ("hold-frame", "hold-shared"):
                try:
                    with ExitStack() as owner:
                        echo_loss._start_supervisor(mode, owner)
                except OSError as error:
                    require(str(error) == "launch failed")
                else:
                    raise RuntimeError("unexpected launch")
                require(set(os.listdir("/proc/self/fd")) == descriptors)
            require(start.call_count == 2)

        def lose_worker(supervisor, info, *_):
            require(supervisor.poll() is None and int.from_bytes(info[:4], "big") > 1)
            raise ObservationError("lost worker")

        with patch.object(echo_loss, "_linux", side_effect=lose_worker) as observation:
            try:
                echo_loss.witness()
            except ObservationError as error:
                require(str(error) == "lost worker")
            else:
                raise RuntimeError("unexpected confirmation")
            observation.assert_called_once()
        process_tree.require_no_children()
    else:
        require(sys.platform == "win32")
        from tests.fixtures import echo_profile

        with patch.object(echo_loss, "_handshake", return_value=False) as handshake, \
                patch.object(echo_profile, "_require_removed", wraps=echo_profile._require_removed) as removed:
            try:
                echo_loss.witness()
            except ObservationError:
                pass
            else:
                raise RuntimeError("unexpected confirmation")
            handshake.assert_called_once()
            removed.assert_called_once()
            require(not os.path.lexists(removed.call_args.args[0]))


if __name__ == "__main__":
    main()
