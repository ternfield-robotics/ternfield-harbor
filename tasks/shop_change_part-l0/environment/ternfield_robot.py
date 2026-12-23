#!/usr/bin/env python3
"""The robot of a Ternfield Robotics job, from Python or from the shell. Standard library only.

    from ternfield_robot import Robot
    robot = Robot()                      # reads the server's address from $TERNFIELD_ROBOT_URL
    print(robot.job()["job_text"])
    state = robot.get_state()
    image = robot.get_image("cam_left", save="left.png")
    robot.move_pose(position=[0.5, 0.0, 0.4], rotation_vector=[0.0, 3.1416, 0.0], path="linear", speed=0.3)
    robot.finish("Done.")

    python3 ternfield_robot.py job
    python3 ternfield_robot.py call get_state
    python3 ternfield_robot.py call move_pose '{"position": [0.5, 0, 0.4], "rotation_vector": [0, 3.1416, 0], "path": "linear"}'
    python3 ternfield_robot.py image cam_left left.png
    python3 ternfield_robot.py finish "Done."

Every robot call takes the arguments the job's text names, by position or by keyword, and returns the dict the
text describes, with `status` and `time_s`. `get_image` returns the image as a numpy uint8 array of shape
(480, 640, 3) where numpy is installed and as an `Image` (width, height, RGB bytes) where it is not; with `save`
it also writes the PNG file. Each call counts against the job's call limit, and the cell's clock runs between calls.
"""

import base64
import json
import os
import struct
import sys
import urllib.error
import urllib.request
import zlib

URL_VARIABLE = "TERNFIELD_ROBOT_URL"
# The arguments of each call in the order they may be given by position.
PARAMETERS = {
    "get_state": (),
    "get_image": ("camera",),
    "move_pose": ("position", "rotation_vector", "waypoints", "path", "speed"),
    "move_joints": ("joints", "waypoints", "speed"),
    "set_gripper": ("opening_mm", "force_n"),
    "reset_protective_stop": (),
    "wait": ("seconds",),
    "finish": ("message",),
    "run_code": ("code",),
}


class RobotCallRefused(RuntimeError):
    """get_image could not give an image; the message carries the status."""


class Image:
    """A camera image without numpy: `pixels` are height x width x 3 bytes, RGB, row by row."""

    def __init__(self, width: int, height: int, pixels: bytes):
        self.width, self.height, self.pixels = width, height, pixels
        self.shape = (height, width, 3)

    def save(self, path: str) -> None:
        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        stride = self.width * 3
        rows = b"".join(b"\0" + self.pixels[y * stride : (y + 1) * stride] for y in range(self.height))
        header = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        with open(path, "wb") as file:
            file.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _plain(value):
    if hasattr(value, "tolist"):  # numpy arrays and numbers
        return value.tolist()
    raise TypeError(f"a robot call cannot take a {type(value).__name__}")


class Robot:
    def __init__(self, url: str | None = None, timeout_s: float = 900.0):
        url = url or os.environ.get(URL_VARIABLE)
        if not url:
            raise RuntimeError(f"set ${URL_VARIABLE} to the address of the robot's server")
        self.url, self.timeout_s = url.rstrip("/"), timeout_s

    # -- the job ---------------------------------------------------------------------

    def job(self) -> dict:
        """The job: `system_text`, `job_text`, `tools` (the calls with their descriptions) and `limits`."""
        return self._request("GET", "/job")

    def status(self) -> dict:
        """Whether the job is over (`done`, `end_reason`) and the calls used and allowed."""
        return self._request("GET", "/status")

    # -- the robot's calls -----------------------------------------------------------

    def get_state(self) -> dict:
        return self.call("get_state")

    def get_image(self, camera, save: str | None = None):
        result = self._call("get_image", {"camera": camera}, raw_images=True)
        if result.get("status") != "ok":
            raise RobotCallRefused(f"get_image: {result.get('status')}: {result.get('error', '')}")
        if save is not None:
            with open(save, "wb") as file:
                file.write(base64.b64decode(result["images"][camera]))
        raw = result["images_rgb"][camera]
        height, width, _ = raw["shape"]
        pixels = base64.b64decode(raw["data"])
        try:
            import numpy
        except ImportError:
            return Image(width, height, pixels)
        return numpy.frombuffer(pixels, dtype=numpy.uint8).reshape(raw["shape"]).copy()

    def move_pose(self, *args, **kwargs) -> dict:
        return self.call("move_pose", *args, **kwargs)

    def move_joints(self, *args, **kwargs) -> dict:
        return self.call("move_joints", *args, **kwargs)

    def set_gripper(self, *args, **kwargs) -> dict:
        return self.call("set_gripper", *args, **kwargs)

    def reset_protective_stop(self) -> dict:
        return self.call("reset_protective_stop")

    def wait(self, *args, **kwargs) -> dict:
        return self.call("wait", *args, **kwargs)

    def finish(self, message: str) -> dict:
        """End the job. Nothing can be done after it."""
        return self.call("finish", message)

    def run_code(self, code: str) -> dict:
        """Run Python in the job's own interpreter; only where the job's text offers run_code."""
        return self.call("run_code", code)

    def call(self, name: str, *args, **kwargs) -> dict:
        """One call by name. Arguments left out or None are not sent, as in the suite's own `robot`."""
        parameters = PARAMETERS.get(name)
        if parameters is None:
            if args:
                raise TypeError(f"{name}() takes keyword arguments only")
            parameters = ()
        if len(args) > len(parameters):
            raise TypeError(f"{name}() takes at most {len(parameters)} positional arguments")
        arguments = {**dict(zip(parameters, args)), **kwargs}
        return self._call(name, {key: value for key, value in arguments.items() if value is not None})

    # -- transport -------------------------------------------------------------------

    def _call(self, name: str, arguments: dict, raw_images: bool = False) -> dict:
        body = {"tool": name, "args": arguments, **({"raw_images": True} if raw_images else {})}
        return self._request("POST", "/call", body)["result"]

    def _request(self, method: str, path: str, body: dict | None = None) -> dict:
        data = None if body is None else json.dumps(body, default=_plain).encode()
        request = urllib.request.Request(self.url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method} {path}: HTTP {error.code}: {error.read().decode(errors='replace')}") from None


def main(argv: list[str]) -> int:
    usage = "usage: ternfield_robot.py job | status | call TOOL [JSON_ARGS] | image CAMERA FILE.png | finish MESSAGE"
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip() + "\n\n" + usage)
        return 0
    robot, command, rest = Robot(), argv[0], argv[1:]
    if command == "job" and not rest:
        job = robot.job()
        print(job["system_text"] + "\n\n" + job["job_text"])
    elif command == "status" and not rest:
        print(json.dumps(robot.status()))
    elif command == "call" and len(rest) in (1, 2):
        arguments = json.loads(rest[1]) if len(rest) == 2 else {}
        result = robot._call(rest[0], arguments)
        result.pop("images", None)  # use `image` to get a picture as a file
        print(json.dumps(result))
    elif command == "image" and len(rest) == 2:
        robot.get_image(rest[0], save=rest[1])
        print(rest[1])
    elif command == "finish" and len(rest) == 1:
        print(json.dumps(robot.finish(rest[0])))
    else:
        print(usage, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
